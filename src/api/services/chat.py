"""Chọn bằng chứng bằng code; mô hình chỉ được diễn đạt lại, không có đường ghi dữ liệu."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime

from src import explain
from src.api.errors import ApiError
from src.api.routers.transcript import (
    _build_transcript_student,
    _run_plan_check_pipeline,
    _run_recommendation_pipeline,
    _run_transcript_pipeline,
)
from src.api.schemas.chat import ChatEvidenceOut, ChatMessageIn, ChatMessageOut
from src.api.schemas.transcript import TranscriptIn, TranscriptPlanCheckIn, TranscriptRecommendationIn
from src.api.services.chat_model import ChatModelConfig, paraphrase
from src.data.repository import Repository
from src.data.user_data import UserDataStore
from src.rules.status import graduation_conditions


def normalize(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value.lower().replace("đ", "d")) if not unicodedata.combining(c))


def select_course(question: str, chosen: str | None, names: dict[str, str]) -> tuple[list[str], bool]:
    if chosen and chosen not in names:
        raise ApiError(
            "validation_error",
            "Mã học phần không thuộc khung hiện tại.",
            422,
            {"fields": {"course_code": "Chọn mã học phần thuộc khung của bạn."}},
        )
    normalized = normalize(question)
    mentioned = set(re.findall(r"\b[A-Z]{2,}\d[A-Z0-9]*\b", question.upper()))
    unknown = bool(mentioned - names.keys())
    codes = set(mentioned & names.keys())
    if chosen:
        codes.add(chosen)
    # Group identical names before removing matches, so duplicate names require clarification.
    aliases: dict[str, list[str]] = {}
    for code, name in names.items():
        aliases.setdefault(normalize(name), []).append(code)
    rest = normalized
    for name, members in sorted(aliases.items(), key=lambda item: len(item[0]), reverse=True):
        pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
        if re.search(pattern, rest):
            codes.update(members)
            rest = re.sub(pattern, " ", rest)
    return sorted(codes), unknown


def answer_chat(
    body: ChatMessageIn, user_id: int, repo: Repository, store: UserDataStore, model: ChatModelConfig, model_allowed: bool
) -> ChatMessageOut:
    data_at = datetime.now(UTC)
    snapshot = store.chat_snapshot(user_id, body.semester)
    if snapshot is None:
        raise ApiError("profile_required", "Hãy chọn khung chương trình trước khi hỏi về học tập.", 409)
    saved = snapshot["transcript"]
    code = saved["curriculum_code"]
    curriculum = repo.curriculum(code)
    if curriculum is None:
        raise ApiError("curriculum_not_found", "Không tìm thấy khung của tài khoản.", 404)
    courses = repo.curriculum_courses(code)
    names = {str(row["course_code"]): str(row["course_name"]) for _, row in courses.iterrows()}
    question = normalize(body.question)

    def plain(text, mode="clarification", choices=None):
        return ChatMessageOut(answer=text, mode=mode, data_at=data_at, choices=choices or [])

    if re.search(r"\b(nghe nghiep|viec lam|luong|du doan diem|doan diem|qua mon|dau tu|thoi tiet)\b", question):
        return plain(
            "Mình chỉ giải thích tiến trình, gợi ý và kế hoạch học tập; không tư vấn nghề nghiệp hoặc dự đoán điểm.",
            "out_of_scope",
        )
    if re.search(r"\b(bo mon|them mon|xoa|sua diem|doi diem|doi khung|luu ke hoach|dang ky ho)\b", question):
        return plain(
            "Chat hiện chỉ giải thích. Hãy dùng các nút trên trang kế hoạch để thêm/bỏ môn hoặc lưu thay đổi.", "read_only"
        )
    matched, unknown = select_course(body.question, body.course_code, names)
    if unknown:
        return plain("Có mã môn không nằm trong khung của bạn. Hãy chọn một môn từ danh sách.")
    if len(matched) > 1:
        return plain("Bạn đang nhắc tới nhiều môn. Hãy chọn một môn để mình giải thích chính xác.", choices=matched)
    selected = matched[0] if matched else None
    if not selected and not re.search(r"\b(tin chi|gpa|tien do|tot nghiep|dieu kien|ke hoach|canh bao|goi y)\b", question):
        return plain("Bạn muốn hỏi về môn nào? Có thể chọn môn, hỏi số tín chỉ hoặc các điều kiện còn thiếu.")

    evidence: list[ChatEvidenceOut] = []

    def add(source, path, text, course=None):
        if text and len(evidence) < 8:
            evidence.append(ChatEvidenceOut(id=f"E{len(evidence) + 1}", source=source, path=path, text=text, course_code=course))

    academic = {"semesters_completed": saved["semesters_completed"], "results": saved["results"]}
    if selected and "tin chi" in question:
        row = courses[courses["course_code"] == selected].iloc[0]
        add(
            f"/v1/universities/HUS/curricula/{code}/courses",
            "courses[].credits",
            f"{names[selected]} ({selected}) có {int(row['credits'])} tín chỉ.",
            selected,
        )
    elif body.context == "plan":
        plan = snapshot["plan"]
        semester = snapshot["semester"]
        if plan is None:
            raise ApiError("plan_not_found", "Bạn chưa có kế hoạch cho học kỳ này.", 404, {"semester": semester})
        source = f"/v2/me/plans/{semester}"
        check_body = TranscriptPlanCheckIn(
            **academic,
            course_codes=plan["course_codes"],
            min_credits=plan["min_credits"] if plan["min_credits"] is not None else 10,
            max_credits=plan["max_credits"],
        )
        check = _run_plan_check_pipeline(repo, "HUS", code, curriculum, courses, check_body)
        add(source, "check.total_credits", f"Kế hoạch kỳ {semester} có {check.total_credits} tín chỉ.")
        if selected:
            membership = "có" if selected in plan["course_codes"] else "không có"
            add(source, "course_codes", f"Kế hoạch {membership} {names[selected]} ({selected}).", selected)
        for i, item in enumerate(check.violations):
            if not selected or item.course_code in (None, selected):
                add(source, f"check.violations[{i}].text", item.text, item.course_code)
        for i, warning in enumerate(check.warnings):
            if not selected or warning.course_code in (None, selected):
                add(source, f"check.warnings[{i}].text", warning.text, warning.course_code)
    elif body.context == "progress" or (not selected and re.search(r"tot nghiep|dieu kien|gpa|tien do", question)):
        transcript = TranscriptIn(**academic)
        progress = _run_transcript_pipeline(repo, "HUS", code, curriculum, courses, transcript)
        source = "/v2/me/progress"
        if selected:
            for i, course in enumerate(progress.courses):
                if course.course_code == selected:
                    add(source, f"courses[{i}].text", course.text, selected)
        elif "gpa" in question:
            add(source, "gpa", "Bạn chưa có điểm để tính GPA." if progress.gpa is None else f"GPA hiện tại: {progress.gpa}.")
        elif "tot nghiep" in question or "dieu kien" in question:
            student = _build_transcript_student(repo, "HUS", code, curriculum, courses, transcript)
            conditions = graduation_conditions(repo.blocks(code), courses, student["passed_courses"])
            for i, condition in enumerate(conditions):
                add(
                    source,
                    f"graduation_conditions[{i}].text",
                    explain.graduation_condition_text(condition, names, progress.total_credits),
                )
        else:
            add(
                source,
                "credits_earned",
                f"Bạn đã tích lũy {progress.credits_earned} / {progress.total_credits} tín chỉ tốt nghiệp.",
            )
            for i, warning in enumerate(progress.warnings):
                add(source, f"warnings[{i}].text", warning.text, warning.course_code)
    else:
        rec_body = TranscriptRecommendationIn(**academic, min_credits=body.min_credits, max_credits=body.max_credits)
        rec = _run_recommendation_pipeline(repo, "HUS", code, curriculum, courses, rec_body)
        source = "/v2/me/recommendations"
        if not selected:
            add(source, "credit_window.text", rec.credit_window.text)
            for i, warning in enumerate(rec.warnings):
                add(source, f"warnings[{i}].text", warning.text, warning.course_code)
        else:
            for i, item in enumerate(rec.items):
                if item.course_code == selected:
                    add(
                        source,
                        f"items[{i}].rank",
                        f"{item.course_name} ({selected}) đứng hạng {item.rank} trong gợi ý kỳ {rec.target_semester}.",
                        selected,
                    )
                    for j, reason in enumerate(item.reasons):
                        add(source, f"items[{i}].reasons[{j}].text", reason.text, selected)
            for group in ("not_selected", "not_eligible"):
                for i, item in enumerate(getattr(rec, group)):
                    if item.course_code == selected:
                        add(source, f"{group}[{i}].text", item.text, selected)
    if not evidence:
        return plain("Chưa có đủ bằng chứng cho câu hỏi này. Hãy chọn môn hoặc xem dữ liệu ở trang tiến trình.")
    rendered = paraphrase(evidence, model) if body.allow_model and model_allowed else None
    notice = None
    if body.allow_model and rendered is None:
        notice = "Đang dùng lời giải thích gốc vì AI chưa sẵn sàng, đã hết hạn mức hoặc phản hồi chưa đạt kiểm tra."
    return ChatMessageOut(
        answer=rendered or "Dưới đây là dữ liệu gốc dùng để trả lời câu hỏi của bạn.",
        mode="paraphrase" if rendered else "fallback",
        evidence=evidence,
        data_at=data_at,
        notice=notice,
    )

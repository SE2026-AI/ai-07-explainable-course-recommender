"""Dịch vụ bỏ môn khỏi kế hoạch học kỳ và hoàn tác v2 trên PostgreSQL (VT097-2, hợp đồng v2 mục 6.11–6.12).

Thay thế kho in-memory và `seed_plan()` cũ bằng `UserDataStore` trong `store.transaction()`:
- Bỏ môn = lưu phiên bản kế hoạch mới (`expected_version`) + ghi ảnh chụp `add_undo_snapshot` (chỉ lưu SHA-256).
- Hoàn tác = xác thực trạng thái (`none`, `consumed`, `expired`, `plan_changed`), tiêu thụ ảnh chụp và lưu lại
  phiên bản trước (`version_before`) thành phiên bản tăng dần mới trong cùng transaction.
- Bỏ trần 24 tín chỉ viết cứng: kế hoạch sau thao tác được kiểm tra qua `src.rules.plan.check_plan()` theo trần
  của khung (`max_credits_per_term = 40` cho HUS hoặc `max_credits` đặt riêng trên kế hoạch).
"""
from __future__ import annotations

import secrets
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError

import src.rules.plan
from src import explain
from src.api.errors import ApiError, _format_loc
from src.api.schemas.plan_undo import (
    UNDO_TTL_SECONDS,
    PlanCheckDetailV2Out,
    PlanDetailV2Out,
    PlanRemoveV2In,
    PlanRemoveV2Out,
    PlanUndoV2In,
    PlanUndoV2Out,
    UndoSnapshotV2Out,
)
from src.api.schemas.recommendations import PlanViolationOut
from src.api.schemas.transcript import TranscriptWarningOut
from src.api.services.auth import hash_token
from src.api.services.students import calculate_plan_total_credits
from src.data.repository import Repository
from src.data.user_data import PlanVersionConflict, UserDataStore
from src.rules.transcript import build_student


def _validation_error_from_pydantic(exc: ValidationError) -> ApiError:
    fields: dict[str, str] = {}
    for err in exc.errors():
        fields[_format_loc(err.get("loc", ()))] = str(err.get("msg", "Dữ liệu không hợp lệ."))
    return ApiError(
        code="validation_error",
        message="Dữ liệu gửi lên không hợp lệ.",
        status=422,
        details={"fields": fields},
    )


def _format_warnings(raw_warnings: Any, names: Mapping[str, str]) -> list[TranscriptWarningOut]:
    warnings_out: list[TranscriptWarningOut] = []
    for warning in raw_warnings or []:
        text_val = warning.get("text")
        if text_val is None and hasattr(explain, "warning_text"):
            text_val = explain.warning_text(warning, names)
        warnings_out.append(
            TranscriptWarningOut(
                code=str(warning["code"]),  # type: ignore[arg-type]
                course_code=str(warning["course_code"]) if warning.get("course_code") is not None else None,
                text=text_val,
                data=dict(warning.get("data", {})),
            )
        )
    return warnings_out


class PlanUndoV2Service:
    """Nghiệp vụ bỏ môn và hoàn tác một lần theo phiên bản kế hoạch lưu trên PostgreSQL."""

    def __init__(
        self,
        repo: Repository,
        user_store: UserDataStore | None = None,
        clock_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.repo = repo
        self.user_store = user_store or UserDataStore(repo.engine)
        self._clock = clock_fn or (lambda: datetime.now(UTC))

    def _require_editable_semester(self, user_id: int, semester: int, conn: Any) -> dict[str, Any]:
        """Kiểm tra biên `semester`, sự tồn tại của hồ sơ (`profile_required`) và quyền sửa kỳ kế tiếp."""
        if isinstance(semester, bool) or not isinstance(semester, int) or not (1 <= semester <= 12):
            raise ApiError(
                code="validation_error",
                message="Dữ liệu gửi lên không hợp lệ.",
                status=422,
                details={"fields": {"semester": "Học kỳ phải là số nguyên từ 1 đến 12."}},
            )
        profile = self.user_store.profile(user_id, conn=conn)
        if profile is None:
            raise ApiError(
                code="profile_required",
                message="Bạn cần chọn khung chương trình đào tạo trước khi thao tác kế hoạch.",
                status=409,
                details={},
            )
        next_semester = int(profile["semesters_completed"]) + 1
        if semester < next_semester:
            raise ApiError(
                code="plan_read_only",
                message=f"Kế hoạch của kỳ {semester} đã qua nên chỉ được đọc.",
                status=409,
                details={"semester": semester, "next_semester": next_semester},
            )
        if semester > next_semester:
            raise ApiError(
                code="validation_error",
                message="Dữ liệu gửi lên không hợp lệ.",
                status=422,
                details={"fields": {"semester": f"Chỉ sửa được kế hoạch của kỳ kế tiếp (kỳ {next_semester})."}},
            )
        return profile

    def _build_plan_detail(
        self,
        profile: Mapping[str, Any],
        transcript: Mapping[str, Any] | None,
        plan_row: Mapping[str, Any],
        editable: bool,
    ) -> PlanDetailV2Out:
        """Tính phần `check` của kế hoạch từ bảng điểm đã lưu và `src.rules.plan.check_plan()`."""
        curriculum_code = str(profile["curriculum_code"])
        curriculum = self.repo.curriculum(curriculum_code)
        courses_df = self.repo.curriculum_courses(curriculum_code)
        blocks_df = self.repo.blocks(curriculum_code)
        conversions = self.repo.grade_conversions(curriculum_code)

        results = list(transcript["results"]) if transcript is not None else []
        student = build_student(curriculum, courses_df, conversions, int(profile["semesters_completed"]), results)
        student = {**student, "university_code": str(profile["university_code"]), "curriculum_code": curriculum_code}

        course_codes = list(plan_row["course_codes"])
        total_credits = calculate_plan_total_credits(courses_df, blocks_df, course_codes)
        cap = int(curriculum["max_credits_per_term"])

        violations_raw = src.rules.plan.check_plan(
            self.repo,
            student,
            course_codes,
            min_credits=plan_row["min_credits"],
            max_credits=plan_row["max_credits"],
        )

        courses_by_code: dict[str, dict[str, Any]] = {
            str(r["course_code"]): {**r.to_dict(), "course_code": str(r["course_code"])}
            for _, r in courses_df.iterrows()
        }
        names = {code: str(c["course_name"]) for code, c in courses_by_code.items()}

        violations_out: list[PlanViolationOut] = []
        for v in violations_raw:
            c_obj = courses_by_code.get(v.get("course_code"))
            text_val = v["text"] if v.get("text") is not None else explain.violation_text(v, c_obj, names)
            violations_out.append(
                PlanViolationOut(
                    code=str(v["code"]),
                    course_code=v.get("course_code"),
                    text=text_val,
                    data=dict(v.get("data", {})),
                )
            )

        check_out = PlanCheckDetailV2Out(
            total_credits=total_credits,
            max_credits_per_term=cap,
            valid=len(violations_out) == 0,
            violations=violations_out,
            warnings=_format_warnings(student.get("warnings"), names),
        )
        return PlanDetailV2Out(
            semester=int(plan_row["semester"]),
            editable=editable,
            version=int(plan_row["version"]),
            course_codes=course_codes,
            min_credits=plan_row["min_credits"],
            max_credits=plan_row["max_credits"],
            updated_at=plan_row["updated_at"],
            check=check_out,
        )

    def remove_planned_courses(
        self,
        user_id: int,
        semester: int,
        course_codes: Sequence[str],
    ) -> PlanRemoveV2Out:
        """Bỏ 1–10 học phần khỏi kế hoạch kỳ kế tiếp và tạo ảnh chụp hoàn tác trong một transaction."""
        try:
            body = PlanRemoveV2In.model_validate({"course_codes": list(course_codes)})
        except ValidationError as exc:
            raise _validation_error_from_pydantic(exc) from exc

        normalized_codes = body.course_codes
        remove_set = set(normalized_codes)

        with self.user_store.transaction() as conn:
            profile = self._require_editable_semester(user_id, semester, conn=conn)
            plan = self.user_store.plan(user_id, semester, conn=conn)
            if plan is None:
                raise ApiError(
                    code="plan_not_found",
                    message=f"Chưa có kế hoạch cho kỳ {semester}.",
                    status=404,
                    details={"semester": semester},
                )

            current_codes = list(plan["course_codes"])
            current_set = set(current_codes)
            missing_fields = {
                f"course_codes[{idx}]": f"Học phần '{code}' không có trong kế hoạch hiện tại."
                for idx, code in enumerate(normalized_codes)
                if code not in current_set
            }
            if missing_fields:
                raise ApiError(
                    code="validation_error",
                    message="Dữ liệu gửi lên không hợp lệ.",
                    status=422,
                    details={"fields": missing_fields},
                )

            kept_codes = [code for code in current_codes if code not in remove_set]
            try:
                updated_plan = self.user_store.save_plan(
                    user_id,
                    semester,
                    kept_codes,
                    min_credits=plan["min_credits"],
                    max_credits=plan["max_credits"],
                    expected_version=plan["version"],
                    conn=conn,
                )
            except PlanVersionConflict as exc:
                raise ApiError(
                    code="plan_version_conflict",
                    message="Kế hoạch đã được cập nhật ở thao tác khác.",
                    status=409,
                    details={"version": exc.current},
                ) from exc

            now = self._clock()
            raw_token = f"u-{secrets.token_hex(12)}"
            expires_at = now + timedelta(seconds=UNDO_TTL_SECONDS)
            self.user_store.add_undo_snapshot(
                user_id,
                semester,
                hash_token(raw_token),
                plan["version"],
                updated_plan["version"],
                normalized_codes,
                expires_at,
                conn=conn,
            )
            transcript = self.user_store.transcript(user_id, conn=conn)

        plan_detail = self._build_plan_detail(profile, transcript, updated_plan, editable=True)
        return PlanRemoveV2Out(
            plan=plan_detail,
            undo=UndoSnapshotV2Out(
                undo_token=raw_token,
                removed_codes=normalized_codes,
                expires_at=expires_at,
            ),
        )

    def undo_removal(
        self,
        user_id: int,
        semester: int,
        undo_token: str | None = None,
    ) -> PlanUndoV2Out:
        """Hoàn tác một lần bỏ môn theo `undo_token` hoặc lần bỏ gần nhất của kế hoạch."""
        try:
            body = PlanUndoV2In.model_validate({"undo_token": undo_token})
        except ValidationError as exc:
            raise _validation_error_from_pydantic(exc) from exc

        token_hash = hash_token(body.undo_token) if body.undo_token is not None else None
        now = self._clock()

        with self.user_store.transaction() as conn:
            profile = self._require_editable_semester(user_id, semester, conn=conn)
            plan = self.user_store.plan(user_id, semester, conn=conn)
            if plan is None:
                raise ApiError(
                    code="undo_unavailable",
                    message="Không có thao tác bỏ môn nào khả dụng để hoàn tác.",
                    status=409,
                    details={"reason": "none"},
                )

            snap = self.user_store.undo_snapshot(user_id, semester, token_hash=token_hash, conn=conn)
            if snap is None:
                raise ApiError(
                    code="undo_unavailable",
                    message="Không có thao tác bỏ môn nào khả dụng để hoàn tác.",
                    status=409,
                    details={"reason": "none"},
                )
            if snap["consumed_at"] is not None:
                raise ApiError(
                    code="undo_unavailable",
                    message="Thao tác bỏ môn này đã được hoàn tác trước đó.",
                    status=409,
                    details={"reason": "consumed"},
                )
            if now >= snap["expires_at"]:
                raise ApiError(
                    code="undo_unavailable",
                    message="Đã quá thời hạn hoàn tác (300 giây).",
                    status=409,
                    details={"reason": "expired"},
                )
            if int(plan["version"]) != int(snap["version_after"]):
                raise ApiError(
                    code="undo_unavailable",
                    message="Kế hoạch đã thay đổi sau lần bỏ môn nên không thể hoàn tác.",
                    status=409,
                    details={"reason": "plan_changed"},
                )

            if not self.user_store.consume_undo_snapshot(snap["snapshot_id"], now=now, conn=conn):
                fresh = self.user_store.undo_snapshot(user_id, semester, token_hash=token_hash, conn=conn)
                reason = "consumed" if (fresh is not None and fresh["consumed_at"] is not None) else "expired"
                raise ApiError(
                    code="undo_unavailable",
                    message="Không thể hoàn tác thao tác bỏ môn.",
                    status=409,
                    details={"reason": reason},
                )

            previous = self.user_store.plan_version(user_id, semester, snap["version_before"], conn=conn)
            if previous is None:
                raise ApiError(
                    code="undo_unavailable",
                    message="Không tìm thấy phiên bản kế hoạch trước lần bỏ môn.",
                    status=409,
                    details={"reason": "none"},
                )

            try:
                restored_plan = self.user_store.save_plan(
                    user_id,
                    semester,
                    previous["course_codes"],
                    min_credits=previous["min_credits"],
                    max_credits=previous["max_credits"],
                    expected_version=plan["version"],
                    conn=conn,
                )
            except PlanVersionConflict as exc:
                raise ApiError(
                    code="undo_unavailable",
                    message="Kế hoạch đã thay đổi sau lần bỏ môn nên không thể hoàn tác.",
                    status=409,
                    details={"reason": "plan_changed"},
                ) from exc

            transcript = self.user_store.transcript(user_id, conn=conn)

        plan_detail = self._build_plan_detail(profile, transcript, restored_plan, editable=True)
        return PlanUndoV2Out(
            plan=plan_detail,
            restored_codes=list(snap["removed_codes"]),
        )

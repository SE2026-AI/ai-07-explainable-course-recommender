"""Dịch vụ bỏ môn khỏi kế hoạch học kỳ và hoàn tác v2 trên PostgreSQL (VT097-2, hợp đồng v2 mục 6.11–6.12).

Thay thế kho in-memory và `seed_plan()` cũ bằng `UserDataStore` trong `store.transaction()`:
- Bỏ môn = lưu phiên bản kế hoạch mới (`expected_version`) + ghi ảnh chụp `add_undo_snapshot` (chỉ lưu SHA-256).
- Hoàn tác = xác thực trạng thái (`none`, `consumed`, `expired`, `plan_changed`), tiêu thụ ảnh chụp và lưu lại
  phiên bản trước (`version_before`) thành phiên bản tăng dần mới trong cùng transaction.
- Bỏ trần 24 tín chỉ viết cứng: kế hoạch sau thao tác được kiểm tra qua `src.rules.plan.check_plan()` theo trần
  của khung (`max_credits_per_term = 40` cho HUS hoặc `max_credits` đặt riêng trên kế hoạch).
- Luật thuần (kỳ nào sửa được, mã bỏ hợp lệ, lý do không hoàn tác được) nằm ở `src/rules/saved_plan.py`
  (RULES-9); dịch vụ này chỉ đọc/ghi qua `UserDataStore` và ánh xạ kết quả sang lỗi API.
"""
from __future__ import annotations

import secrets
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from src.api.errors import ApiError, validation_error
from src.api.schemas.plan_undo import (
    PlanCheckDetailV2Out,
    PlanDetailV2Out,
    PlanListV2Out,
    PlanRemoveV2In,
    PlanRemoveV2Out,
    PlanSummaryV2Out,
    PlanUndoV2In,
    PlanUndoV2Out,
    PlanUpsertV2In,
    UndoSnapshotV2Out,
)
from src.api.services.auth import hash_token
from src.api.services.plan_check import check_credit_window, evaluate_plan_check
from src.data.repository import Repository
from src.data.user_data import PlanVersionConflict, UserDataStore
from src.rules.saved_plan import (
    SEMESTER_EDITABLE,
    SEMESTER_FUTURE,
    SEMESTER_OUT_OF_RANGE,
    SEMESTER_READ_ONLY,
    UNDO_REASON_CONSUMED,
    UNDO_REASON_EXPIRED,
    UNDO_REASON_NONE,
    UNDO_REASON_PLAN_CHANGED,
    UNDO_TTL_SECONDS,
    classify_plan_semester,
    next_semester,
    undo_unavailable_reason,
    validate_remove_codes,
    validate_saved_course_codes,
)
from src.rules.transcript import build_student

_UNDO_UNAVAILABLE_MESSAGES = {
    UNDO_REASON_NONE: "Không có thao tác bỏ môn nào khả dụng để hoàn tác.",
    UNDO_REASON_CONSUMED: "Thao tác bỏ môn này đã được hoàn tác trước đó.",
    UNDO_REASON_EXPIRED: f"Đã quá thời hạn hoàn tác ({UNDO_TTL_SECONDS} giây).",
    UNDO_REASON_PLAN_CHANGED: "Kế hoạch đã thay đổi sau lần bỏ môn nên không thể hoàn tác.",
}


def _undo_unavailable(reason: str) -> ApiError:
    """`409 undo_unavailable` với `details.reason` do `undo_unavailable_reason()` chọn (hợp đồng v2 §6.12)."""
    return ApiError(
        code="undo_unavailable",
        message=_UNDO_UNAVAILABLE_MESSAGES[reason],
        status=409,
        details={"reason": reason},
    )


def check_semester_range(semester: int) -> None:
    """`semester` phải là số nguyên 1–12; sai -> `422 validation_error` ở `semester`. Chưa cần hồ sơ."""
    if classify_plan_semester(semester, 0) == SEMESTER_OUT_OF_RANGE:
        raise ApiError(
            code="validation_error",
            message="Dữ liệu gửi lên không hợp lệ.",
            status=422,
            details={"fields": {"semester": "Học kỳ phải là số nguyên từ 1 đến 12."}},
        )


def profile_required() -> ApiError:
    """Lỗi `409 profile_required` dùng chung cho mọi endpoint `/v2/me/*` khi chưa chọn khung."""
    return ApiError(
        code="profile_required",
        message="Bạn cần chọn khung chương trình đào tạo trước khi thao tác kế hoạch.",
        status=409,
        details={},
    )


def _plan_read_only(semester: int, target: int) -> ApiError:
    return ApiError(
        code="plan_read_only",
        message=f"Kế hoạch của kỳ {semester} chỉ được đọc: chỉ sửa được kế hoạch của kỳ kế tiếp (kỳ {target}).",
        status=409,
        details={"semester": semester, "next_semester": target},
    )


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
        """Kiểm tra `semester`, hồ sơ (`profile_required`) và quyền sửa cho `remove`/`undo`.

        Chỉ kế hoạch của kỳ kế tiếp sửa được. Kỳ đã qua và kỳ sau kỳ kế tiếp đều có `editable = false`, nên
        cả hai trả `409 plan_read_only` (hợp đồng v2 §6.12, quy định 6). Lỗi `422` ở `semester` cho kỳ sau kỳ
        kế tiếp chỉ áp dụng cho `PUT /v2/me/plans/{semester}` (§6.11).
        """
        check_semester_range(semester)
        profile = self.user_store.profile(user_id, conn=conn)
        if profile is None:
            raise profile_required()
        completed = int(profile["semesters_completed"])
        if classify_plan_semester(semester, completed) != SEMESTER_EDITABLE:
            raise _plan_read_only(semester, next_semester(completed))
        return profile

    def build_plan_detail(
        self,
        profile: Mapping[str, Any],
        transcript: Mapping[str, Any] | None,
        plan_row: Mapping[str, Any],
        editable: bool,
    ) -> PlanDetailV2Out:
        """Tính phần `check` của kế hoạch từ bảng điểm đã lưu qua dịch vụ dùng chung `evaluate_plan_check()`."""
        curriculum_code = str(profile["curriculum_code"])
        curriculum = self.repo.curriculum(curriculum_code)
        courses_df = self.repo.curriculum_courses(curriculum_code)
        conversions = self.repo.grade_conversions(curriculum_code)

        results = list(transcript["results"]) if transcript is not None else []
        student = build_student(curriculum, courses_df, conversions, int(profile["semesters_completed"]), results)
        student = {**student, "university_code": str(profile["university_code"]), "curriculum_code": curriculum_code}

        course_codes = list(plan_row["course_codes"])
        evaluated = evaluate_plan_check(
            self.repo,
            curriculum,
            courses_df,
            student,
            course_codes,
            min_credits=plan_row["min_credits"],
            max_credits=plan_row["max_credits"],
        )
        check_out = PlanCheckDetailV2Out(
            total_credits=evaluated.total_credits,
            max_credits_per_term=evaluated.max_credits_per_term,
            valid=evaluated.valid,
            violations=evaluated.violations,
            warnings=evaluated.warnings,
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

    def list_plans(self, user_id: int) -> PlanListV2Out:
        """Trả danh sách mọi kế hoạch đã lưu của `user_id` theo thứ tự `semester` tăng dần (§6.11)."""
        profile = self.user_store.profile(user_id)
        if profile is None:
            raise profile_required()
        completed = int(profile["semesters_completed"])
        rows = self.user_store.plans(user_id)
        return PlanListV2Out(
            plans=[
                PlanSummaryV2Out(
                    semester=int(row["semester"]),
                    editable=classify_plan_semester(int(row["semester"]), completed) == SEMESTER_EDITABLE,
                    version=int(row["version"]),
                    course_codes=list(row["course_codes"]),
                    min_credits=row["min_credits"],
                    max_credits=row["max_credits"],
                    updated_at=row["updated_at"],
                )
                for row in rows
            ]
        )

    def upsert_plan(self, user_id: int, semester: int, body: PlanUpsertV2In) -> PlanDetailV2Out:
        """Tạo mới hoặc lưu phiên bản kế tiếp cho kế hoạch kỳ `semester` kèm kiểm tra tuần tự (§6.11)."""
        check_semester_range(semester)

        with self.user_store.transaction() as conn:
            profile = self.user_store.profile(user_id, conn=conn)
            if profile is None:
                raise profile_required()

            completed = int(profile["semesters_completed"])
            sem_kind = classify_plan_semester(semester, completed)
            target = next_semester(completed)
            if sem_kind == SEMESTER_READ_ONLY:
                raise _plan_read_only(semester, target)
            if sem_kind == SEMESTER_FUTURE:
                raise ApiError(
                    code="validation_error",
                    message="Dữ liệu gửi lên không hợp lệ.",
                    status=422,
                    details={"fields": {"semester": f"Chỉ sửa được kế hoạch của kỳ kế tiếp (kỳ {target})."}},
                )

            curriculum_code = str(profile["curriculum_code"])
            curriculum = self.repo.curriculum(curriculum_code)
            courses_df = self.repo.curriculum_courses(curriculum_code)
            curriculum_codes = courses_df["course_code"].astype(str).tolist()
            code_errors = validate_saved_course_codes(body.course_codes, curriculum_codes)
            if code_errors:
                raise ApiError(
                    code="validation_error",
                    message="Dữ liệu gửi lên không hợp lệ.",
                    status=422,
                    details={"fields": code_errors},
                )

            check_credit_window(curriculum, body.min_credits, body.max_credits)

            try:
                saved_plan = self.user_store.save_plan(
                    user_id,
                    semester,
                    body.course_codes,
                    min_credits=body.min_credits,
                    max_credits=body.max_credits,
                    expected_version=body.version,
                    conn=conn,
                )
            except PlanVersionConflict as exc:
                raise ApiError(
                    code="plan_version_conflict",
                    message="Kế hoạch đã được cập nhật ở thao tác khác.",
                    status=409,
                    details={"version": exc.current},
                ) from exc

            transcript = self.user_store.transcript(user_id, conn=conn)

        return self.build_plan_detail(profile, transcript, saved_plan, editable=True)

    def get_plan_detail(self, user_id: int, semester: int) -> PlanDetailV2Out:
        """Đọc kế hoạch của `semester` và tính phần `check` từ bảng điểm đã lưu (mục 6.11)."""
        check_semester_range(semester)
        profile = self.user_store.profile(user_id)
        if profile is None:
            raise profile_required()
        plan = self.user_store.plan(user_id, semester)
        if plan is None:
            raise ApiError(
                code="plan_not_found",
                message=f"Chưa có kế hoạch cho kỳ {semester}.",
                status=404,
                details={"semester": semester},
            )
        transcript = self.user_store.transcript(user_id)
        editable = classify_plan_semester(semester, int(profile["semesters_completed"])) == SEMESTER_EDITABLE
        return self.build_plan_detail(profile, transcript, plan, editable=editable)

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
            raise validation_error(exc.errors()) from exc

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
            remove_errors = validate_remove_codes(normalized_codes, current_codes)
            if remove_errors:
                raise ApiError(
                    code="validation_error",
                    message="Dữ liệu gửi lên không hợp lệ.",
                    status=422,
                    details={"fields": remove_errors},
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

        plan_detail = self.build_plan_detail(profile, transcript, updated_plan, editable=True)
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
            raise validation_error(exc.errors()) from exc

        token_hash = hash_token(body.undo_token) if body.undo_token is not None else None
        now = self._clock()

        with self.user_store.transaction() as conn:
            profile = self._require_editable_semester(user_id, semester, conn=conn)
            plan = self.user_store.plan(user_id, semester, conn=conn)
            snap = (
                self.user_store.undo_snapshot(user_id, semester, token_hash=token_hash, conn=conn)
                if plan is not None
                else None
            )
            reason = undo_unavailable_reason(snap, None if plan is None else int(plan["version"]), now)
            if reason is not None:
                raise _undo_unavailable(reason)

            if not self.user_store.consume_undo_snapshot(snap["snapshot_id"], now=now, conn=conn):
                # Request khác vừa hoàn tác, hoặc ảnh chụp vừa hết hạn giữa lúc đọc và lúc ghi.
                fresh = self.user_store.undo_snapshot(user_id, semester, token_hash=token_hash, conn=conn)
                consumed = fresh is not None and fresh["consumed_at"] is not None
                raise _undo_unavailable(UNDO_REASON_CONSUMED if consumed else UNDO_REASON_EXPIRED)

            previous = self.user_store.plan_version(user_id, semester, snap["version_before"], conn=conn)
            if previous is None:
                raise _undo_unavailable(UNDO_REASON_NONE)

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
                raise _undo_unavailable(UNDO_REASON_PLAN_CHANGED) from exc

            transcript = self.user_store.transcript(user_id, conn=conn)

        plan_detail = self.build_plan_detail(profile, transcript, restored_plan, editable=True)
        return PlanUndoV2Out(
            plan=plan_detail,
            restored_codes=list(snap["removed_codes"]),
        )

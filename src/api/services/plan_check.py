"""Dịch vụ kiểm tra kế hoạch học kỳ dùng chung cho `/v1` (`plan-check`) và `/v2` (`PlanUndoV2Service`).

Tập trung một chỗ duy nhất cho:
- Giải quyết mặc định `min_credits` (theo `TranscriptPlanCheckIn`) và `max_credits` (`min(max(20, min), cap)`).
- Tính `total_credits` qua `src.rules.plan.plan_total_credits()` (tính cả học phần không tính tốt nghiệp như `HUS1012`).
- Gọi `src.rules.plan.check_plan()` và dựng thông điệp giải thích `violations` / `warnings`.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import pandas as pd

import src.recommender
import src.rules.plan
from src import explain
from src.api.errors import ApiError
from src.api.schemas.recommendations import PlanViolationOut
from src.api.schemas.transcript import TranscriptPlanCheckIn, TranscriptWarningOut
from src.data.repository import Repository

DEFAULT_PLAN_CHECK_MIN_CREDITS = int(TranscriptPlanCheckIn.model_fields["min_credits"].default)


def check_credit_window(
    curriculum: Mapping[str, Any] | pd.Series,
    min_credits: int | None,
    max_credits: int | None,
) -> None:
    """Kiểm tra `min_credits` và `max_credits` không vượt `max_credits_per_term` của khung."""
    cap = int(curriculum["max_credits_per_term"])
    for field_name, value in (("min_credits", min_credits), ("max_credits", max_credits)):
        if value is not None and value > cap:
            raise ApiError(
                code="validation_error",
                message="Dữ liệu gửi lên không hợp lệ.",
                status=422,
                details={
                    "fields": {
                        field_name: (
                            f"không được vượt {cap} tín chỉ, mức tối đa một học kỳ của khung, "
                            f"nhận được {value}"
                        )
                    }
                },
            )


@dataclass(frozen=True)
class PlanCheckEvaluation:
    """Kết quả kiểm tra kế hoạch học kỳ sau khi giải quyết mặc định và chạy `check_plan()`."""

    min_credits: int
    max_credits: int
    total_credits: int
    max_credits_per_term: int
    valid: bool
    violations: list[PlanViolationOut]
    warnings: list[TranscriptWarningOut]


def default_plan_check_max_credits(curriculum: Mapping[str, Any] | pd.Series, min_credits: int) -> int:
    """Mặc định `max_credits` của plan-check: `min(max(20, min_credits), max_credits_per_term)` (§6.11–6.12)."""
    return min(
        max(src.recommender.DEFAULT_MAX_CREDITS, min_credits),
        int(curriculum["max_credits_per_term"]),
    )


def format_warnings(raw_warnings: Any, names: Mapping[str, str]) -> list[TranscriptWarningOut]:
    """Chuyển danh sách cảnh báo từ tầng luật/xếp hạng sang schema đầu ra (gọi `explain.warning_text`)."""
    warnings_out: list[TranscriptWarningOut] = []
    for warning in raw_warnings or []:
        text_val = warning.get("text")
        if text_val is None:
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


def evaluate_plan_check(
    repo: Repository,
    curriculum: Mapping[str, Any] | pd.Series,
    courses_df: pd.DataFrame,
    student: Mapping[str, Any] | pd.Series,
    course_codes: Sequence[str],
    *,
    min_credits: int | None = None,
    max_credits: int | None = None,
) -> PlanCheckEvaluation:
    """Chạy lõi kiểm tra kế hoạch cho cả endpoint `/v1/.../plan-check` và dịch vụ `/v2`."""
    resolved_min = min_credits if min_credits is not None else DEFAULT_PLAN_CHECK_MIN_CREDITS
    resolved_max = (
        max_credits if max_credits is not None else default_plan_check_max_credits(curriculum, resolved_min)
    )
    cap = int(curriculum["max_credits_per_term"])
    total_credits = src.rules.plan.plan_total_credits(courses_df, course_codes)

    violations_raw = src.rules.plan.check_plan(
        repo,
        student,
        course_codes,
        min_credits=resolved_min,
        max_credits=resolved_max,
    )

    courses_by_code: dict[str, dict[str, Any]] = {
        str(r["course_code"]): {**r.to_dict(), "course_code": str(r["course_code"])}
        for _, r in courses_df.iterrows()
    }
    names = {code: str(c["course_name"]) for code, c in courses_by_code.items()}

    violations_list: list[PlanViolationOut] = []
    for v in violations_raw:
        c_obj = courses_by_code.get(v.get("course_code"))
        text_val = (
            v["text"]
            if v.get("text") is not None
            else explain.violation_text(
                v,
                c_obj,
                names,
                requested_min_credits=resolved_min,
            )
        )
        violations_list.append(
            PlanViolationOut(
                code=str(v["code"]),
                course_code=v.get("course_code"),
                text=text_val,
                data=dict(v.get("data", {})),
            )
        )

    return PlanCheckEvaluation(
        min_credits=resolved_min,
        max_credits=resolved_max,
        total_credits=total_credits,
        max_credits_per_term=cap,
        valid=len(violations_list) == 0,
        violations=violations_list,
        warnings=format_warnings(student.get("warnings"), names),
    )

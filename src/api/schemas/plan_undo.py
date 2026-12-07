"""Schema Pydantic cho thao tác bỏ môn khỏi kế hoạch và hoàn tác v2 (VT097-2, hợp đồng v2 mục 6.11–6.12)."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator, model_validator
from pydantic_core import InitErrorDetails, PydanticCustomError, ValidationError

from src.api.schemas.auth import _to_vn_timezone
from src.api.schemas.recommendations import PlanViolationOut
from src.api.schemas.transcript import TranscriptWarningOut, _validate_credit_window_order
from src.recommender import MIN_CREDITS_FLOOR
from src.rules.saved_plan import MAX_PLAN_COURSES, MAX_REMOVE_COURSES, MIN_REMOVE_COURSES

MIN_COURSE_CODE_LEN = 3
MAX_COURSE_CODE_LEN = 16
MIN_UNDO_TOKEN_LEN = 6
MAX_UNDO_TOKEN_LEN = 64
COURSE_CODE_PATTERN = re.compile(r"^[A-Z0-9_\-]+$")

UndoUnavailableReason = Literal["none", "consumed", "expired", "plan_changed"]


def normalize_and_validate_course_code(raw_code: str) -> str:
    """Chuẩn hóa và kiểm tra một mã học phần thuộc tập bỏ khỏi kế hoạch."""
    cleaned = raw_code.strip()
    if not (MIN_COURSE_CODE_LEN <= len(cleaned) <= MAX_COURSE_CODE_LEN):
        raise PydanticCustomError(
            "course_code_length",
            "Độ dài mã học phần sau khi bỏ khoảng trắng phải thuộc [{min_len}, {max_len}].",
            {"min_len": MIN_COURSE_CODE_LEN, "max_len": MAX_COURSE_CODE_LEN},
        )
    if not COURSE_CODE_PATTERN.match(cleaned):
        raise PydanticCustomError(
            "course_code_pattern",
            "Mã học phần chứa ký tự không hợp lệ.",
        )
    return cleaned


def normalize_and_validate_undo_token(raw_token: str) -> str:
    """Chuẩn hóa và kiểm tra biên độ dài `undo_token`."""
    cleaned = raw_token.strip()
    if not (MIN_UNDO_TOKEN_LEN <= len(cleaned) <= MAX_UNDO_TOKEN_LEN):
        raise PydanticCustomError(
            "undo_token_length",
            "Độ dài undo_token phải thuộc [{min_len}, {max_len}].",
            {"min_len": MIN_UNDO_TOKEN_LEN, "max_len": MAX_UNDO_TOKEN_LEN},
        )
    return cleaned


class PlanRemoveV2In(BaseModel):
    """Body cho `POST /v2/me/plans/{semester}/remove` (mục 6.12)."""

    model_config = ConfigDict(extra="forbid")

    course_codes: list[StrictStr] = Field(..., min_length=MIN_REMOVE_COURSES, max_length=MAX_REMOVE_COURSES)

    @field_validator("course_codes")
    @classmethod
    def _validate_course_codes(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        errors: list[InitErrorDetails] = []
        for idx, raw in enumerate(values):
            try:
                code = normalize_and_validate_course_code(raw)
            except PydanticCustomError as exc:
                errors.append(InitErrorDetails(type=exc, loc=(idx,), input=raw))
                continue
            if code in seen:
                errors.append(
                    InitErrorDetails(
                        type=PydanticCustomError("duplicate_remove_code", "Mã học phần bị lặp trong yêu cầu bỏ môn."),
                        loc=(idx,),
                        input=raw,
                    )
                )
                continue
            seen.add(code)
            normalized.append(code)
        if errors:
            raise ValidationError.from_exception_data(title=cls.__name__, line_errors=errors)
        return normalized


class PlanUndoV2In(BaseModel):
    """Body cho `POST /v2/me/plans/{semester}/undo` (mục 6.12)."""

    model_config = ConfigDict(extra="forbid")

    undo_token: StrictStr | None = None

    @field_validator("undo_token")
    @classmethod
    def _validate_undo_token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_and_validate_undo_token(value)


class PlanCheckDetailV2Out(BaseModel):
    """Phần `check` nhúng trong phản hồi kế hoạch v2 (mục 6.11)."""

    total_credits: int
    max_credits_per_term: int
    valid: bool
    violations: list[PlanViolationOut] = Field(default_factory=list)
    warnings: list[TranscriptWarningOut] = Field(default_factory=list)


class PlanSummaryV2Out(BaseModel):
    """Thông tin tóm tắt một kế hoạch học kỳ trong `GET /v2/me/plans` (mục 6.11)."""

    semester: int
    editable: bool
    version: int
    course_codes: list[str]
    min_credits: int | None = None
    max_credits: int | None = None
    updated_at: datetime

    @field_validator("updated_at")
    @classmethod
    def _normalize_updated_at(cls, value: datetime) -> datetime:
        return _to_vn_timezone(value)


class PlanListV2Out(BaseModel):
    """Phản hồi cho `GET /v2/me/plans` (mục 6.11)."""

    plans: list[PlanSummaryV2Out] = Field(default_factory=list)


class PlanDetailV2Out(PlanSummaryV2Out):
    """Thông tin chi tiết một kế hoạch học kỳ kèm `check` (mục 6.11)."""

    check: PlanCheckDetailV2Out


class PlanUpsertV2In(BaseModel):
    """Body cho `PUT /v2/me/plans/{semester}` (mục 6.11)."""

    model_config = ConfigDict(extra="forbid")

    course_codes: list[Annotated[StrictStr, Field(min_length=1, max_length=32)]] = Field(
        ...,
        max_length=MAX_PLAN_COURSES,
    )
    min_credits: StrictInt | None = Field(default=None, ge=MIN_CREDITS_FLOOR, le=40)
    max_credits: StrictInt | None = Field(default=None, ge=MIN_CREDITS_FLOOR, le=40)
    version: StrictInt | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _check_credit_window(self) -> PlanUpsertV2In:
        if self.min_credits is not None and self.max_credits is not None:
            _validate_credit_window_order(self.__class__.__name__, self.min_credits, self.max_credits)
        return self


class UndoSnapshotV2Out(BaseModel):
    """Thông tin token hoàn tác trả về sau khi bỏ môn (mục 6.12)."""

    undo_token: str
    removed_codes: list[str]
    expires_at: datetime

    @field_validator("expires_at")
    @classmethod
    def _normalize_expires_at(cls, value: datetime) -> datetime:
        return _to_vn_timezone(value)


class PlanRemoveV2Out(BaseModel):
    """Phản hồi của thao tác bỏ môn khỏi kế hoạch (mục 6.12)."""

    plan: PlanDetailV2Out
    undo: UndoSnapshotV2Out


class PlanUndoV2Out(BaseModel):
    """Phản hồi của thao tác hoàn tác bỏ môn (mục 6.12)."""

    plan: PlanDetailV2Out
    restored_codes: list[str]

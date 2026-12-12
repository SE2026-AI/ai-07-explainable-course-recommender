"""Schema Pydantic cho các endpoint dữ liệu học tập `/v2/me/*` (hợp đồng v2 mục 6.7–6.10)."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator, model_validator

from src.api.schemas.auth import _to_vn_timezone
from src.api.schemas.transcript import (
    TranscriptOut,
    _StrictFloatDict,
    _validate_credit_window_order,
)
from src.recommender import DEFAULT_MIN_CREDITS, MIN_CREDITS_FLOOR


class MeProfileUpdateIn(BaseModel):
    """Body cho `PUT /v2/me/profile` (hợp đồng v2 mục 6.7)."""

    model_config = ConfigDict(extra="forbid")

    curriculum_code: StrictStr = Field(..., min_length=1, max_length=50)
    cohort_year: StrictInt | None = Field(default=None, ge=2000, le=2100)


class SavedTranscriptResultOut(BaseModel):
    """Một dòng kết quả học tập trong phản hồi bảng điểm đã lưu (hợp đồng v2 mục 6.8)."""

    course_code: str
    semester: int
    score: float | None = None
    exempted: bool | None = None


class SavedTranscriptOut(BaseModel):
    """Phản hồi cho `GET` và `PUT /v2/me/transcript` (hợp đồng v2 mục 6.8)."""

    curriculum_code: str
    semesters_completed: int
    results: list[SavedTranscriptResultOut] = Field(default_factory=list)
    updated_at: datetime | None = None

    @field_validator("updated_at")
    @classmethod
    def _normalize_updated_at(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _to_vn_timezone(value)


class GraduationConditionOut(BaseModel):
    """Một điều kiện tốt nghiệp không tính vào tổng tín chỉ trong `GET /v2/me/progress` (mục 6.9)."""

    block_code: str
    block_name: str
    met: bool
    missing_courses: list[str] = Field(default_factory=list)
    text: str


class MeProgressOut(TranscriptOut):
    """Phản hồi cho `GET /v2/me/progress` (hợp đồng v2 mục 6.9): mục 6.10 v1 cộng thêm điều kiện tốt nghiệp."""

    graduation_conditions: list[GraduationConditionOut] = Field(default_factory=list)


class MeRecommendationsIn(BaseModel):
    """Body cho `POST /v2/me/recommendations` (mục 6.10): như §6.11 v1 nhưng bỏ `semesters_completed` và `results`."""

    model_config = ConfigDict(extra="forbid")

    min_credits: StrictInt = Field(default=DEFAULT_MIN_CREDITS, ge=MIN_CREDITS_FLOOR, le=40)
    max_credits: StrictInt | None = Field(default=None, ge=MIN_CREDITS_FLOOR, le=40)
    skip: list[Annotated[StrictStr, Field(min_length=1, max_length=32)]] = Field(default_factory=list, max_length=200)
    include: list[Annotated[StrictStr, Field(min_length=1, max_length=32)]] = Field(default_factory=list, max_length=200)
    weights: dict[StrictStr, _StrictFloatDict] | None = Field(default=None)

    @model_validator(mode="after")
    def _check_credit_window(self) -> MeRecommendationsIn:
        _validate_credit_window_order(self.__class__.__name__, self.min_credits, self.max_credits)
        return self

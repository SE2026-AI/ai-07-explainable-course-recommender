"""Schema Pydantic cho các endpoint dữ liệu học tập `/v2/me/*` (hợp đồng v2 mục 6.7–6.10)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator

from src.api.schemas.auth import _to_vn_timezone
from src.api.schemas.transcript import (
    RecommendationOptionsIn,
    TranscriptOut,
)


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


class MeRecommendationsIn(RecommendationOptionsIn):
    """Body cho `POST /v2/me/recommendations` (mục 6.10): như §6.11 v1 nhưng bỏ `semesters_completed` và `results`."""

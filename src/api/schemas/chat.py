"""Chat chỉ đọc: client gửi câu hỏi/lựa chọn, không gửi bảng điểm hay định danh tài khoản."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator


class ChatMessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: StrictStr = Field(min_length=1, max_length=1000)
    context: Literal["recommendations", "progress", "plan"] = "recommendations"
    course_code: StrictStr | None = Field(default=None, min_length=1, max_length=32)
    semester: StrictInt | None = Field(default=None, ge=1, le=12)
    min_credits: StrictInt = Field(default=10, ge=10, le=40)
    max_credits: StrictInt | None = Field(default=None, ge=10, le=40)
    allow_model: StrictBool = False

    @model_validator(mode="after")
    def credit_window(self):
        if self.max_credits is not None and self.max_credits < self.min_credits:
            raise ValueError("Tín chỉ tối đa không được nhỏ hơn tín chỉ tối thiểu.")
        return self


class ChatEvidenceOut(BaseModel):
    id: str
    source: str
    path: str
    text: str
    course_code: str | None = None


class ChatMessageOut(BaseModel):
    answer: str
    mode: Literal["paraphrase", "fallback", "clarification", "out_of_scope", "read_only"]
    evidence: list[ChatEvidenceOut] = Field(default_factory=list)
    choices: list[str] = Field(default_factory=list)
    data_at: datetime
    notice: str | None = None

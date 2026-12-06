"""Schema Pydantic cho các endpoint xác thực và tài khoản /v2 (hợp đồng v2 mục 2, 3 và 6.1–6.6)."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator
from pydantic_core import PydanticCustomError

UserRole = Literal["student", "admin"]

_VN_TZ = timezone(timedelta(hours=7))
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)


def validate_and_normalize_email(value: str) -> str:
    """Chuẩn hóa (`strip().lower()`) và kiểm tra định dạng email không cần phụ thuộc ngoài."""
    cleaned = value.strip().lower()
    if len(cleaned) > 254 or not _EMAIL_RE.match(cleaned) or ".." in cleaned.split("@", 1)[0]:
        raise PydanticCustomError("email_format", "Email không đúng định dạng.")
    return cleaned


def _to_vn_timezone(value: datetime) -> datetime:
    """Chuẩn hóa mốc thời gian về múi giờ +07:00 theo quy ước ISO 8601 ở hợp đồng v2 mục 3."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC).astimezone(_VN_TZ)
    return value.astimezone(_VN_TZ)


_PasswordField = Annotated[StrictStr, Field(min_length=8, max_length=128)]
_NonEmptyPasswordField = Annotated[StrictStr, Field(min_length=1, max_length=128)]


class AuthCredentialsIn(BaseModel):
    """Body cho `POST /v2/auth/register` và `POST /v2/auth/login` (mục 6.1–6.2)."""

    model_config = ConfigDict(extra="forbid")

    email: StrictStr
    password: _PasswordField

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str) -> str:
        return validate_and_normalize_email(value)


class EmptyBodyIn(BaseModel):
    """Body rỗng `{}` cho `POST /v2/auth/logout` (mục 6.3)."""

    model_config = ConfigDict(extra="forbid")


class DeleteAccountIn(BaseModel):
    """Body xác nhận mật khẩu khi xóa tài khoản `DELETE /v2/me` (mục 6.5)."""

    model_config = ConfigDict(extra="forbid")

    password: _NonEmptyPasswordField


class ChangePasswordIn(BaseModel):
    """Body đổi mật khẩu `POST /v2/me/password` (mục 6.6)."""

    model_config = ConfigDict(extra="forbid")

    current_password: _NonEmptyPasswordField
    new_password: _PasswordField


class UserOut(BaseModel):
    """Thông tin công khai của tài khoản (tuyệt đối không có `id` nội bộ hay `password_hash`)."""

    user_id: str
    email: str
    role: UserRole
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def _normalize_created_at(cls, value: datetime) -> datetime:
        return _to_vn_timezone(value)


class AuthSessionOut(BaseModel):
    """Phản hồi khi đăng ký hoặc đăng nhập thành công (mục 6.1–6.2)."""

    user: UserOut


class MeProfileOut(BaseModel):
    """Hồ sơ khung chương trình của người dùng đang đăng nhập (mục 6.4)."""

    university_code: str
    curriculum_code: str
    cohort_year: int | None = None
    semesters_completed: int
    updated_at: datetime

    @field_validator("updated_at")
    @classmethod
    def _normalize_updated_at(cls, value: datetime) -> datetime:
        return _to_vn_timezone(value)


class MeOut(BaseModel):
    """Phản hồi cho `GET /v2/me` (mục 6.4): `profile` là `null` nếu chưa chọn khung."""

    user: UserOut
    profile: MeProfileOut | None = None

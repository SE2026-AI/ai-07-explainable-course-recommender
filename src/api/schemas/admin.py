"""Schema Pydantic cho các endpoint quản trị `/v2/admin/*` (hợp đồng v2 mục 6.13–6.15)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from src.api.schemas.auth import UserOut, _PasswordField

CurriculumStatus = Literal["draft", "active", "retired"]


class AdminUserListOut(BaseModel):
    """Phản hồi danh sách tài khoản tìm theo email `GET /v2/admin/users` (mục 6.13)."""

    users: list[UserOut]


class AdminResetPasswordIn(BaseModel):
    """Body đặt lại mật khẩu tài khoản `POST /v2/admin/users/{user_id}/reset-password` (mục 6.13)."""

    model_config = ConfigDict(extra="forbid")

    new_password: _PasswordField


class AdminCurriculumSummaryOut(BaseModel):
    """Thông tin tóm tắt một khung CTĐT trong `GET /v2/admin/curricula` (mục 6.14)."""

    curriculum_code: str
    name: str
    major_code: str
    total_credits: int
    status: CurriculumStatus
    student_count: int


class AdminCurriculumListOut(BaseModel):
    """Phản hồi danh sách khung CTĐT `GET /v2/admin/curricula` (mục 6.14)."""

    curricula: list[AdminCurriculumSummaryOut]


class AdminCurriculumStatusOut(BaseModel):
    """Phản hồi mã khung và trạng thái sau khi tạo, cập nhật hoặc chuyển trạng thái (mục 6.14–6.15)."""

    curriculum_code: str
    status: CurriculumStatus

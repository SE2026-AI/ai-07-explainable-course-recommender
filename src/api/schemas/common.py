"""Schema dùng chung cho lỗi và phản hồi HTTP chuẩn."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    """Nội dung trường 'error' trong response lỗi theo hợp đồng mục 5."""
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """Dạng lỗi duy nhất của API."""
    error: ErrorBody


ERROR_RESPONSES: dict[int | str, Any] = {
    404: {"model": ErrorResponse, "description": "Tài nguyên không tìm thấy"},
    409: {"model": ErrorResponse, "description": "Xung đột nghiệp vụ (no_primary_program)"},
    422: {"model": ErrorResponse, "description": "Dữ liệu không hợp lệ hoặc chứa khóa lạ"},
    500: {"model": ErrorResponse, "description": "Lỗi nội bộ hệ thống"},
}

V2_ERROR_RESPONSES: dict[int | str, Any] = {
    401: {"model": ErrorResponse, "description": "Chưa đăng nhập hoặc sai thông tin đăng nhập"},
    403: {"model": ErrorResponse, "description": "Không đủ quyền hoặc vi phạm kiểm tra CSRF"},
    404: {"model": ErrorResponse, "description": "Tài nguyên không tìm thấy"},
    409: {"model": ErrorResponse, "description": "Xung đột nghiệp vụ (email_taken, last_admin, ...)"},
    422: {"model": ErrorResponse, "description": "Dữ liệu không hợp lệ hoặc chứa khóa lạ"},
    429: {"model": ErrorResponse, "description": "Quá nhiều lần đăng nhập sai"},
    500: {"model": ErrorResponse, "description": "Lỗi nội bộ hệ thống"},
}

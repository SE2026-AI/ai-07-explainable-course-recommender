"""Định nghĩa lớp lỗi và exception handlers cho FastAPI theo hợp đồng API v1 mục 5.

Định dạng lỗi chuẩn:
{
  "error": {
    "code": "snake_case",
    "message": "...",
    "details": {}
  }
}

Quy định:
- code: snake_case thường.
- message: tiếng Việt dành cho người đọc.
- details: object (dict), không phải list.
- Tuyệt đối KHÔNG có request_id.
- Áp dụng cả cho validation_error (422) và internal_error (500, không lộ thông tin nội bộ).
"""
from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, get_args

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic_core.core_schema import ErrorType
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("api.errors")


class ApiError(Exception):
    """Lỗi nghiệp vụ của API – handler sẽ chuyển thành JSON chuẩn."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details: dict[str, Any] = details if details is not None else {}


def _format_error_response(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details if details is not None else {},
        }
    }


def _format_loc(loc: Sequence[Any]) -> str:
    """Chuyển `loc` của Pydantic sang đường dẫn kiểu JavaScript (hợp đồng mục 5).

    Ví dụ: `("body", "results", 3, "score")` -> `"results[3].score"`,
    `("body", "include", 0)` -> `"include[0]"`, `("query", "limit")` -> `"limit"`.
    """
    parts = list(loc)
    if parts and parts[0] in ("body", "query", "path", "header", "cookie"):
        parts = parts[1:]
    if not parts:
        return "body"
    path = ""
    for part in parts:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path = f"{path}.{part}" if path else str(part)
    return path


_GENERIC_MESSAGE = "Giá trị không hợp lệ."

# Câu tiếng Việt cho các loại lỗi có sẵn của Pydantic; `{...}` lấy từ `ctx` của lỗi.
_VI_MESSAGES: dict[str, str] = {
    "missing": "Thiếu trường bắt buộc.",
    "extra_forbidden": "Trường này không được phép.",
    "json_invalid": "JSON không hợp lệ.",
    "json_type": "Dữ liệu phải là JSON.",
    "model_type": "Phải là một đối tượng.",
    "model_attributes_type": "Phải là một đối tượng.",
    "dict_type": "Phải là một đối tượng.",
    "mapping_type": "Phải là một đối tượng.",
    "list_type": "Phải là một danh sách.",
    "tuple_type": "Phải là một danh sách.",
    "set_type": "Phải là một danh sách.",
    "iterable_type": "Phải là một danh sách.",
    "string_type": "Phải là chuỗi ký tự.",
    "string_too_short": "Phải có ít nhất {min_length} ký tự.",
    "string_too_long": "Không được dài quá {max_length} ký tự.",
    "string_pattern_mismatch": "Không đúng định dạng.",
    "too_short": "Phải có ít nhất {min_length} phần tử.",
    "too_long": "Không được quá {max_length} phần tử.",
    "int_type": "Phải là số nguyên.",
    "int_parsing": "Phải là số nguyên.",
    "int_from_float": "Phải là số nguyên, không có phần thập phân.",
    "float_type": "Phải là số.",
    "float_parsing": "Phải là số.",
    "decimal_type": "Phải là số.",
    "decimal_parsing": "Phải là số.",
    "finite_number": "Phải là số hữu hạn.",
    "bool_type": "Phải là true hoặc false.",
    "bool_parsing": "Phải là true hoặc false.",
    "greater_than": "Phải lớn hơn {gt}.",
    "greater_than_equal": "Phải lớn hơn hoặc bằng {ge}.",
    "less_than": "Phải nhỏ hơn {lt}.",
    "less_than_equal": "Phải nhỏ hơn hoặc bằng {le}.",
    "multiple_of": "Phải là bội số của {multiple_of}.",
    "literal_error": "Phải là một trong các giá trị: {expected}.",
    "enum": "Phải là một trong các giá trị: {expected}.",
    "none_required": "Phải để trống (null).",
    "uuid_type": "Phải là UUID hợp lệ.",
    "uuid_parsing": "Phải là UUID hợp lệ.",
    "date_type": "Phải là ngày hợp lệ.",
    "date_parsing": "Phải là ngày hợp lệ.",
    "datetime_type": "Phải là ngày giờ hợp lệ.",
    "datetime_parsing": "Phải là ngày giờ hợp lệ.",
}

# Mọi loại lỗi có sẵn của Pydantic. Loại không nằm ở đây là lỗi tự dựng (`PydanticCustomError`), đã viết tiếng Việt.
_BUILTIN_ERROR_TYPES = frozenset(get_args(ErrorType))


def _vietnamese_message(error: Mapping[str, Any]) -> str:
    """Câu lỗi tiếng Việt cho một lỗi Pydantic; lỗi tự dựng giữ nguyên câu của nó (FIX-8)."""
    error_type = error.get("type")
    message = str(error.get("msg") or _GENERIC_MESSAGE)
    if error_type is None or error_type not in _BUILTIN_ERROR_TYPES:
        return message
    ctx = dict(error.get("ctx") or {})
    if error_type in ("value_error", "assertion_error"):
        # `ValueError` trong validator: câu nằm trong `ctx.error`, `msg` có thêm tiền tố tiếng Anh "Value error, ".
        reason = ctx.get("error")
        return str(reason) if reason is not None else _GENERIC_MESSAGE
    template = _VI_MESSAGES.get(str(error_type))
    if template is None:
        return _GENERIC_MESSAGE
    if "expected" in ctx:
        ctx["expected"] = str(ctx["expected"]).replace(" or ", " hoặc ")
    try:
        return template.format(**ctx)
    except (KeyError, IndexError, ValueError):
        return _GENERIC_MESSAGE


def validation_error(errors: Iterable[Mapping[str, Any]]) -> ApiError:
    """Chuyển danh sách lỗi Pydantic sang `422 validation_error` với `details.fields` theo đường dẫn trường.

    Handler `RequestValidationError` và các dịch vụ tự validate (ví dụ `PlanUndoV2Service`) cùng gọi hàm này,
    để mọi lỗi 422 dựng ở một chỗ. Câu lỗi luôn bằng tiếng Việt; một trường có nhiều lỗi thì nối các câu bằng
    `"; "` thay vì để lỗi sau ghi đè lỗi trước.
    """
    fields_error: dict[str, str] = {}
    for error in errors:
        field = _format_loc(error.get("loc", ()))
        message = _vietnamese_message(error)
        previous = fields_error.get(field)
        if previous is None:
            fields_error[field] = message
        elif message not in previous.split("; "):
            fields_error[field] = f"{previous}; {message}"
    return ApiError(
        code="validation_error",
        message="Dữ liệu gửi lên không hợp lệ.",
        status=422,
        details={"fields": fields_error},
    )


def register_handlers(app: FastAPI) -> None:
    """Đăng ký tất cả exception handlers vào ứng dụng FastAPI."""

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            content=_format_error_response(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        """Xử lý lỗi validate của Pydantic/FastAPI -> 422 validation_error."""
        error = validation_error(exc.errors())
        return JSONResponse(
            status_code=error.status,
            content=_format_error_response(error.code, error.message, error.details),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        """Bắt 404 route và các lỗi HTTP của Starlette."""
        if exc.status_code == 404:
            code = "route_not_found"
            message = f"Đường dẫn '{request.url.path}' không tồn tại."
            details = {"path": request.url.path}
        elif exc.status_code == 405:
            code = "method_not_allowed"
            message = f"Phương thức HTTP '{request.method}' không được hỗ trợ cho đường dẫn này."
            details = {"method": request.method, "path": request.url.path}
        else:
            code = "http_error"
            message = str(exc.detail) if exc.detail else "Lỗi HTTP không xác định."
            details = {}

        return JSONResponse(
            status_code=exc.status_code,
            content=_format_error_response(code, message, details),
        )

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
        """Bắt mọi lỗi không lường trước -> 500 internal_error (KHÔNG lộ thông tin nội bộ)."""
        logger.exception("Lỗi không lường trước: %s", exc)
        return JSONResponse(
            status_code=500,
            content=_format_error_response(
                code="internal_error",
                message="Đã xảy ra lỗi nội bộ. Vui lòng thử lại sau.",
                details={},
            ),
        )

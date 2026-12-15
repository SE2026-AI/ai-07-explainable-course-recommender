"""Tiện ích bảo mật, phiên đăng nhập và chống CSRF cho API v2 (AUTH-1, #62).

Quy định hợp đồng v2 mục 2:
- Băm mật khẩu bằng argon2id (`argon2-cffi`).
- Cookie `ai07_session`: 32 byte ngẫu nhiên, `HttpOnly`, `Secure` (mặc định bật; tắt được khi chạy HTTP nội bộ qua
  `COOKIE_SECURE=0`), `SameSite=Lax`, `Path=/`, sống 7 ngày; database chỉ lưu SHA-256 hex của token.
- Chống CSRF: mọi request ghi (`POST`, `PUT`, `DELETE`, `PATCH`) dưới `/v2` bắt buộc `Content-Type: application/json`,
  và nếu có header `Origin` thì phải trùng nguồn web; sai trả `403 forbidden`.
- Không log mật khẩu, cookie hay email đầy đủ: dùng `mask_email()` khi cần ghi log.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Request, Response
from fastapi.responses import JSONResponse

from src.api.errors import _format_error_response
from src.api.version import API_V2_VERSION

SESSION_COOKIE_NAME = "ai07_session"
SESSION_TTL_DAYS = 7
SESSION_TTL = timedelta(days=SESSION_TTL_DAYS)
SESSION_MAX_AGE_SECONDS = SESSION_TTL_DAYS * 86400
IP_HASH_KEY_ENV = "IP_HASH_KEY"
IP_HASH_KEY_MIN_LENGTH = 32
APP_ENV_ENV = "APP_ENV"
COOKIE_SECURE_ENV = "COOKIE_SECURE"

logger = logging.getLogger(__name__)

# Tham số argon2id tối thiểu OWASP khuyến nghị: 19 MiB bộ nhớ, 2 vòng, 1 luồng. Mặc định của argon2-cffi (64 MiB,
# 3 vòng, 4 luồng) làm 50 lần đăng nhập cùng lúc mất gần 4 giây trên máy 12 lõi, vì mỗi lần kiểm chiếm 64 MiB và
# 4 luồng; mức này còn khoảng 0,5 giây. Hash cũ vẫn kiểm được: tham số nằm trong chính chuỗi hash.
_PASSWORD_HASHER = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1, type=Type.ID)
# Hash giả dựng sẵn để xác thực giả khi email không tồn tại, tránh lộ tài khoản qua sai lệch thời gian phản hồi.
_DUMMY_PASSWORD_HASH = _PASSWORD_HASHER.hash("ai07-constant-time-dummy-password")
_WRITE_METHODS = frozenset({"POST", "PUT", "DELETE", "PATCH"})
_DEV_ENV_VALUES = frozenset({"dev", "development", "local"})
_DISABLED_COOKIE_VALUES = frozenset({"0", "false", "no", "off"})


def hash_password(password: str) -> str:
    """Băm mật khẩu bằng argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Kiểm tra mật khẩu thuần khớp với chuỗi băm argon2id."""
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(password: str) -> None:
    """Chạy phép kiểm tra argon2id giả để giữ thời gian phản hồi tương đương khi email không tồn tại."""
    verify_password(password, _DUMMY_PASSWORD_HASH)


def needs_rehash(password_hash: str) -> bool:
    """Kiểm tra hash hiện có cần băm lại theo tham số argon2 mới hay không."""
    return _PASSWORD_HASHER.check_needs_rehash(password_hash)


def generate_session_token() -> str:
    """Sinh token phiên ngẫu nhiên từ 32 byte mật mã (`secrets.token_urlsafe(32)`)."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Băm SHA-256 hex (64 ký tự) của token phiên hoặc `undo_token` để lưu xuống database."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def validate_ip_hash_key() -> bytes:
    """Đọc và kiểm tra khóa bí mật `IP_HASH_KEY` (>= 32 ký tự) để băm IP đăng nhập."""
    raw_key = os.environ.get(IP_HASH_KEY_ENV, "")
    if not raw_key.strip() or len(raw_key) < IP_HASH_KEY_MIN_LENGTH:
        raise RuntimeError(
            f"Thiếu hoặc không hợp lệ biến môi trường {IP_HASH_KEY_ENV}: "
            f"cần chuỗi bí mật dài ít nhất {IP_HASH_KEY_MIN_LENGTH} ký tự để băm địa chỉ IP."
        )
    return raw_key.encode("utf-8")


def hash_ip(ip: str | None) -> str | None:
    """Băm HMAC-SHA-256 hex (64 ký tự) của địa chỉ IP với khóa bí mật `IP_HASH_KEY`."""
    if not ip:
        return None
    cleaned = ip.strip()
    if not cleaned:
        return None
    return hmac.new(validate_ip_hash_key(), cleaned.encode("utf-8"), hashlib.sha256).hexdigest()


def client_ip(request: Request) -> str | None:
    """Lấy địa chỉ IP kết nối trực tiếp của client (`request.client.host`)."""
    return request.client.host if request.client else None


def mask_email(email: str) -> str:
    """Che bớt phần tên trước `@` khi ghi log theo hợp đồng v2 mục 2.5 (`s***@hus.edu.vn`)."""
    cleaned = email.strip().lower()
    local, sep, domain = cleaned.partition("@")
    if not sep:
        return "***"
    if len(local) <= 1:
        return f"***@{domain}"
    return f"{local[0]}***@{domain}"


def is_dev_environment() -> bool:
    """Xác định môi trường dev cục bộ theo biến `APP_ENV` (`dev`, `development`, `local`)."""
    return os.environ.get(APP_ENV_ENV, "").strip().lower() in _DEV_ENV_VALUES


def cookie_secure_enabled() -> bool:
    """Bật cờ `Secure` mặc định theo hợp đồng v2 mục 2.2; cho phép đặt `COOKIE_SECURE=0` khi dev HTTP."""
    flag = os.environ.get(COOKIE_SECURE_ENV, "1").strip().lower()
    return flag not in _DISABLED_COOKIE_VALUES


def validate_startup_config() -> None:
    """Kiểm tra biến môi trường bắt buộc lúc khởi động và cảnh báo nếu tắt `COOKIE_SECURE` ngoài dev."""
    validate_ip_hash_key()
    if not cookie_secure_enabled() and not is_dev_environment():
        logger.warning(
            "Cấu hình không an toàn: COOKIE_SECURE đang bị tắt (%s) ngoài môi trường dev (APP_ENV=%s).",
            os.environ.get(COOKIE_SECURE_ENV, ""),
            os.environ.get(APP_ENV_ENV, "") or "unset",
        )


def set_session_cookie(response: Response, raw_token: str) -> None:
    """Gắn cookie `ai07_session` (`HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`, 7 ngày)."""
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=SESSION_MAX_AGE_SECONDS,
        path="/",
        httponly=True,
        secure=cookie_secure_enabled(),
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    """Xóa cookie `ai07_session` khi đăng xuất hoặc xóa tài khoản."""
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=cookie_secure_enabled(),
        samesite="lax",
    )


def _normalize_origin(raw_origin: str) -> str | None:
    """Chuẩn hóa header `Origin` về dạng `scheme://host[:port]`; trả `None` nếu sai dạng hoặc là `null`."""
    cleaned = raw_origin.strip()
    if not cleaned or cleaned.lower() == "null":
        return None
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.netloc:
        return None
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment or parsed.username or parsed.password:
        return None
    return f"{scheme}://{parsed.netloc.lower()}"


def _allowed_origins(request: Request) -> set[str]:
    """Tập nguồn web được phép theo biến môi trường `WEB_ORIGIN`/`ALLOWED_ORIGINS` hoặc cùng origin với request."""
    configured = os.environ.get("WEB_ORIGIN") or os.environ.get("ALLOWED_ORIGINS") or ""
    explicit = {
        norm
        for part in configured.split(",")
        if part.strip()
        if (norm := _normalize_origin(part)) is not None
    }
    if explicit:
        return explicit

    host = request.headers.get("host", "").strip().lower()
    if not host:
        return set()
    proto_header = request.headers.get("x-forwarded-proto", "")
    scheme = (proto_header.split(",", 1)[0].strip() or request.url.scheme or "http").lower()
    return {f"{scheme}://{host}"}


def verify_v2_csrf(request: Request) -> JSONResponse | None:
    """Kiểm tra CSRF cho mọi request ghi dưới `/v2/*` trước khi parse JSON body (hợp đồng v2 mục 2.2)."""
    v2_prefix = f"/{API_V2_VERSION}"
    path = request.url.path
    if path != v2_prefix and not path.startswith(f"{v2_prefix}/"):
        return None
    if request.method.upper() not in _WRITE_METHODS:
        return None

    content_type = request.headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type != "application/json":
        return JSONResponse(
            status_code=403,
            content=_format_error_response(
                code="forbidden",
                message="Yêu cầu ghi dữ liệu phải dùng Content-Type: application/json.",
                details={},
            ),
        )

    raw_origin = request.headers.get("origin")
    if raw_origin is not None:
        normalized_origin = _normalize_origin(raw_origin)
        if normalized_origin is None or normalized_origin not in _allowed_origins(request):
            return JSONResponse(
                status_code=403,
                content=_format_error_response(
                    code="forbidden",
                    message="Nguồn gửi yêu cầu (Origin) không được phép.",
                    details={},
                ),
            )
    return None

"""Router các endpoint xác thực và quản lý tài khoản /v2 (hợp đồng v2 mục 6.1–6.6)."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Body, Cookie, Depends, Request, Response

from src.api.deps import AuthenticatedUser, current_user, get_account_store, get_user_store
from src.api.errors import ApiError
from src.api.schemas.auth import (
    AuthCredentialsIn,
    AuthSessionOut,
    ChangePasswordIn,
    DeleteAccountIn,
    EmptyBodyIn,
    MeOut,
    MeProfileOut,
    UserOut,
)
from src.api.schemas.common import V2_ERROR_RESPONSES
from src.api.services.auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL,
    clear_session_cookie,
    client_ip,
    generate_session_token,
    hash_ip,
    hash_password,
    hash_token,
    mask_email,
    set_session_cookie,
    verify_dummy_password,
    verify_password,
)
from src.data.accounts import AccountStore, EmailTakenError, LastAdminError
from src.data.user_data import UserDataStore

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Xác thực & Tài khoản v2"])

_INVALID_CREDENTIALS_MESSAGE = "Email hoặc mật khẩu không đúng."


def user_out(user: Mapping[str, Any]) -> UserOut:
    """Chuyển bản ghi tài khoản từ `AccountStore` sang schema `UserOut`."""
    return UserOut(
        user_id=str(user["user_id"]),
        email=str(user["email"]),
        role=user["role"],
        created_at=user["created_at"],
    )


def me_profile_out(profile: Mapping[str, Any]) -> MeProfileOut:
    """Chuyển bản ghi hồ sơ từ `UserDataStore` sang schema `MeProfileOut` (§6.4 và §6.7)."""
    return MeProfileOut(**profile)


def _enforce_rate_limit(accounts: AccountStore, email: str, ip_hashed: str | None) -> None:
    """Chặn bằng `429 too_many_attempts` nếu quá 5 lần nhập sai mật khẩu trong 15 phút."""
    retry_after = accounts.rate_limit_status(email, ip_hashed)
    if retry_after is not None:
        logger.warning("Vượt quá giới hạn nhập sai mật khẩu cho %s (đợi %ss)", mask_email(email), retry_after)
        raise ApiError(
            code="too_many_attempts",
            message="Thử sai quá nhiều lần. Vui lòng thử lại sau.",
            status=429,
            details={"retry_after_seconds": retry_after},
        )


@router.post(
    "/auth/register",
    status_code=201,
    response_model=AuthSessionOut,
    summary="Đăng ký tài khoản mới",
    description="Tạo tài khoản sinh viên mới và mở ngay phiên đăng nhập qua cookie HttpOnly (mục 6.1).",
    responses={**V2_ERROR_RESPONSES},
)
def post_register(
    body: AuthCredentialsIn,
    response: Response,
    accounts: AccountStore = Depends(get_account_store),  # noqa: B008
) -> AuthSessionOut:
    """POST /v2/auth/register (mục 6.1)."""
    pwd_hash = hash_password(body.password)
    raw_token = generate_session_token()
    expires_at = datetime.now(UTC) + SESSION_TTL

    try:
        with accounts.transaction() as conn:
            user = accounts.create_user(body.email, pwd_hash, role="student", conn=conn)
            accounts.create_session(user["id"], hash_token(raw_token), expires_at, conn=conn)
    except EmailTakenError as exc:
        raise ApiError(
            code="email_taken",
            message="Email này đã được đăng ký.",
            status=409,
            details={},
        ) from exc

    set_session_cookie(response, raw_token)
    logger.info("Đăng ký tài khoản mới thành công: %s", mask_email(user["email"]))
    return AuthSessionOut(user=user_out(user))


@router.post(
    "/auth/login",
    response_model=AuthSessionOut,
    summary="Đăng nhập",
    description="Xác thực bằng email và mật khẩu, đặt cookie phiên `ai07_session` sống 7 ngày (mục 6.2).",
    responses={**V2_ERROR_RESPONSES},
)
def post_login(
    body: AuthCredentialsIn,
    request: Request,
    response: Response,
    accounts: AccountStore = Depends(get_account_store),  # noqa: B008
) -> AuthSessionOut:
    """POST /v2/auth/login (mục 2.3 và 6.2)."""
    ip_hashed = hash_ip(client_ip(request))
    _enforce_rate_limit(accounts, body.email, ip_hashed)

    creds = accounts.credentials_by_email(body.email)
    if creds is None:
        verify_dummy_password(body.password)
        accounts.record_login_attempt(body.email, ip_hashed, succeeded=False)
        logger.info("Đăng nhập thất bại cho %s", mask_email(body.email))
        raise ApiError(
            code="invalid_credentials",
            message=_INVALID_CREDENTIALS_MESSAGE,
            status=401,
            details={},
        )

    if not verify_password(body.password, creds["password_hash"]):
        accounts.record_login_attempt(body.email, ip_hashed, succeeded=False)
        logger.info("Đăng nhập thất bại cho %s", mask_email(creds["email"]))
        raise ApiError(
            code="invalid_credentials",
            message=_INVALID_CREDENTIALS_MESSAGE,
            status=401,
            details={},
        )

    raw_token = generate_session_token()
    expires_at = datetime.now(UTC) + SESSION_TTL
    with accounts.transaction() as conn:
        accounts.record_login_attempt(creds["email"], ip_hashed, succeeded=True, conn=conn)
        accounts.create_session(creds["id"], hash_token(raw_token), expires_at, conn=conn)

    set_session_cookie(response, raw_token)
    logger.info("Đăng nhập thành công: %s", mask_email(creds["email"]))
    return AuthSessionOut(user=user_out(creds))


@router.post(
    "/auth/logout",
    status_code=204,
    summary="Đăng xuất",
    description="Xóa phiên hiện tại trong database và xóa cookie phiên; gọi khi chưa đăng nhập vẫn trả 204 (mục 6.3).",
    responses={**V2_ERROR_RESPONSES},
)
def post_logout(
    body: EmptyBodyIn | None = Body(default=None),  # noqa: B008
    ai07_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    accounts: AccountStore = Depends(get_account_store),  # noqa: B008
) -> Response:
    """POST /v2/auth/logout (mục 6.3)."""
    if ai07_session:
        accounts.delete_session(hash_token(ai07_session))
    resp = Response(status_code=204)
    clear_session_cookie(resp)
    return resp


@router.get(
    "/me",
    response_model=MeOut,
    summary="Thông tin tài khoản và hồ sơ hiện tại",
    description="Trả về thông tin tài khoản và hồ sơ CTĐT của người đang đăng nhập (mục 6.4).",
    responses={**V2_ERROR_RESPONSES},
)
def get_me(
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    user_store: UserDataStore = Depends(get_user_store),  # noqa: B008
) -> MeOut:
    """GET /v2/me (mục 6.4)."""
    profile = user_store.profile(user.id)
    profile_out = me_profile_out(profile) if profile is not None else None
    return MeOut(
        user=UserOut(
            user_id=user.user_id,
            email=user.email,
            role=user.role,  # type: ignore[arg-type]
            created_at=user.created_at,
        ),
        profile=profile_out,
    )


@router.delete(
    "/me",
    status_code=204,
    summary="Xóa tài khoản cùng toàn bộ dữ liệu",
    description="Xác thực mật khẩu rồi xóa vĩnh viễn tài khoản, phiên, bảng điểm và kế hoạch trong một transaction (mục 6.5).",
    responses={**V2_ERROR_RESPONSES},
)
def delete_me(
    body: DeleteAccountIn,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    accounts: AccountStore = Depends(get_account_store),  # noqa: B008
) -> Response:
    """DELETE /v2/me (mục 6.5)."""
    # Khóa theo email tài khoản đang đăng nhập để không khóa nhầm người dùng khác dùng chung IP NAT.
    _enforce_rate_limit(accounts, user.email, None)
    creds = accounts.credentials_by_id(user.id)
    if creds is None or not verify_password(body.password, creds["password_hash"]):
        accounts.record_login_attempt(user.email, None, succeeded=False)
        logger.info("Xác thực mật khẩu xóa tài khoản thất bại cho %s", mask_email(user.email))
        raise ApiError(
            code="invalid_credentials",
            message=_INVALID_CREDENTIALS_MESSAGE,
            status=401,
            details={},
        )

    try:
        accounts.delete_user(user.id)
    except LastAdminError as exc:
        raise ApiError(
            code="last_admin",
            message="Admin cuối cùng không thể tự xóa tài khoản của mình.",
            status=409,
            details={},
        ) from exc

    logger.info("Đã xóa tài khoản: %s", mask_email(user.email))
    resp = Response(status_code=204)
    clear_session_cookie(resp)
    return resp


@router.post(
    "/me/password",
    status_code=204,
    summary="Đổi mật khẩu",
    description="Kiểm tra mật khẩu hiện tại, cập nhật mật khẩu mới và xóa mọi phiên đăng nhập khác (mục 6.6).",
    responses={**V2_ERROR_RESPONSES},
)
def post_change_password(
    body: ChangePasswordIn,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    accounts: AccountStore = Depends(get_account_store),  # noqa: B008
) -> Response:
    """POST /v2/me/password (mục 6.6)."""
    # Khóa theo email tài khoản đang đăng nhập để không khóa nhầm người dùng khác dùng chung IP NAT.
    _enforce_rate_limit(accounts, user.email, None)
    creds = accounts.credentials_by_id(user.id)
    if creds is None or not verify_password(body.current_password, creds["password_hash"]):
        accounts.record_login_attempt(user.email, None, succeeded=False)
        logger.info("Đổi mật khẩu thất bại (sai mật khẩu hiện tại) cho %s", mask_email(user.email))
        raise ApiError(
            code="invalid_credentials",
            message=_INVALID_CREDENTIALS_MESSAGE,
            status=401,
            details={},
        )

    new_hash = hash_password(body.new_password)
    with accounts.transaction() as conn:
        accounts.record_login_attempt(user.email, None, succeeded=True, conn=conn)
        accounts.update_password(user.id, new_hash, keep_token_hash=user.session_token_hash, conn=conn)
    logger.info("Đổi mật khẩu thành công cho %s", mask_email(user.email))
    return Response(status_code=204)

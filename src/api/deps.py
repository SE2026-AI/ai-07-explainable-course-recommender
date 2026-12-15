"""Dependency injection cho FastAPI.

get_repo() trả về một instance Repository dùng chung trong suốt vòng đời ứng dụng.
Trong test, ghi đè bằng app.dependency_overrides[get_repo] = lambda: repo_fixture.
Các kho v2 (`AccountStore`, `UserDataStore`) dùng chung `repo.engine`, nên ghi đè `get_repo` trong
test cũng chuyển tự động toàn bộ tầng xác thực và dữ liệu người dùng sang database kiểm thử.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

from fastapi import Cookie, Depends

from src.api.errors import ApiError
from src.api.services.auth import SESSION_COOKIE_NAME, hash_token
from src.api.services.plan_undo import PlanUndoV2Service
from src.data.accounts import AccountStore
from src.data.curriculum_store import CurriculumStore
from src.data.repository import Repository
from src.data.user_data import UserDataStore


@dataclass(frozen=True)
class AuthenticatedUser:
    """Người dùng đã xác thực qua cookie phiên `ai07_session` (AUTH-1, #62)."""

    id: int
    user_id: str
    email: str
    role: str
    created_at: datetime
    session_token_hash: str


@lru_cache(maxsize=1)
def _create_repo() -> Repository:
    """Tạo Repository một lần duy nhất (kết nối DB lấy từ DATABASE_URL)."""
    return Repository()


def get_repo() -> Repository:
    """FastAPI dependency – trả Repository. Test ghi đè bằng dependency_overrides."""
    return _create_repo()


def get_account_store(repo: Repository = Depends(get_repo)) -> AccountStore:  # noqa: B008
    """Trả `AccountStore` dùng chung engine của `Repository`."""
    return AccountStore(repo.engine)


def get_user_store(repo: Repository = Depends(get_repo)) -> UserDataStore:  # noqa: B008
    """Trả `UserDataStore` dùng chung engine của `Repository`."""
    return UserDataStore(repo.engine)


def get_curriculum_store(repo: Repository = Depends(get_repo)) -> CurriculumStore:  # noqa: B008
    """Trả `CurriculumStore` dùng chung engine và tự xóa cache của `Repository` sau khi ghi."""
    return CurriculumStore(repo.engine, after_write=repo.clear_cache)


def get_plan_undo_service(
    repo: Repository = Depends(get_repo),  # noqa: B008
    user_store: UserDataStore = Depends(get_user_store),  # noqa: B008
) -> PlanUndoV2Service:
    """Trả `PlanUndoV2Service` dùng chung `Repository` và `UserDataStore`."""
    return PlanUndoV2Service(repo=repo, user_store=user_store)


def current_user(
    ai07_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    accounts: AccountStore = Depends(get_account_store),  # noqa: B008
) -> AuthenticatedUser:
    """Xác thực phiên từ cookie `ai07_session`. Thiếu hoặc hết hạn -> `401 unauthenticated`."""
    if not ai07_session:
        raise ApiError(
            code="unauthenticated",
            message="Bạn cần đăng nhập để tiếp tục.",
            status=401,
            details={},
        )
    token_hash = hash_token(ai07_session)
    user = accounts.user_by_session_token(token_hash)
    if user is None:
        raise ApiError(
            code="unauthenticated",
            message="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
            status=401,
            details={},
        )
    return AuthenticatedUser(
        id=int(user["id"]),
        user_id=str(user["user_id"]),
        email=str(user["email"]),
        role=str(user["role"]),
        created_at=user["created_at"],
        session_token_hash=token_hash,
    )


def require_admin(user: AuthenticatedUser = Depends(current_user)) -> AuthenticatedUser:  # noqa: B008
    """Chỉ cho phép vai trò `admin`; sinh viên gọi -> `403 forbidden`."""
    if user.role != "admin":
        raise ApiError(
            code="forbidden",
            message="Chỉ quản trị viên mới có quyền thực hiện thao tác này.",
            status=403,
            details={},
        )
    return user


def dispose_repo() -> None:
    """Giải phóng connection pool của engine khi ứng dụng tắt."""
    if _create_repo.cache_info().currsize > 0:
        repo = _create_repo()
        if hasattr(repo, "engine") and repo.engine is not None:
            repo.engine.dispose()
        _create_repo.cache_clear()

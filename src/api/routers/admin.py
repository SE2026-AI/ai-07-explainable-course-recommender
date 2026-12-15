"""Router các endpoint quản trị tài khoản và khung CTĐT `/v2/admin/*` (hợp đồng v2 mục 6.13–6.15)."""
from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Response

from src.api.deps import get_account_store, get_curriculum_store, require_admin
from src.api.errors import ApiError, validation_error
from src.api.routers.auth import user_out
from src.api.schemas.admin import (
    AdminCurriculumListOut,
    AdminCurriculumStatusOut,
    AdminCurriculumSummaryOut,
    AdminResetPasswordIn,
    AdminUserListOut,
)
from src.api.schemas.auth import EmptyBodyIn
from src.api.schemas.common import V2_ERROR_RESPONSES
from src.api.services.auth import hash_password
from src.data.accounts import AccountStore
from src.data.curriculum_store import (
    CurriculumError,
    CurriculumExists,
    CurriculumInvalid,
    CurriculumNotActive,
    CurriculumNotDraft,
    CurriculumNotFound,
    CurriculumStore,
)

router = APIRouter(
    prefix="/admin",
    tags=["Quản trị v2"],
    dependencies=[Depends(require_admin)],
)


def _translate_curriculum_error(exc: CurriculumError) -> ApiError | None:
    """Ánh xạ ngoại lệ nghiệp vụ từ `CurriculumStore` sang `ApiError` theo hợp đồng v2."""
    if isinstance(exc, CurriculumInvalid):
        return ApiError(
            code="curriculum_invalid",
            message="Gói khung chương trình không hợp lệ.",
            status=422,
            details={"errors": exc.errors},
        )
    if isinstance(exc, CurriculumNotFound):
        return ApiError(
            code="curriculum_not_found",
            message=f"Không tìm thấy khung chương trình '{exc.curriculum_code}'.",
            status=404,
            details={"curriculum_code": exc.curriculum_code},
        )
    if isinstance(exc, CurriculumExists):
        return ApiError(
            code="curriculum_exists",
            message=f"Khung chương trình '{exc.curriculum_code}' đã tồn tại.",
            status=409,
            details={"curriculum_code": exc.curriculum_code},
        )
    if isinstance(exc, CurriculumNotDraft):
        return ApiError(
            code="curriculum_not_draft",
            message=f"Khung chương trình '{exc.curriculum_code}' không ở trạng thái draft.",
            status=409,
            details={"curriculum_code": exc.curriculum_code, "status": exc.status},
        )
    if isinstance(exc, CurriculumNotActive):
        return ApiError(
            code="curriculum_not_active",
            message=f"Khung chương trình '{exc.curriculum_code}' không ở trạng thái active.",
            status=409,
            details={"curriculum_code": exc.curriculum_code, "status": exc.status},
        )
    return None


def _run_curriculum_mutation(action: Callable[[], dict[str, str]]) -> AdminCurriculumStatusOut:
    """Thực thi thao tác ghi trên `CurriculumStore` và đổi ngoại lệ nghiệp vụ sang `ApiError`."""
    try:
        result = action()
    except CurriculumError as exc:
        api_err = _translate_curriculum_error(exc)
        if api_err is not None:
            raise api_err from exc
        raise
    return AdminCurriculumStatusOut(**result)


@router.get(
    "/users",
    response_model=AdminUserListOut,
    summary="Tra cứu tài khoản theo email",
    description="Tìm một tài khoản khớp nguyên văn email sau khi chuẩn hóa (mục 6.13).",
    responses={**V2_ERROR_RESPONSES},
)
def get_admin_users(
    email: str = Query(..., min_length=1, description="Email tài khoản cần tìm."),
    accounts: AccountStore = Depends(get_account_store),  # noqa: B008
) -> AdminUserListOut:
    """GET /v2/admin/users (mục 6.13)."""
    if not email.strip():
        raise validation_error([{"loc": ("query", "email"), "msg": "Email tìm kiếm không được để trống."}])
    user = accounts.user_by_email(email)
    return AdminUserListOut(users=[user_out(user)] if user is not None else [])


@router.post(
    "/users/{user_id}/reset-password",
    status_code=204,
    summary="Đặt lại mật khẩu cho một tài khoản",
    description="Đặt mật khẩu tạm thời mới và xóa mọi phiên đăng nhập của tài khoản đó (mục 6.13).",
    responses={**V2_ERROR_RESPONSES},
)
def post_admin_reset_password(
    user_id: str,
    body: AdminResetPasswordIn,
    accounts: AccountStore = Depends(get_account_store),  # noqa: B008
) -> Response:
    """POST /v2/admin/users/{user_id}/reset-password (mục 6.13)."""
    try:
        parsed_id = uuid.UUID(user_id)
    except ValueError as exc:
        raise ApiError(
            code="user_not_found",
            message="Không tìm thấy tài khoản.",
            status=404,
            details={"user_id": user_id},
        ) from exc

    user = accounts.user_by_public_id(str(parsed_id))
    if user is None:
        raise ApiError(
            code="user_not_found",
            message="Không tìm thấy tài khoản.",
            status=404,
            details={"user_id": user_id},
        )

    pwd_hash = hash_password(body.new_password)
    accounts.update_password(user["id"], pwd_hash)
    return Response(status_code=204)


@router.get(
    "/curricula",
    response_model=AdminCurriculumListOut,
    summary="Danh sách khung chương trình quản trị",
    description="Trả về mọi khung CTĐT gồm draft, active, retired và số sinh viên đang chọn (mục 6.14).",
    responses={**V2_ERROR_RESPONSES},
)
def get_admin_curricula(
    store: CurriculumStore = Depends(get_curriculum_store),  # noqa: B008
) -> AdminCurriculumListOut:
    """GET /v2/admin/curricula (mục 6.14)."""
    rows = store.list_curricula()
    return AdminCurriculumListOut(curricula=[AdminCurriculumSummaryOut(**row) for row in rows])


@router.post(
    "/curricula",
    status_code=201,
    response_model=AdminCurriculumStatusOut,
    summary="Tạo khung chương trình mới ở trạng thái draft",
    description="Kiểm tra toàn bộ gói CTĐT theo luật dữ liệu chuẩn và lưu khung mới ở trạng thái draft (mục 6.14).",
    responses={**V2_ERROR_RESPONSES},
)
def post_admin_curriculum(
    package: dict[str, Any] = Body(...),  # noqa: B008
    store: CurriculumStore = Depends(get_curriculum_store),  # noqa: B008
) -> AdminCurriculumStatusOut:
    """POST /v2/admin/curricula (mục 6.14)."""
    return _run_curriculum_mutation(lambda: store.add(package))


@router.put(
    "/curricula/{curriculum_code}",
    response_model=AdminCurriculumStatusOut,
    summary="Cập nhật toàn bộ gói CTĐT đang ở trạng thái draft",
    description="Thay toàn bộ nội dung một khung CTĐT đang ở trạng thái draft bằng gói mới (mục 6.14).",
    responses={**V2_ERROR_RESPONSES},
)
def put_admin_curriculum(
    curriculum_code: str,
    package: dict[str, Any] = Body(...),  # noqa: B008
    store: CurriculumStore = Depends(get_curriculum_store),  # noqa: B008
) -> AdminCurriculumStatusOut:
    """PUT /v2/admin/curricula/{curriculum_code} (mục 6.14)."""
    return _run_curriculum_mutation(lambda: store.replace(curriculum_code, package))


@router.post(
    "/curricula/{curriculum_code}/activate",
    response_model=AdminCurriculumStatusOut,
    summary="Kích hoạt khung chương trình từ draft sang active",
    description="Kiểm tra lại toàn bộ gói CTĐT theo luật dữ liệu chuẩn trước khi chuyển sang active (mục 6.15).",
    responses={**V2_ERROR_RESPONSES},
)
def post_admin_activate_curriculum(
    curriculum_code: str,
    body: EmptyBodyIn,
    store: CurriculumStore = Depends(get_curriculum_store),  # noqa: B008
) -> AdminCurriculumStatusOut:
    """POST /v2/admin/curricula/{curriculum_code}/activate (mục 6.15)."""
    del body
    return _run_curriculum_mutation(lambda: store.activate(curriculum_code))


@router.post(
    "/curricula/{curriculum_code}/retire",
    response_model=AdminCurriculumStatusOut,
    summary="Ngừng áp dụng khung chương trình đang active",
    description="Chuyển khung từ active sang retired để sinh viên mới không chọn được nữa (mục 6.15).",
    responses={**V2_ERROR_RESPONSES},
)
def post_admin_retire_curriculum(
    curriculum_code: str,
    body: EmptyBodyIn,
    store: CurriculumStore = Depends(get_curriculum_store),  # noqa: B008
) -> AdminCurriculumStatusOut:
    """POST /v2/admin/curricula/{curriculum_code}/retire (mục 6.15)."""
    del body
    return _run_curriculum_mutation(lambda: store.retire(curriculum_code))

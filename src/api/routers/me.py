"""Router các endpoint dữ liệu học tập và kế hoạch `/v2/me/*` (hợp đồng v2 mục 6.7–6.12)."""
from __future__ import annotations

from typing import NoReturn

from fastapi import APIRouter, Depends

from src.api.deps import AuthenticatedUser, current_user, get_plan_undo_service
from src.api.errors import ApiError
from src.api.schemas.auth import MeProfileOut
from src.api.schemas.common import V2_ERROR_RESPONSES
from src.api.schemas.me import (
    MeProfileUpdateIn,
    MeProgressOut,
    MeRecommendationsIn,
    SavedTranscriptOut,
)
from src.api.schemas.plan_undo import (
    PlanDetailV2Out,
    PlanListV2Out,
    PlanRemoveV2In,
    PlanRemoveV2Out,
    PlanUndoV2In,
    PlanUndoV2Out,
    PlanUpsertV2In,
)
from src.api.schemas.transcript import TranscriptIn, TranscriptRecommendationsOut
from src.api.services.plan_undo import PlanUndoV2Service

router = APIRouter(prefix="/me", tags=["Hồ sơ & Kế hoạch v2"])


def _not_implemented(operation: str) -> NoReturn:
    """TODO(API-7b): Khai báo trước schema/route để sinh OpenAPI; logic nghiệp vụ sẽ nối ở API-7b."""
    raise ApiError(
        code="not_implemented",
        message=f"Chức năng {operation} chưa được triển khai (API-7b).",
        status=501,
        details={},
    )


@router.put(
    "/profile",
    response_model=MeProfileOut,
    summary="Chọn khung chương trình và khóa",
    description="Cập nhật khung chương trình đào tạo HUS và khóa tuyển sinh của tài khoản (mục 6.7).",
    responses={**V2_ERROR_RESPONSES},
)
def put_me_profile(
    body: MeProfileUpdateIn,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
) -> MeProfileOut:
    """PUT /v2/me/profile (mục 6.7)."""
    _ = (body, user)
    # TODO(API-7b): nối UserDataStore.save_profile và kiểm tra active/transcript_not_empty
    _not_implemented("cập nhật hồ sơ")


@router.get(
    "/transcript",
    response_model=SavedTranscriptOut,
    summary="Đọc bảng điểm đã lưu",
    description="Trả bảng điểm đã lưu của người đang đăng nhập theo thứ tự `course_code` (mục 6.8).",
    responses={**V2_ERROR_RESPONSES},
)
def get_me_transcript(
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
) -> SavedTranscriptOut:
    """GET /v2/me/transcript (mục 6.8)."""
    _ = user
    # TODO(API-7b): nối UserDataStore.transcript
    _not_implemented("đọc bảng điểm đã lưu")


@router.put(
    "/transcript",
    response_model=SavedTranscriptOut,
    summary="Lưu toàn bộ bảng điểm",
    description="Thay toàn bộ bảng điểm của người đang đăng nhập sau khi kiểm tra hợp lệ như §6.10 v1 (mục 6.8).",
    responses={**V2_ERROR_RESPONSES},
)
def put_me_transcript(
    body: TranscriptIn,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
) -> SavedTranscriptOut:
    """PUT /v2/me/transcript (mục 6.8)."""
    _ = (body, user)
    # TODO(API-7b): nối normalize_transcript + UserDataStore.save_transcript
    _not_implemented("lưu bảng điểm")


@router.get(
    "/progress",
    response_model=MeProgressOut,
    summary="Tiến trình học tập kèm điều kiện tốt nghiệp",
    description="Tính tiến độ, trạng thái học phần như §6.10 v1 từ bảng điểm đã lưu, cộng `graduation_conditions` (mục 6.9).",
    responses={**V2_ERROR_RESPONSES},
)
def get_me_progress(
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
) -> MeProgressOut:
    """GET /v2/me/progress (mục 6.9)."""
    _ = user
    # TODO(API-7b): nối pipeline tiến độ và điều kiện tốt nghiệp từ bảng điểm đã lưu
    _not_implemented("xem tiến trình học tập")


@router.post(
    "/recommendations",
    response_model=TranscriptRecommendationsOut,
    summary="Gợi ý học phần kỳ kế tiếp từ bảng điểm đã lưu",
    description="Chạy thuật toán gợi ý như §6.11 v1 từ bảng điểm đã lưu trên tài khoản (mục 6.10).",
    responses={**V2_ERROR_RESPONSES},
)
def post_me_recommendations(
    body: MeRecommendationsIn,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
) -> TranscriptRecommendationsOut:
    """POST /v2/me/recommendations (mục 6.10)."""
    _ = (body, user)
    # TODO(API-7b): nối pipeline gợi ý v2 từ bảng điểm đã lưu
    _not_implemented("gợi ý học phần /v2")


@router.get(
    "/plans",
    response_model=PlanListV2Out,
    summary="Danh sách kế hoạch học kỳ đã lưu",
    description="Trả mọi kế hoạch học kỳ đã lưu sắp theo `semester` tăng dần, không kèm `check` (mục 6.11).",
    responses={**V2_ERROR_RESPONSES},
)
def get_me_plans(
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
) -> PlanListV2Out:
    """GET /v2/me/plans (mục 6.11)."""
    _ = user
    # TODO(API-7b): nối UserDataStore.plans
    _not_implemented("đọc danh sách kế hoạch")


@router.get(
    "/plans/{semester}",
    response_model=PlanDetailV2Out,
    summary="Chi tiết một kế hoạch học kỳ kèm kết quả kiểm tra",
    description="Trả kế hoạch của học kỳ `semester` cùng phần `check` tính từ bảng điểm đã lưu (mục 6.11).",
    responses={**V2_ERROR_RESPONSES},
)
def get_me_plan(
    semester: int,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    plan_undo_svc: PlanUndoV2Service = Depends(get_plan_undo_service),  # noqa: B008
) -> PlanDetailV2Out:
    """GET /v2/me/plans/{semester} (mục 6.11)."""
    return plan_undo_svc.get_plan_detail(user.id, semester)


@router.put(
    "/plans/{semester}",
    response_model=PlanDetailV2Out,
    summary="Tạo hoặc cập nhật kế hoạch học kỳ",
    description="Lưu phiên bản mới của kế hoạch kỳ kế tiếp kèm `expected_version` chống ghi đè đồng thời (mục 6.11).",
    responses={**V2_ERROR_RESPONSES},
)
def put_me_plan(
    semester: int,
    body: PlanUpsertV2In,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
) -> PlanDetailV2Out:
    """PUT /v2/me/plans/{semester} (mục 6.11)."""
    _ = (semester, body, user)
    # TODO(API-7b): nối validate_saved_course_codes + UserDataStore.save_plan + evaluate_plan_check
    _not_implemented("lưu kế hoạch học kỳ")


@router.post(
    "/plans/{semester}/remove",
    response_model=PlanRemoveV2Out,
    summary="Bỏ học phần khỏi kế hoạch và nhận mã hoàn tác",
    description="Bỏ 1–10 học phần khỏi kế hoạch kỳ kế tiếp và lưu ảnh chụp hoàn tác TTL 300 giây (mục 6.12).",
    responses={**V2_ERROR_RESPONSES},
)
def post_me_plan_remove(
    semester: int,
    body: PlanRemoveV2In,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    plan_undo_svc: PlanUndoV2Service = Depends(get_plan_undo_service),  # noqa: B008
) -> PlanRemoveV2Out:
    """POST /v2/me/plans/{semester}/remove (mục 6.12)."""
    return plan_undo_svc.remove_planned_courses(user.id, semester, body.course_codes)


@router.post(
    "/plans/{semester}/undo",
    response_model=PlanUndoV2Out,
    summary="Hoàn tác một lần bỏ học phần",
    description="Khôi phục kế hoạch trước lần bỏ môn theo `undo_token` hoặc lần bỏ gần nhất của kế hoạch (mục 6.12).",
    responses={**V2_ERROR_RESPONSES},
)
def post_me_plan_undo(
    semester: int,
    body: PlanUndoV2In,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    plan_undo_svc: PlanUndoV2Service = Depends(get_plan_undo_service),  # noqa: B008
) -> PlanUndoV2Out:
    """POST /v2/me/plans/{semester}/undo (mục 6.12)."""
    return plan_undo_svc.undo_removal(user.id, semester, undo_token=body.undo_token)

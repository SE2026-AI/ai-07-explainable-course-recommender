"""Router các endpoint dữ liệu học tập và kế hoạch `/v2/me/*` (hợp đồng v2 mục 6.7–6.12)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from src.api.deps import AuthenticatedUser, current_user, get_plan_undo_service, get_repo, get_user_store
from src.api.errors import ApiError
from src.api.routers.auth import me_profile_out
from src.api.schemas.auth import MeProfileOut
from src.api.schemas.common import V2_ERROR_RESPONSES
from src.api.schemas.me import (
    GraduationConditionOut,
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
from src.api.schemas.transcript import (
    TranscriptIn,
    TranscriptOut,
    TranscriptRecommendationIn,
    TranscriptRecommendationsOut,
)
from src.api.services.plan_undo import PlanUndoV2Service, profile_required
from src.api.services.transcript_pipeline import (
    run_recommendation_pipeline,
    run_transcript_pipeline,
    transcript_value_error,
)
from src.data.repository import Repository
from src.data.user_data import UNIVERSITY_CODE, UserDataStore
from src.explain import graduation_condition_text
from src.rules.status import graduation_conditions
from src.rules.transcript import normalize_transcript

router = APIRouter(prefix="/me", tags=["Hồ sơ & Kế hoạch v2"])


def _require_profile_and_transcript(
    user_store: UserDataStore,
    user_id: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Đọc hồ sơ và bảng điểm đã lưu; chưa chọn khung -> `409 profile_required`."""
    profile = user_store.profile(user_id)
    transcript = user_store.transcript(user_id) if profile is not None else None
    if profile is None or transcript is None:
        raise profile_required()
    return profile, transcript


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
    repo: Repository = Depends(get_repo),  # noqa: B008
    user_store: UserDataStore = Depends(get_user_store),  # noqa: B008
) -> MeProfileOut:
    """PUT /v2/me/profile (mục 6.7)."""
    curricula = repo.curricula()
    matched = curricula[
        (curricula["university_code"] == UNIVERSITY_CODE)
        & (curricula["curriculum_code"] == body.curriculum_code)
    ]
    if matched.empty:
        raise ApiError(
            code="curriculum_not_found",
            message=f"Không tìm thấy chương trình đào tạo '{body.curriculum_code}' của trường {UNIVERSITY_CODE}.",
            status=404,
            details={"curriculum_code": body.curriculum_code},
        )

    status = str(matched.iloc[0]["status"])
    if status != "active":
        raise ApiError(
            code="curriculum_not_active",
            message=f"Khung chương trình '{body.curriculum_code}' đang ở trạng thái '{status}', không thể chọn.",
            status=409,
            details={"curriculum_code": body.curriculum_code, "status": status},
        )

    with user_store.transaction() as conn:
        # Khóa dòng hồ sơ trước khi kiểm bảng điểm: `PUT /v2/me/transcript` cùng lúc phải chờ tới khi đổi khung xong.
        current = user_store.profile(user.id, conn=conn, for_update=True)
        if current is not None and str(current["curriculum_code"]) != body.curriculum_code:
            saved_transcript = user_store.transcript(user.id, conn=conn)
            result_count = len(saved_transcript["results"]) if saved_transcript is not None else 0
            if result_count > 0:
                raise ApiError(
                    code="transcript_not_empty",
                    message="Bạn cần xóa bảng điểm hiện tại trước khi đổi sang khung chương trình khác.",
                    status=409,
                    details={"results": result_count},
                )
        updated = user_store.save_profile(
            user.id,
            body.curriculum_code,
            cohort_year=body.cohort_year,
            conn=conn,
        )

    return me_profile_out(updated)


@router.get(
    "/transcript",
    response_model=SavedTranscriptOut,
    summary="Đọc bảng điểm đã lưu",
    description="Trả bảng điểm đã lưu của người đang đăng nhập theo thứ tự `course_code` (mục 6.8).",
    responses={**V2_ERROR_RESPONSES},
)
def get_me_transcript(
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    user_store: UserDataStore = Depends(get_user_store),  # noqa: B008
) -> SavedTranscriptOut:
    """GET /v2/me/transcript (mục 6.8)."""
    saved = user_store.transcript(user.id)
    if saved is None:
        raise profile_required()
    return SavedTranscriptOut(**saved)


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
    repo: Repository = Depends(get_repo),  # noqa: B008
    user_store: UserDataStore = Depends(get_user_store),  # noqa: B008
) -> SavedTranscriptOut:
    """PUT /v2/me/transcript (mục 6.8)."""
    raw_transcript = {
        "semesters_completed": body.semesters_completed,
        "results": [item.to_rule_dict() for item in body.results],
    }
    with user_store.transaction() as conn:
        # Khóa dòng hồ sơ để khung dùng khi kiểm cũng là khung lúc ghi, dù tab khác đang đổi khung (mục 6.7).
        profile = user_store.profile(user.id, conn=conn, for_update=True)
        if profile is None:
            raise profile_required()

        curriculum_code = str(profile["curriculum_code"])
        curriculum = repo.curriculum(curriculum_code)
        courses_df = repo.curriculum_courses(curriculum_code)
        conversions = repo.grade_conversions(curriculum_code)
        try:
            normalized = normalize_transcript(curriculum, courses_df, conversions, raw_transcript)
        except ValueError as exc:
            api_err = transcript_value_error(exc)
            if api_err is None:
                raise
            raise api_err from exc

        saved = user_store.save_transcript(
            user.id,
            normalized["semesters_completed"],
            normalized["results"],
            conn=conn,
        )
    return SavedTranscriptOut(**saved)


@router.get(
    "/progress",
    response_model=MeProgressOut,
    summary="Tiến trình học tập kèm điều kiện tốt nghiệp",
    description="Tính tiến độ, trạng thái học phần như §6.10 v1 từ bảng điểm đã lưu, cộng `graduation_conditions` (mục 6.9).",
    responses={**V2_ERROR_RESPONSES},
)
def get_me_progress(
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    repo: Repository = Depends(get_repo),  # noqa: B008
    user_store: UserDataStore = Depends(get_user_store),  # noqa: B008
) -> MeProgressOut:
    """GET /v2/me/progress (mục 6.9)."""
    profile, saved_transcript = _require_profile_and_transcript(user_store, user.id)
    curriculum_code = str(profile["curriculum_code"])
    uni = str(profile["university_code"])
    curriculum = repo.curriculum(curriculum_code)
    courses_df = repo.curriculum_courses(curriculum_code)

    transcript_in = TranscriptIn(
        semesters_completed=int(saved_transcript["semesters_completed"]),
        results=list(saved_transcript["results"]),
    )
    progress = run_transcript_pipeline(repo, uni, curriculum_code, curriculum, courses_df, transcript_in)

    blocks_df = repo.blocks(curriculum_code)
    passed_codes = [item.course_code for item in progress.courses if item.status == "passed"]
    names = dict(zip(courses_df["course_code"].astype(str), courses_df["course_name"].astype(str), strict=True))
    raw_conditions = sorted(
        graduation_conditions(blocks_df, courses_df, passed_codes),
        key=lambda cond: str(cond["block_code"]),
    )
    grad_conditions = [
        GraduationConditionOut(
            block_code=str(cond["block_code"]),
            block_name=str(cond["block_name"]),
            met=bool(cond["met"]),
            missing_courses=[str(c) for c in cond["missing_courses"]],
            text=graduation_condition_text(cond, names, progress.total_credits),
        )
        for cond in raw_conditions
    ]

    return MeProgressOut(
        **{field: getattr(progress, field) for field in TranscriptOut.model_fields},
        graduation_conditions=grad_conditions,
    )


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
    repo: Repository = Depends(get_repo),  # noqa: B008
    user_store: UserDataStore = Depends(get_user_store),  # noqa: B008
) -> TranscriptRecommendationsOut:
    """POST /v2/me/recommendations (mục 6.10)."""
    profile, saved_transcript = _require_profile_and_transcript(user_store, user.id)
    curriculum_code = str(profile["curriculum_code"])
    uni = str(profile["university_code"])
    curriculum = repo.curriculum(curriculum_code)
    courses_df = repo.curriculum_courses(curriculum_code)

    rec_in = TranscriptRecommendationIn(
        semesters_completed=int(saved_transcript["semesters_completed"]),
        results=list(saved_transcript["results"]),
        min_credits=body.min_credits,
        max_credits=body.max_credits,
        skip=list(body.skip),
        include=list(body.include),
        weights=body.weights,
    )
    return run_recommendation_pipeline(repo, uni, curriculum_code, curriculum, courses_df, rec_in)


@router.get(
    "/plans",
    response_model=PlanListV2Out,
    summary="Danh sách kế hoạch học kỳ đã lưu",
    description="Trả mọi kế hoạch học kỳ đã lưu sắp theo `semester` tăng dần, không kèm `check` (mục 6.11).",
    responses={**V2_ERROR_RESPONSES},
)
def get_me_plans(
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    plan_undo_svc: PlanUndoV2Service = Depends(get_plan_undo_service),  # noqa: B008
) -> PlanListV2Out:
    """GET /v2/me/plans (mục 6.11)."""
    return plan_undo_svc.list_plans(user.id)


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
    description="Lưu phiên bản mới của kế hoạch kỳ kế tiếp kèm `version` chống ghi đè đồng thời (mục 6.11).",
    responses={**V2_ERROR_RESPONSES},
)
def put_me_plan(
    semester: int,
    body: PlanUpsertV2In,
    user: AuthenticatedUser = Depends(current_user),  # noqa: B008
    plan_undo_svc: PlanUndoV2Service = Depends(get_plan_undo_service),  # noqa: B008
) -> PlanDetailV2Out:
    """PUT /v2/me/plans/{semester} (mục 6.11)."""
    return plan_undo_svc.upsert_plan(user.id, semester, body)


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

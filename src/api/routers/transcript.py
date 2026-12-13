"""Router cho luồng bảng điểm sinh viên tự nhập (stateless) theo hợp đồng mục 6.10, 6.11 và 6.12."""
from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends

from src.api.deps import get_repo
from src.api.schemas.common import ERROR_RESPONSES
from src.api.schemas.transcript import (
    TranscriptIn,
    TranscriptOut,
    TranscriptPlanCheckIn,
    TranscriptPlanCheckOut,
    TranscriptRecommendationIn,
    TranscriptRecommendationsOut,
)
from src.api.services.plan_check import check_credit_window, evaluate_plan_check
from src.api.services.students import (
    validate_curriculum,
    validate_university,
)
from src.api.services.transcript_pipeline import (
    build_transcript_student,
    run_recommendation_pipeline,
    run_transcript_pipeline,
    transcript_value_error,
)
from src.data.repository import Repository
from src.rules.transcript import build_student

router = APIRouter(tags=["Bảng điểm tự nhập"])


@router.post(
    "/universities/{uni}/curricula/{curriculum_code}/transcript",
    response_model=TranscriptOut,
    summary="Tiến độ và trạng thái học phần từ bảng điểm tự nhập",
    description=(
        "Tính tiến độ tích lũy và trạng thái từng học phần của khung CTĐT trực tiếp từ bảng điểm trong body, "
        "không cần mã sinh viên và không lưu vào cơ sở dữ liệu (mục 6.10)."
    ),
    responses={**ERROR_RESPONSES},
)
def post_curriculum_transcript(
    uni: str,
    curriculum_code: str,
    body: TranscriptIn,
    repo: Repository = Depends(get_repo),  # noqa: B008
) -> TranscriptOut:
    """POST /v1/universities/{uni}/curricula/{curriculum_code}/transcript (mục 6.10)."""
    validate_university(repo, uni)
    validate_curriculum(repo, uni, curriculum_code)

    curriculum = repo.curriculum(curriculum_code)
    courses_df = repo.curriculum_courses(curriculum_code)
    return run_transcript_pipeline(
        repo,
        uni,
        curriculum_code,
        curriculum,
        courses_df,
        body,
        build_student_fn=build_student,
    )


@router.post(
    "/universities/{uni}/curricula/{curriculum_code}/recommendations",
    response_model=TranscriptRecommendationsOut,
    summary="Gợi ý học phần theo khoảng tín chỉ từ bảng điểm tự nhập",
    description=(
        "Gợi ý danh sách học phần cho kỳ kế tiếp trong khoảng tín chỉ [min_credits, max_credits] trực tiếp từ "
        "bảng điểm trong body, kèm not_selected, not_eligible và warnings (mục 6.11)."
    ),
    responses={**ERROR_RESPONSES},
)
def post_curriculum_recommendations(
    uni: str,
    curriculum_code: str,
    body: TranscriptRecommendationIn,
    repo: Repository = Depends(get_repo),  # noqa: B008
) -> TranscriptRecommendationsOut:
    """POST /v1/universities/{uni}/curricula/{curriculum_code}/recommendations (mục 6.11)."""
    validate_university(repo, uni)
    validate_curriculum(repo, uni, curriculum_code)

    curriculum = repo.curriculum(curriculum_code)
    courses_df = repo.curriculum_courses(curriculum_code)
    return run_recommendation_pipeline(
        repo,
        uni,
        curriculum_code,
        curriculum,
        courses_df,
        body,
        build_student_fn=build_student,
    )


def _run_plan_check_pipeline(
    repo: Repository,
    uni: str,
    curriculum_code: str,
    curriculum: pd.Series,
    courses_df: pd.DataFrame,
    body: TranscriptPlanCheckIn,
) -> TranscriptPlanCheckOut:
    """Chạy luồng kiểm tra kế hoạch từ bảng điểm tự nhập (`RULES-4`/`DATA-4`/`RULES-6`, §6.12)."""
    check_credit_window(curriculum, body.min_credits, body.max_credits)
    student = build_transcript_student(
        repo,
        uni,
        curriculum_code,
        curriculum,
        courses_df,
        body,
        build_student_fn=build_student,
    )

    try:
        evaluated = evaluate_plan_check(
            repo,
            curriculum,
            courses_df,
            student,
            body.course_codes,
            min_credits=body.min_credits,
            max_credits=body.max_credits,
        )
    except ValueError as exc:
        api_err = transcript_value_error(exc)
        if api_err is None:
            raise
        raise api_err from exc

    return TranscriptPlanCheckOut(
        university_code=uni,
        curriculum_code=curriculum_code,
        target_semester=int(student.get("target_semester", body.semesters_completed + 1)),
        min_credits=evaluated.min_credits,
        max_credits=evaluated.max_credits,
        total_credits=evaluated.total_credits,
        max_credits_per_term=evaluated.max_credits_per_term,
        valid=evaluated.valid,
        violations=evaluated.violations,
        warnings=evaluated.warnings,
    )


@router.post(
    "/universities/{uni}/curricula/{curriculum_code}/plan-check",
    response_model=TranscriptPlanCheckOut,
    summary="Kiểm tra kế hoạch đăng ký học kỳ từ bảng điểm tự nhập",
    description=(
        "Kiểm tra danh sách học phần sinh viên dự định đăng ký dựa trên bảng điểm tự nhập và khoảng tín chỉ "
        "[min_credits, max_credits], không cần mã sinh viên và không lưu vào cơ sở dữ liệu (mục 6.12)."
    ),
    responses={**ERROR_RESPONSES},
)
def post_curriculum_plan_check(
    uni: str,
    curriculum_code: str,
    body: TranscriptPlanCheckIn,
    repo: Repository = Depends(get_repo),  # noqa: B008
) -> TranscriptPlanCheckOut:
    """POST /v1/universities/{uni}/curricula/{curriculum_code}/plan-check (mục 6.12, mở rộng mục 6.7).

    Lưu ý: Bỏ trùng (dedupe) chỉ áp dụng cho `total_credits`; danh sách `body.course_codes` truyền xuống
    `check_plan()` giữ nguyên để tầng luật phát hiện `duplicate_course`.
    """
    validate_university(repo, uni)
    validate_curriculum(repo, uni, curriculum_code)

    curriculum = repo.curriculum(curriculum_code)
    courses_df = repo.curriculum_courses(curriculum_code)
    return _run_plan_check_pipeline(repo, uni, curriculum_code, curriculum, courses_df, body)

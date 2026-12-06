"""Kiểm thử đơn vị thuần (không cần PostgreSQL) cho `src/rules/saved_plan.py` (RULES-9, #63)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from src.rules.saved_plan import (
    MAX_PLAN_COURSES,
    MAX_REMOVE_COURSES,
    MAX_SEMESTER,
    MIN_REMOVE_COURSES,
    MIN_SEMESTER,
    SEMESTER_EDITABLE,
    SEMESTER_FUTURE,
    SEMESTER_OUT_OF_RANGE,
    SEMESTER_READ_ONLY,
    UNDO_REASON_CONSUMED,
    UNDO_REASON_EXPIRED,
    UNDO_REASON_NONE,
    UNDO_REASON_PLAN_CHANGED,
    UNDO_TTL_SECONDS,
    classify_plan_semester,
    next_semester,
    undo_unavailable_reason,
    validate_remove_codes,
    validate_saved_course_codes,
)


def test_constants_match_v2_contract():
    assert MAX_PLAN_COURSES == 30
    assert MIN_REMOVE_COURSES == 1
    assert MAX_REMOVE_COURSES == 10
    assert UNDO_TTL_SECONDS == 300
    assert MIN_SEMESTER == 1
    assert MAX_SEMESTER == 12


@pytest.mark.parametrize(("semesters_completed", "expected"), [(0, 1), (1, 2), (11, 12)])
def test_next_semester(semesters_completed: int, expected: int):
    assert next_semester(semesters_completed) == expected


@pytest.mark.parametrize(
    ("bad_semester",),
    [(0,), (13,), (-1,), (True,), (False,), ("2",), (None,), (2.0,)],
)
def test_classify_plan_semester_out_of_range(bad_semester):
    for completed in (0, 1, 11):
        assert classify_plan_semester(bad_semester, completed) == SEMESTER_OUT_OF_RANGE


def test_classify_plan_semester_across_completed_counts():
    # Đã học 0 kỳ -> chỉ kỳ 1 sửa được; kỳ 2..12 là future
    assert classify_plan_semester(1, 0) == SEMESTER_EDITABLE
    assert classify_plan_semester(2, 0) == SEMESTER_FUTURE
    assert classify_plan_semester(12, 0) == SEMESTER_FUTURE

    # Đã học 1 kỳ -> kỳ 1 read_only, kỳ 2 editable, kỳ 3..12 future
    assert classify_plan_semester(1, 1) == SEMESTER_READ_ONLY
    assert classify_plan_semester(2, 1) == SEMESTER_EDITABLE
    assert classify_plan_semester(3, 1) == SEMESTER_FUTURE
    assert classify_plan_semester(12, 1) == SEMESTER_FUTURE

    # Đã học 11 kỳ -> kỳ 1..11 read_only, kỳ 12 editable
    assert classify_plan_semester(1, 11) == SEMESTER_READ_ONLY
    assert classify_plan_semester(11, 11) == SEMESTER_READ_ONLY
    assert classify_plan_semester(12, 11) == SEMESTER_EDITABLE

    # Đã học 12 kỳ -> toàn bộ 1..12 đều read_only, 13 vẫn out_of_range
    assert classify_plan_semester(12, 12) == SEMESTER_READ_ONLY
    assert classify_plan_semester(13, 12) == SEMESTER_OUT_OF_RANGE


def test_validate_saved_course_codes_valid_lengths_and_immutability():
    curriculum_codes = [f"C{i:03d}" for i in range(40)]
    codes_1 = ["C000"]
    codes_30 = list(reversed(curriculum_codes[:30]))

    assert validate_saved_course_codes([], curriculum_codes) == {}
    assert validate_saved_course_codes(codes_1, curriculum_codes) == {}
    assert validate_saved_course_codes(codes_30, curriculum_codes) == {}
    # Không làm thay đổi thứ tự hay nội dung tham số đầu vào
    assert codes_30 == list(reversed(curriculum_codes[:30]))
    assert curriculum_codes == [f"C{i:03d}" for i in range(40)]


def test_validate_saved_course_codes_collects_all_errors_in_one_pass():
    curriculum_codes = [f"C{i:03d}" for i in range(35)]

    # 31 mã hợp lệ -> chỉ lỗi số lượng ở khóa `course_codes`
    codes_31 = curriculum_codes[:31]
    err_31 = validate_saved_course_codes(codes_31, curriculum_codes)
    assert set(err_31) == {"course_codes"}

    # Lặp ở vị trí 1 và 3 (lần đầu ở vị trí 0), mã ngoài khung ở vị trí 2, đồng thời > 30 mã
    mixed = ["C000", "C000", "NGOAI_KHUNG", "C000", *curriculum_codes[1:28]]  # tổng 31 phần tử
    original_snapshot = list(mixed)
    err_mixed = validate_saved_course_codes(mixed, curriculum_codes)
    assert set(err_mixed) == {
        "course_codes",
        "course_codes[1]",
        "course_codes[2]",
        "course_codes[3]",
    }
    assert mixed == original_snapshot

    # Kiểm tra trùng chỉ báo từ lần xuất hiện thứ 2 trở đi và bắt mã ngoài khung riêng
    err_dup_idx = validate_saved_course_codes(["C001", "C001", "C002", "C001"], curriculum_codes)
    assert set(err_dup_idx) == {"course_codes[1]", "course_codes[3]"}

    err_empty = validate_saved_course_codes(["", "C001", "OUTSIDE"], curriculum_codes)
    assert set(err_empty) == {"course_codes[0]", "course_codes[2]"}


def test_validate_remove_codes_boundaries_and_tc03_tc04_tc05_contracts():
    plan_codes = [f"M{i:02d}" for i in range(11)] + ["PHI1006", "MAT2400"]

    # Biên dưới 1 và biên trên 10 hợp lệ
    assert validate_remove_codes(["PHI1006"], plan_codes) == {}
    assert validate_remove_codes(plan_codes[:10], plan_codes) == {}

    # TC-03: 0 mã -> khóa `course_codes`
    err_0 = validate_remove_codes([], plan_codes)
    assert set(err_0) == {"course_codes"}

    # TC-04: 11 mã -> khóa `course_codes`
    err_11 = validate_remove_codes(plan_codes[:11], plan_codes)
    assert set(err_11) == {"course_codes"}

    # TC-05: mã lặp và mã không có trong kế hoạch -> khóa `course_codes[i]` và đúng thông điệp
    err_dup = validate_remove_codes(["PHI1006", "PHI1006"], ["PHI1006", "MAT2400"])
    assert set(err_dup) == {"course_codes[1]"}

    err_missing = validate_remove_codes(["PEC1008"], ["PHI1006", "MAT2400"])
    assert err_missing == {"course_codes[0]": "Học phần 'PEC1008' không có trong kế hoạch hiện tại."}

    # Gom đủ nhiều lỗi cùng lúc (>10, lặp và ngoài kế hoạch) và giữ nguyên input
    many_bad = [*plan_codes[:9], "PHI1006", "PHI1006", "PEC1008"]
    original_many = list(many_bad)
    err_all = validate_remove_codes(many_bad, plan_codes)
    assert set(err_all) == {"course_codes", "course_codes[10]", "course_codes[11]"}
    assert err_all["course_codes[11]"] == "Học phần 'PEC1008' không có trong kế hoạch hiện tại."
    assert many_bad == original_many


def test_undo_unavailable_reason_branches_priority_and_300s_boundary():
    t0 = datetime(2026, 12, 7, 9, 0, 0, tzinfo=UTC)
    expires_at = t0 + timedelta(seconds=UNDO_TTL_SECONDS)
    base_snap = {"consumed_at": None, "expires_at": expires_at, "version_after": 2}

    # snapshot=None hoặc current_version=None -> "none"
    assert undo_unavailable_reason(None, 2, t0) == UNDO_REASON_NONE
    assert undo_unavailable_reason(base_snap, None, t0) == UNDO_REASON_NONE
    assert undo_unavailable_reason(None, None, t0) == UNDO_REASON_NONE

    # Thứ tự ưu tiên: consumed > expired > plan_changed
    snap_all_three = {
        "consumed_at": t0 + timedelta(seconds=10),
        "expires_at": expires_at,
        "version_after": 2,
    }
    assert undo_unavailable_reason(snap_all_three, 99, expires_at + timedelta(seconds=1)) == UNDO_REASON_CONSUMED

    # Chưa consume nhưng vừa hết hạn vừa đổi kế hoạch -> "expired"
    assert undo_unavailable_reason(base_snap, 99, expires_at + timedelta(seconds=1)) == UNDO_REASON_EXPIRED

    # Còn hạn nhưng đổi phiên bản -> "plan_changed"
    assert undo_unavailable_reason(base_snap, 3, t0 + timedelta(seconds=10)) == UNDO_REASON_PLAN_CHANGED

    # Biên 300,0 giây có múi giờ: 299.999s -> None, 300.0s -> "expired", 300.001s -> "expired"
    assert undo_unavailable_reason(base_snap, 2, t0 + timedelta(seconds=299, milliseconds=999)) is None
    assert undo_unavailable_reason(base_snap, 2, t0 + timedelta(seconds=300)) == UNDO_REASON_EXPIRED
    assert undo_unavailable_reason(base_snap, 2, t0 + timedelta(seconds=300, milliseconds=1)) == UNDO_REASON_EXPIRED

    # Kiểm tra đồng nhất múi giờ khác nhau (+07:00 vs UTC)
    vn_tz = timezone(timedelta(hours=7))
    now_vn_exact_300 = (t0 + timedelta(seconds=300)).astimezone(vn_tz)
    now_vn_before_300 = (t0 + timedelta(seconds=299, milliseconds=999)).astimezone(vn_tz)
    assert undo_unavailable_reason(base_snap, 2, now_vn_before_300) is None
    assert undo_unavailable_reason(base_snap, 2, now_vn_exact_300) == UNDO_REASON_EXPIRED

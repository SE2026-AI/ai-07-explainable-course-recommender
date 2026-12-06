"""Luật nghiệp vụ thuần cho kế hoạch học kỳ đã lưu và hoàn tác VT-097 (hợp đồng v2 §3, §6.11, §6.12; #63).

Tầng luật thuần túy:
- Không truy cập cơ sở dữ liệu, không import từ `src.api`, không dùng `ApiError` hay `pandas`.
- Chỉ nhận và trả các kiểu dữ liệu cơ bản của Python; lỗi kiểm tra trả về `dict[str, str]` ánh xạ
  đường dẫn trường -> thông điệp tiếng Việt để tầng API ánh xạ sang `422 validation_error` hoặc `409`.
"""
from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime
from typing import Any

# Hằng số nguồn duy nhất (hợp đồng v2 §6.11–6.12)
MAX_PLAN_COURSES = 30
MIN_REMOVE_COURSES = 1
MAX_REMOVE_COURSES = 10
UNDO_TTL_SECONDS = 300
MIN_SEMESTER = 1
MAX_SEMESTER = 12

# Kết quả phân loại học kỳ so với kỳ kế tiếp (`next_semester`)
SEMESTER_EDITABLE = "editable"
SEMESTER_READ_ONLY = "read_only"
SEMESTER_FUTURE = "future"
SEMESTER_OUT_OF_RANGE = "out_of_range"

# Lý do không thể hoàn tác (`undo_unavailable`, hợp đồng v2 §6.12)
UNDO_REASON_NONE = "none"
UNDO_REASON_CONSUMED = "consumed"
UNDO_REASON_EXPIRED = "expired"
UNDO_REASON_PLAN_CHANGED = "plan_changed"


def next_semester(semesters_completed: int) -> int:
    """Trả về số thứ tự học kỳ kế tiếp có thể lập/sửa kế hoạch (hợp đồng v2 §6.11)."""
    return semesters_completed + 1


def classify_plan_semester(semester: Any, semesters_completed: int) -> str:
    """Phân loại `semester` theo quyền thao tác so với `semesters_completed` (hợp đồng v2 §6.11–6.12).

    Trả về một trong bốn hằng:
    - `SEMESTER_OUT_OF_RANGE`: không phải `int` thuần (loại `bool`) hoặc nằm ngoài `[1..12]`.
    - `SEMESTER_READ_ONLY`: nhỏ hơn kỳ kế tiếp (`semester < semesters_completed + 1`).
    - `SEMESTER_FUTURE`: lớn hơn kỳ kế tiếp (`semester > semesters_completed + 1`).
    - `SEMESTER_EDITABLE`: đúng bằng kỳ kế tiếp (`semester == semesters_completed + 1`).
    """
    if isinstance(semester, bool) or not isinstance(semester, int):
        return SEMESTER_OUT_OF_RANGE
    if not (MIN_SEMESTER <= semester <= MAX_SEMESTER):
        return SEMESTER_OUT_OF_RANGE

    target = next_semester(semesters_completed)
    if semester < target:
        return SEMESTER_READ_ONLY
    if semester > target:
        return SEMESTER_FUTURE
    return SEMESTER_EDITABLE


def _collect_course_code_errors(
    codes: Sequence[str],
    allowed_codes: Collection[str],
    *,
    duplicate_message: str,
    missing_message: Callable[[str], str],
    reject_empty: bool = False,
) -> dict[str, str]:
    """Kiểm tra lặp và tồn tại trên từng phần tử `course_codes[i]`, giữ nguyên đầu vào."""
    allowed = set(allowed_codes)
    seen: set[str] = set()
    errors: dict[str, str] = {}
    for idx, code in enumerate(codes):
        field = f"course_codes[{idx}]"
        if reject_empty and (not isinstance(code, str) or not code):
            errors[field] = "Mã học phần không được để trống."
            continue
        if code in seen:
            errors[field] = duplicate_message
            continue
        seen.add(code)
        if code not in allowed:
            errors[field] = missing_message(code)
    return errors


def validate_saved_course_codes(
    course_codes: Sequence[str],
    curriculum_codes: Collection[str],
) -> dict[str, str]:
    """Kiểm tra danh sách mã học phần khi lưu kế hoạch `PUT /v2/me/plans/{semester}` (hợp đồng v2 §6.11).

    Gom mọi lỗi trong một lần kiểm:
    - Số lượng phần tử trong `[0..MAX_PLAN_COURSES]` (quá giới hạn -> lỗi ở `course_codes`).
    - Không rỗng, không lặp (v2 từ chối lặp bằng 422 khác `plan-check` v1; lỗi ở `course_codes[i]`).
    - Mỗi mã phải thuộc `curriculum_codes` của khung hiện tại (lỗi ở `course_codes[i]`).

    Không sửa đổi hay đổi thứ tự các tham số đầu vào.
    """
    errors: dict[str, str] = {}
    if len(course_codes) > MAX_PLAN_COURSES:
        errors["course_codes"] = f"Kế hoạch chỉ được chứa tối đa {MAX_PLAN_COURSES} học phần."
    errors.update(
        _collect_course_code_errors(
            course_codes,
            curriculum_codes,
            duplicate_message="Mã học phần bị lặp trong kế hoạch.",
            missing_message=lambda code: f"Học phần '{code}' không thuộc khung chương trình đào tạo hiện tại.",
            reject_empty=True,
        )
    )
    return errors


def validate_remove_codes(
    remove_codes: Sequence[str],
    plan_codes: Sequence[str],
) -> dict[str, str]:
    """Kiểm tra tập mã học phần cần bỏ cho `POST /v2/me/plans/{semester}/remove` (hợp đồng v2 §6.12).

    Gom mọi lỗi trong một lần kiểm:
    - Số lượng mã bỏ trong `[MIN_REMOVE_COURSES..MAX_REMOVE_COURSES]` (lỗi ở `course_codes`).
    - Không chứa mã lặp (lỗi ở `course_codes[i]`).
    - Mọi mã phải đang có trong `plan_codes` (lỗi ở `course_codes[i]`).

    Không sửa đổi hay đổi thứ tự các tham số đầu vào.
    """
    errors: dict[str, str] = {}
    if len(remove_codes) < MIN_REMOVE_COURSES:
        errors["course_codes"] = f"Phải chọn ít nhất {MIN_REMOVE_COURSES} học phần để bỏ khỏi kế hoạch."
    elif len(remove_codes) > MAX_REMOVE_COURSES:
        errors["course_codes"] = f"Chỉ được bỏ tối đa {MAX_REMOVE_COURSES} học phần trong một lần."
    errors.update(
        _collect_course_code_errors(
            remove_codes,
            plan_codes,
            duplicate_message="Mã học phần bị lặp trong yêu cầu bỏ môn.",
            missing_message=lambda code: f"Học phần '{code}' không có trong kế hoạch hiện tại.",
        )
    )
    return errors


def undo_unavailable_reason(
    snapshot: Mapping[str, Any] | None,
    current_version: int | None,
    now: datetime,
) -> str | None:
    """Xác định lý do không thể hoàn tác theo thứ tự ưu tiên hoặc `None` nếu hợp lệ (hợp đồng v2 §6.12).

    Thứ tự kiểm (trả ngay khi gặp):
    1. `snapshot is None` hoặc `current_version is None` -> `"none"`
    2. `snapshot["consumed_at"] is not None` -> `"consumed"`
    3. `now >= snapshot["expires_at"]` -> `"expired"`
    4. `current_version != snapshot["version_after"]` -> `"plan_changed"`

    Quy ước biên 300 giây: đúng `300,0` giây (`now == expires_at`) đã tính là hết hạn để khớp điều kiện
    `expires_at > now` của `UserDataStore.consume_undo_snapshot()`. Bản v1 (`src/rules/plan_undo.py`) dùng
    `now > snap.expires_at` nên còn cho phép đúng `300,0` giây; v1 sẽ bị gỡ ở API-7 nên không sửa theo.
    """
    if snapshot is None or current_version is None:
        return UNDO_REASON_NONE
    if snapshot["consumed_at"] is not None:
        return UNDO_REASON_CONSUMED
    if now >= snapshot["expires_at"]:
        return UNDO_REASON_EXPIRED
    if current_version != snapshot["version_after"]:
        return UNDO_REASON_PLAN_CHANGED
    return None

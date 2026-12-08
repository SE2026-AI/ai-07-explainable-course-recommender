"""Kiểm tra luật nghiệp vụ của gói CTĐT đã đúng cấu trúc (v2 §6.14)."""

from collections import Counter, defaultdict
from collections.abc import Collection, Mapping
from typing import Any

from src.rules.status import reachable_sums


def _in_cycle(code: str, graph: dict[str, list[str]]) -> bool:
    """Kiểm tra xem có đường đi từ mã này quay lại chính nó hay không."""
    pending = graph[code].copy()
    seen = set()
    while pending:
        current = pending.pop()
        if current == code:
            return True
        if current not in seen:
            seen.add(current)
            pending.extend(graph.get(current, ()))
    return False


def validate_curriculum_package(
    package: Mapping[str, Any],
    existing_courses: Mapping[str, Mapping[str, Any]],
    faculty_codes: Collection[str],
) -> list[dict[str, str]]:
    """Trả về mọi lỗi nghiệp vụ của gói. Hai danh mục đầu vào thuộc cùng trường với khung.

    existing_courses ánh xạ mã học phần sang bản ghi có name và credits.
    Bên gọi kiểm tra kiểu của các trường trước khi áp dụng luật nghiệp vụ.
    """
    curriculum, blocks, courses = package["curriculum"], package["blocks"], package["courses"]
    errors = []

    def error(path: str, message: str) -> None:
        errors.append({"path": path, "message": message})

    faculty = curriculum.get("faculty_code")
    if faculty not in faculty_codes:
        error("curriculum.faculty_code", f"Mã khoa {faculty} không có trong danh mục." if faculty else "Thiếu mã khoa.")

    counts = Counter(block["block_code"] for block in blocks)
    children = defaultdict(list)
    for block in blocks:
        children[block.get("parent_block_code")].append(block)

    seen = set()
    by_code = {}
    for i, block in enumerate(blocks):
        code = block["block_code"]
        if code in seen:
            error(f"blocks[{i}].block_code", f"Mã khối {code} bị trùng.")
        seen.add(code)
        if counts[code] == 1:
            by_code[code] = block
        parent = block.get("parent_block_code")
        if parent is not None and parent not in counts:
            error(f"blocks[{i}].parent_block_code", f"Khối cha {parent} của {code} không tồn tại.")

    parents = {code: [b["parent_block_code"]] for code, b in by_code.items() if b.get("parent_block_code") in by_code}
    for i, block in enumerate(blocks):
        code = block["block_code"]
        if code in parents and _in_cycle(code, parents):
            error(f"blocks[{i}].parent_block_code", f"Khối {code} nằm trong vòng tham chiếu khối cha.")

    course_counts = Counter(c["course_code"] for c in courses)
    semesters = {c["course_code"]: c["recommended_semester"] for c in courses if course_counts[c["course_code"]] == 1}
    graph = {code: [] for code in semesters}
    ambiguous_blocks = {c["block_code"] for c in courses if course_counts[c["course_code"]] > 1}
    credits = defaultdict(list)
    seen_courses = set()
    total_known = all(course["block_code"] in by_code for course in courses)
    for i, course in enumerate(courses):
        code, block_code = course["course_code"], course["block_code"]
        path = f"courses[{i}]"
        if code in seen_courses:
            error(f"{path}.course_code", f"Mã học phần {code} bị trùng trong gói.")
        seen_courses.add(code)
        existing = existing_courses.get(code)
        if existing is not None:
            if existing["name"] != course["course_name"]:
                error(path, f"Tên học phần {code} khác với danh mục.")
            if existing["credits"] != course["credits"]:
                error(path, f"Số tín chỉ của {code} khác với danh mục.")
        if block_code not in counts:
            error(f"{path}.block_code", f"Khối {block_code} của học phần {code} không tồn tại.")
        block = by_code.get(block_code)
        if block is not None:
            if block["selection_rule"] == "container" or children[block_code]:
                error(f"{path}.block_code", f"Học phần {code} chỉ được xếp vào khối lá, không thể xếp vào {block_code}.")
            credits[block_code].append(course["credits"])
        for j, group in enumerate(course["prerequisites"]):
            group_path = f"{path}.prerequisites[{j}]"
            alternatives = set()
            for k, prerequisite in enumerate(group):
                if prerequisite in alternatives:
                    error(f"{group_path}[{k}]", f"Mã {prerequisite} bị trùng trong cùng nhóm tiên quyết của {code}.")
                alternatives.add(prerequisite)
            internal = alternatives.intersection(course_counts)
            if not internal:
                error(group_path, f"Nhóm tiên quyết của {code} phải có ít nhất một học phần thuộc gói.")
            elif internal.issubset(semesters) and min(semesters[x] for x in internal) >= course["recommended_semester"]:
                error(group_path, f"Nhóm tiên quyết của {code} cần có học phần thuộc gói ở học kỳ sớm hơn.")
            if code in graph:
                graph[code].extend(internal.intersection(semesters))

    total = sum(b["required_credits"] for b in blocks if b["selection_rule"] == "choose_credits" and b["counts_toward_total"])
    for i, block in enumerate(blocks):
        code, rule, required = block["block_code"], block["selection_rule"], block["required_credits"]
        if code not in by_code:
            continue
        path = f"blocks[{i}].required_credits"
        if rule == "all" and block["counts_toward_total"]:
            total_known = total_known and code not in ambiguous_blocks
            total += sum(credits[code])
        if rule == "container":
            expected = sum(b["required_credits"] for b in children[code] if b["counts_toward_total"])
            if expected != required:
                error(path, f"Khối {code} yêu cầu {required} tín chỉ nhưng tổng các khối con được tính là {expected}.")
        elif code in ambiguous_blocks:
            continue
        elif rule == "all":
            expected = sum(credits[code])
            if expected != required:
                error(path, f"Khối {code} yêu cầu {required} tín chỉ nhưng tổng tín chỉ các môn là {expected}.")
        elif rule == "choose_credits" and (
            required not in reachable_sums(credits[code]) or (required == 0 and 0 not in credits[code])
        ):
            error(path, f"Khối {code} không có tổ hợp học phần đạt đúng {required} tín chỉ.")

    if total_known and total != curriculum["total_credits"]:
        error("curriculum.total_credits", f"Tổng tín chỉ tính được là {total}, khác total_credits {curriculum['total_credits']}.")

    for i, course in enumerate(courses):
        code = course["course_code"]
        if code in graph and _in_cycle(code, graph):
            error(f"courses[{i}].prerequisites", f"Học phần {code} nằm trong vòng tiên quyết.")
    return errors

"""Sinh các CSV chương trình đào tạo của `data/seed` từ các gói CTĐT trong `data/curricula` (DATA-7, #78).

    python -m tools.build_seed            # kiểm mọi gói rồi ghi lại CSV
    python -m tools.build_seed --check    # chỉ kiểm, không ghi; sai thì thoát mã 1

Mỗi khung là một file `data/curricula/<trường>/<curriculum_code>.json`, theo định dạng gói CTĐT của hợp đồng v2
mục 6.14, cộng trường `status` (`draft`, `active` hoặc `retired`) chỉ dùng trong repo. `index.json` cùng thư mục ghi:

- `curricula`: thứ tự các khung khi ghi CSV. Khung mới thêm vào **cuối**, để học phần cũ giữ nguyên vị trí trong
  `courses.csv` (khóa `id` khi nạp đi theo thứ tự dòng, và vài truy vấn sắp theo `id`);
- `shared_sources`: văn bản dùng chung, không là văn bản ban hành riêng một khung (quy chế, giả định của nhóm).

Ghi lại các file: `curricula.csv`, `majors.csv`, `data_sources.csv`, `courses.csv`, `curriculum_blocks.csv`,
`curriculum_courses.csv`, `prerequisites.csv`, `course_topics.csv`, `course_skills.csv`. Các file khác của
`data/seed` (trường, khoa, chủ đề, kỹ năng, thang điểm, học kỳ, `data_issues.csv`…) vẫn sửa tay; công cụ chỉ
đọc chúng để kiểm mã. Không sửa tay các file công cụ ghi: sửa gói rồi chạy lại lệnh này. Chạy lại phải ra y
hệt từng byte; CI chạy lệnh này rồi `git diff --exit-code data/seed`.

Kiểm tra gồm hình dạng gói (trường bắt buộc, kiểu), mã tham chiếu (khoa, chủ đề, kỹ năng, thang điểm, văn
bản), và học phần, ngành dùng chung giữa các gói phải khai báo giống nhau. Luật nghiệp vụ của gói (tổng tín
chỉ, khối, tiên quyết…) là RULES-10 (`src/rules/curriculum_package.py`, #80): khi module đó có mặt, mọi gói
được kiểm bằng nó; trước đó, `test/test_reference_data.py` kiểm các luật này trên CSV sinh ra.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

try:  # RULES-10 (#80, PR #84). Chưa merge thì dựa vào test/test_reference_data.py chạy trên CSV sinh ra.
    from src.rules.curriculum_package import validate_curriculum_package
except ModuleNotFoundError as exc:  # pragma: no cover - chỉ đúng trước khi #84 merge
    if exc.name != "src.rules.curriculum_package":
        raise  # lỗi import thật bên trong RULES-10 thì phải báo, không lặng lẽ bỏ qua bước kiểm
    validate_curriculum_package = None

PACKAGES_DIR = Path("data/curricula")
SEED_DIR = Path("data/seed")
STATUSES = ("draft", "active", "retired")
SELECTION_RULES = ("all", "choose_credits", "container")
DEGREE_LEVELS = ("bachelor", "engineer", "master", "doctor")

# Trường của gói: (tên, kiểu, bắt buộc). Kiểu `int` không nhận bool; `None` trong JSON coi như thiếu.
CURRICULUM_FIELDS = [
    ("curriculum_code", str, True), ("major_code", str, True), ("major_name", str, True),
    ("major_name_en", str, False), ("faculty_code", str, True), ("degree_level", str, False),
    ("is_pilot", bool, False), ("name", str, True), ("name_en", str, False), ("program_type", str, True),
    ("effective_from_cohort", int, True), ("effective_to_cohort", int, False), ("total_credits", int, True),
    ("standard_semesters", int, True), ("max_credits_per_term", int, True), ("grading_scheme_code", str, True),
    ("source", dict, True),
]
SOURCE_FIELDS = [
    ("code", str, True), ("title", str, True), ("document_number", str, False), ("issued_date", str, False),
    ("issuer", str, False), ("file_name", str, False), ("note", str, False),
]
BLOCK_FIELDS = [
    ("block_code", str, True), ("parent_block_code", str, False), ("block_name", str, True),
    ("selection_rule", str, True), ("required_credits", int, True), ("counts_toward_total", bool, True),
    ("sort_order", int, True), ("note", str, False),
]
COURSE_FIELDS = [
    ("course_code", str, True), ("course_name", str, True), ("course_name_en", str, False), ("credits", int, True),
    ("lecture_hours", int, False), ("practice_hours", int, False), ("self_study_hours", int, False),
    ("teaching_language", str, False), ("topic_code", str, False), ("skills", list, False),
    ("block_code", str, True), ("sort_no", int, True), ("recommended_semester", int, True),
    ("recommended_semester_source", str, False), ("note", str, False), ("prerequisites", list, True),
]
# Thuộc tính của học phần (bảng `courses`, `course_topics`, `course_skills`), dùng chung giữa các khung.
SHARED_COURSE_KEYS = ("course_name", "course_name_en", "credits", "lecture_hours", "practice_hours",
                      "self_study_hours", "teaching_language", "topic_code", "skills")
SHARED_MAJOR_KEYS = ("major_name", "major_name_en", "faculty_code", "degree_level", "is_pilot")


class PackageError(Exception):
    """Gói sai: `errors` là danh sách câu lỗi, mỗi câu có đường dẫn tới chỗ sai."""

    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = errors


def _check_fields(obj, fields, path, errors, allow_extra=()):
    if not isinstance(obj, dict):
        errors.append(f"{path}: phải là object")
        return
    known = {name for name, _, _ in fields} | set(allow_extra)
    for key in sorted(set(obj) - known):
        errors.append(f"{path}.{key}: trường lạ")
    for name, kind, required in fields:
        value = obj.get(name)
        if value is None:
            if required:
                errors.append(f"{path}.{name}: thiếu")
            continue
        ok = isinstance(value, kind) and not (kind is int and isinstance(value, bool))
        if not ok or (kind is str and not value.strip()):
            errors.append(f"{path}.{name}: phải là {kind.__name__}{' khác rỗng' if kind is str else ''}")


def check_shape(package, file_code):
    """Kiểm hình dạng một gói. Trả về danh sách lỗi, rỗng nghĩa là đúng hình dạng."""
    errors = []
    if not isinstance(package, dict):
        return ["gói phải là object"]
    for key in sorted(set(package) - {"status", "curriculum", "blocks", "courses"}):
        errors.append(f"{key}: trường lạ")
    if package.get("status") not in STATUSES:
        errors.append(f"status: phải là một trong {', '.join(STATUSES)}")
    cur = package.get("curriculum")
    _check_fields(cur, CURRICULUM_FIELDS, "curriculum", errors)
    if isinstance(cur, dict):
        _check_fields(cur.get("source"), SOURCE_FIELDS, "curriculum.source", errors)
        if cur.get("curriculum_code") != file_code:
            errors.append(f"curriculum.curriculum_code: phải trùng tên file ({file_code})")
        if cur.get("degree_level") is not None and cur["degree_level"] not in DEGREE_LEVELS:
            errors.append(f"curriculum.degree_level: phải là một trong {', '.join(DEGREE_LEVELS)}")
    for section, fields in (("blocks", BLOCK_FIELDS), ("courses", COURSE_FIELDS)):
        items = package.get(section)
        if not isinstance(items, list) or not items:
            errors.append(f"{section}: phải là danh sách khác rỗng")
            continue
        for i, item in enumerate(items):
            _check_fields(item, fields, f"{section}[{i}]", errors)
    for i, block in enumerate(package.get("blocks") or []):
        if isinstance(block, dict) and block.get("selection_rule") not in SELECTION_RULES:
            errors.append(f"blocks[{i}].selection_rule: phải là một trong {', '.join(SELECTION_RULES)}")
    for i, course in enumerate(package.get("courses") or []):
        if not isinstance(course, dict):
            continue
        groups = course.get("prerequisites")
        if isinstance(groups, list):
            for j, group in enumerate(groups):
                if not isinstance(group, list) or not all(isinstance(c, str) and c for c in group):
                    errors.append(f"courses[{i}].prerequisites[{j}]: phải là danh sách mã học phần")
        skills = course.get("skills")
        if isinstance(skills, list) and not all(isinstance(s, str) and s for s in skills):
            errors.append(f"courses[{i}].skills: phải là danh sách mã kỹ năng")
    return errors


def _read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load(packages_dir=PACKAGES_DIR, seed_dir=SEED_DIR):
    """Đọc và kiểm mọi gói. Trả về `(university_code, index, packages)`; sai thì ném `PackageError`."""
    errors = []
    universities = sorted(p for p in packages_dir.iterdir() if p.is_dir())
    if len(universities) != 1:
        raise PackageError([f"{packages_dir}: cần đúng một thư mục trường, có {len(universities)}"])
    uni_dir = universities[0]
    uni = uni_dir.name
    index = json.loads((uni_dir / "index.json").read_text(encoding="utf-8"))
    order = index.get("curricula", [])
    files = sorted(p.stem for p in uni_dir.glob("*.json") if p.name != "index.json")
    for code in sorted(set(files) - set(order)):
        errors.append(f"{uni_dir / (code + '.json')}: chưa có trong index.json (thêm mã khung vào cuối `curricula`)")
    for code in sorted(set(order) - set(files)):
        errors.append(f"index.json: không có file {code}.json")
    if len(order) != len(set(order)):
        errors.append("index.json: `curricula` có mã lặp")
    shared_sources = index.get("shared_sources", [])
    for i, src in enumerate(shared_sources):
        _check_fields(src, SOURCE_FIELDS, f"index.json shared_sources[{i}]", errors)
    if errors:
        raise PackageError(errors)

    packages = {}
    for code in order:
        path = uni_dir / f"{code}.json"
        package = json.loads(path.read_text(encoding="utf-8"))
        errors += [f"{path}: {e}" for e in check_shape(package, code)]
        packages[code] = package
    if errors:
        raise PackageError(errors)

    faculties = {r["code"] for r in _read_csv(seed_dir / "faculties.csv") if r["university_code"] == uni}
    topics = {r["code"] for r in _read_csv(seed_dir / "topics.csv")}
    skills = {r["code"] for r in _read_csv(seed_dir / "skills.csv")}
    schemes = {r["code"] for r in _read_csv(seed_dir / "grading_schemes.csv") if r["university_code"] == uni}
    sources = {s["code"]: ("index.json", s) for s in shared_sources}
    courses, majors = {}, {}
    for code, package in packages.items():
        path, cur = uni_dir / f"{code}.json", package["curriculum"]
        if cur["faculty_code"] not in faculties:
            errors.append(f"{path}: curriculum.faculty_code: khoa {cur['faculty_code']} không có trong faculties.csv")
        if cur["grading_scheme_code"] not in schemes:
            errors.append(f"{path}: curriculum.grading_scheme_code: không có thang điểm {cur['grading_scheme_code']}")
        src = cur["source"]
        if src["code"] in sources and sources[src["code"]][1] != src:
            errors.append(f"{path}: curriculum.source: văn bản {src['code']} khác với {sources[src['code']][0]}")
        sources.setdefault(src["code"], (str(path), src))
        major = {k: cur.get(k) for k in SHARED_MAJOR_KEYS}
        if cur["major_code"] in majors and majors[cur["major_code"]][1] != major:
            errors.append(f"{path}: curriculum: ngành {cur['major_code']} khai báo khác {majors[cur['major_code']][0]}")
        majors.setdefault(cur["major_code"], (str(path), major))
        seen = set()
        for i, course in enumerate(package["courses"]):
            c = course["course_code"]
            if c in seen:
                errors.append(f"{path}: courses[{i}].course_code: học phần {c} lặp trong gói")
            seen.add(c)
            if course.get("topic_code") is not None and course["topic_code"] not in topics:
                errors.append(f"{path}: courses[{i}].topic_code: chủ đề {course['topic_code']} không có trong topics.csv")
            for s in course.get("skills") or []:
                if s not in skills:
                    errors.append(f"{path}: courses[{i}].skills: kỹ năng {s} không có trong skills.csv")
            shared = {k: course.get(k) for k in SHARED_COURSE_KEYS}
            if c in courses and courses[c][1] != shared:
                diff = ", ".join(k for k in SHARED_COURSE_KEYS if courses[c][1][k] != shared[k])
                errors.append(f"{path}: courses[{i}]: học phần {c} khác {courses[c][0]} ở {diff}")
            courses.setdefault(c, (str(path), shared))
    for code, package in packages.items():
        path = uni_dir / f"{code}.json"
        for i, course in enumerate(package["courses"]):
            ref = course.get("recommended_semester_source")
            if ref is not None and ref not in sources:
                errors.append(f"{path}: courses[{i}].recommended_semester_source: không có văn bản {ref}")
    if errors:
        raise PackageError(errors)

    if validate_curriculum_package is not None:
        for code, package in packages.items():
            path = uni_dir / f"{code}.json"
            # Danh mục học phần đã có = học phần của các khung khác; gói đang kiểm có thể dùng lại chúng.
            existing = {c: {"name": v[1]["course_name"], "credits": v[1]["credits"]} for c, v in courses.items()
                        if v[0] != str(path)}
            errors += [f"{path}: {e['path']}: {e['message']}"
                       for e in validate_curriculum_package(package, existing, faculties)]
        if errors:
            raise PackageError(errors)
    return uni, index, packages


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


def _csv_text(header, rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([_cell(row.get(h)) for h in header])
    return "﻿" + out.getvalue()


def tables(uni, index, packages):
    """Các bảng CSV sinh từ gói: `{tên file: (tiêu đề, danh sách dòng)}`."""
    t = {name: [] for name in ("curricula", "majors", "data_sources", "courses", "curriculum_blocks",
                               "curriculum_courses", "prerequisites", "course_topics", "course_skills")}
    seen_majors, seen_sources, seen_courses = set(), set(), set()
    for code, package in packages.items():
        cur, src = package["curriculum"], package["curriculum"]["source"]
        t["curricula"].append(dict(code=code, university_code=uni, major_code=cur["major_code"], name=cur["name"],
                                   name_en=cur.get("name_en"), program_type=cur["program_type"],
                                   effective_from_cohort=cur["effective_from_cohort"],
                                   effective_to_cohort=cur.get("effective_to_cohort"),
                                   total_credits=cur["total_credits"], standard_semesters=cur["standard_semesters"],
                                   max_credits_per_term=cur["max_credits_per_term"],
                                   grading_scheme_code=cur["grading_scheme_code"], source_code=src["code"],
                                   status=package["status"]))
        if cur["major_code"] not in seen_majors:
            seen_majors.add(cur["major_code"])
            t["majors"].append(dict(university_code=uni, code=cur["major_code"], name=cur["major_name"],
                                    name_en=cur.get("major_name_en"), faculty_code=cur["faculty_code"],
                                    degree_level=cur.get("degree_level") or "bachelor",
                                    is_pilot=bool(cur.get("is_pilot"))))
        if src["code"] not in seen_sources:
            seen_sources.add(src["code"])
            t["data_sources"].append(src)
        for b in package["blocks"]:
            t["curriculum_blocks"].append(dict(curriculum_code=code, code=b["block_code"],
                                               parent_code=b.get("parent_block_code"), name=b["block_name"],
                                               selection_rule=b["selection_rule"],
                                               required_credits=b["required_credits"],
                                               counts_toward_total=b["counts_toward_total"],
                                               sort_order=b["sort_order"], note=b.get("note")))
        for c in package["courses"]:
            course = c["course_code"]
            if course not in seen_courses:
                seen_courses.add(course)
                t["courses"].append(dict(university_code=uni, code=course, name=c["course_name"],
                                         name_en=c.get("course_name_en"), credits=c["credits"],
                                         lecture_hours=c.get("lecture_hours"), practice_hours=c.get("practice_hours"),
                                         self_study_hours=c.get("self_study_hours"),
                                         teaching_language=c.get("teaching_language") or "vi"))
                if c.get("topic_code") is not None:
                    t["course_topics"].append(dict(university_code=uni, course_code=course,
                                                   topic_code=c["topic_code"], is_primary=True))
                for skill in c.get("skills") or []:
                    t["course_skills"].append(dict(university_code=uni, course_code=course, skill_code=skill,
                                                   weight="1.0"))
            t["curriculum_courses"].append(dict(curriculum_code=code, block_code=c["block_code"], course_code=course,
                                                sort_no=c["sort_no"], recommended_semester=c["recommended_semester"],
                                                recommended_semester_source=c.get("recommended_semester_source"),
                                                note=c.get("note")))
            for g, group in enumerate(c["prerequisites"], start=1):
                for required in group:
                    t["prerequisites"].append(dict(curriculum_code=code, course_code=course, group_no=g,
                                                   required_course_code=required, requirement_type="prerequisite"))
    t["data_sources"] += [s for s in index.get("shared_sources", []) if s["code"] not in seen_sources]
    headers = {
        "curricula": ["code", "university_code", "major_code", "name", "name_en", "program_type",
                      "effective_from_cohort", "effective_to_cohort", "total_credits", "standard_semesters",
                      "max_credits_per_term", "grading_scheme_code", "source_code", "status"],
        "majors": ["university_code", "code", "name", "name_en", "faculty_code", "degree_level", "is_pilot"],
        "data_sources": ["code", "title", "document_number", "issued_date", "issuer", "file_name", "note"],
        "courses": ["university_code", "code", "name", "name_en", "credits", "lecture_hours", "practice_hours",
                    "self_study_hours", "teaching_language"],
        "curriculum_blocks": ["curriculum_code", "code", "parent_code", "name", "selection_rule", "required_credits",
                              "counts_toward_total", "sort_order", "note"],
        "curriculum_courses": ["curriculum_code", "block_code", "course_code", "sort_no", "recommended_semester",
                               "recommended_semester_source", "note"],
        "prerequisites": ["curriculum_code", "course_code", "group_no", "required_course_code", "requirement_type"],
        "course_topics": ["university_code", "course_code", "topic_code", "is_primary"],
        "course_skills": ["university_code", "course_code", "skill_code", "weight"],
    }
    return {name: (headers[name], rows) for name, rows in t.items()}


def build(packages_dir=PACKAGES_DIR, seed_dir=SEED_DIR, write=True):
    """Kiểm mọi gói, rồi ghi CSV khi `write`. Trả về danh sách file đã đổi nội dung."""
    uni, index, packages = load(packages_dir, seed_dir)
    changed = []
    for name, (header, rows) in tables(uni, index, packages).items():
        path = seed_dir / f"{name}.csv"
        data = _csv_text(header, rows).encode("utf-8")
        if not path.exists() or path.read_bytes() != data:
            changed.append(path)
            if write:
                path.write_bytes(data)
    return changed


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="chỉ kiểm gói và so CSV, không ghi")
    a = ap.parse_args()
    try:
        changed = build(write=not a.check)
    except PackageError as exc:
        for line in exc.errors:
            print(line, file=sys.stderr)
        sys.exit(1)
    for path in changed:
        print(f"{'lệch' if a.check else 'đã ghi'}: {path}")
    if a.check and changed:
        sys.exit(1)


if __name__ == "__main__":
    main()

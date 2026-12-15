"""Tầng dữ liệu cho gói CTĐT do admin nhập (ADMIN-1, #78; hợp đồng v2 mục 6.14–6.15).

    store = CurriculumStore(engine)
    store.add(package)                  # khung mới, vào ở trạng thái draft
    store.replace(code, package)        # thay toàn bộ một khung draft
    store.activate(code)                # draft -> active, kiểm lại gói
    store.retire(code)                  # active -> retired
    store.list_curricula()              # mọi khung kèm student_count

Mỗi thao tác chạy trong một transaction. Gói sai luật thì ném `CurriculumInvalid` với danh sách lỗi
`{"path", "message"}` như `details.errors` của `422 curriculum_invalid`, và không ghi gì. Tầng API (API-8) đổi các
ngoại lệ ở đây sang mã lỗi của hợp đồng.

Luật nghiệp vụ của gói là RULES-10 (`src.rules.curriculum_package.validate_curriculum_package`). Ở đây chỉ kiểm
thêm những gì cần database (mã khung trùng, thang điểm, khoa của ngành đã có, chủ đề, kỹ năng, văn bản nguồn) và
kỹ năng lặp trong một học phần, vì RULES-10 không xét kỹ năng.

Học phần dùng chung giữa các khung (§6.14 quy định 3). "Danh mục học phần đã có" khi kiểm một gói là các học
phần đang thuộc **một khung khác**: tên và số tín chỉ phải trùng. Học phần chưa thuộc khung nào khác (mới, hoặc
chỉ thuộc khung draft đang được thay) thì được ghi theo gói, nên sửa một gói draft sửa được cả tên, tín chỉ của
học phần mới mà gói đó thêm.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.rules.curriculum_package import validate_curriculum_package

DEFAULT_UNIVERSITY = "HUS"
SELECTION_RULES = ("all", "choose_credits", "container")
DEGREE_LEVELS = ("bachelor", "engineer", "master", "doctor")

# (tên, kiểu, bắt buộc). Kiểu `int` không nhận bool; `None` coi như thiếu.
_CURRICULUM = [
    ("curriculum_code", str, True), ("major_code", str, True), ("major_name", str, True),
    ("major_name_en", str, False), ("faculty_code", str, True), ("degree_level", str, False),
    ("is_pilot", bool, False), ("name", str, True), ("name_en", str, False), ("program_type", str, True),
    ("effective_from_cohort", int, True), ("effective_to_cohort", int, False), ("total_credits", int, True),
    ("standard_semesters", int, True), ("max_credits_per_term", int, True), ("grading_scheme_code", str, True),
    ("source", dict, True),
]
_SOURCE = [
    ("code", str, True), ("title", str, True), ("document_number", str, False), ("issued_date", str, False),
    ("issuer", str, False), ("file_name", str, False), ("note", str, False),
]
_BLOCK = [
    ("block_code", str, True), ("parent_block_code", str, False), ("block_name", str, True),
    ("selection_rule", str, True), ("required_credits", int, True), ("counts_toward_total", bool, True),
    ("sort_order", int, True), ("note", str, False),
]
_COURSE = [
    ("course_code", str, True), ("course_name", str, True), ("course_name_en", str, False), ("credits", int, True),
    ("lecture_hours", int, False), ("practice_hours", int, False), ("self_study_hours", int, False),
    ("teaching_language", str, False), ("topic_code", str, False), ("skills", list, False),
    ("block_code", str, True), ("sort_no", int, True), ("recommended_semester", int, True),
    ("recommended_semester_source", str, False), ("note", str, False), ("prerequisites", list, True),
]


class CurriculumError(Exception):
    """Lỗi nghiệp vụ của kho khung chương trình."""


class CurriculumInvalid(CurriculumError):
    """Gói sai: `errors` là danh sách `{"path", "message"}` (422 `curriculum_invalid`)."""

    def __init__(self, errors: list[dict[str, str]]):
        super().__init__("; ".join(f"{e['path']}: {e['message']}" for e in errors))
        self.errors = errors


class CurriculumNotFound(CurriculumError):
    """Không có khung này (404 `curriculum_not_found`)."""

    def __init__(self, curriculum_code: str):
        super().__init__(f"Không có khung {curriculum_code}.")
        self.curriculum_code = curriculum_code


class CurriculumExists(CurriculumError):
    """Mã khung đã có (409 `curriculum_exists`)."""

    def __init__(self, curriculum_code: str):
        super().__init__(f"Khung {curriculum_code} đã có.")
        self.curriculum_code = curriculum_code


class CurriculumNotDraft(CurriculumError):
    """Sửa hoặc kích hoạt một khung không còn ở draft (409 `curriculum_not_draft`)."""

    def __init__(self, curriculum_code: str, status: str):
        super().__init__(f"Khung {curriculum_code} đang ở trạng thái {status}, không còn draft.")
        self.curriculum_code, self.status = curriculum_code, status


class CurriculumNotActive(CurriculumError):
    """Ngừng một khung không ở active (409 `curriculum_not_active`)."""

    def __init__(self, curriculum_code: str, status: str):
        super().__init__(f"Khung {curriculum_code} đang ở trạng thái {status}, không phải active.")
        self.curriculum_code, self.status = curriculum_code, status


def _shape(obj: Any, fields: list, path: str, errors: list[dict[str, str]]) -> None:
    def err(p: str, message: str) -> None:
        errors.append({"path": p, "message": message})

    if not isinstance(obj, dict):
        err(path, "Phải là object.")
        return
    known = {name for name, _, _ in fields}
    for key in sorted(set(obj) - known):
        err(f"{path}.{key}" if path else key, "Trường không có trong gói CTĐT.")
    for name, kind, required in fields:
        p = f"{path}.{name}" if path else name
        value = obj.get(name)
        if value is None:
            if required:
                err(p, "Thiếu trường bắt buộc.")
            continue
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            err(p, f"Sai kiểu, cần {kind.__name__}.")
        elif kind is str and not value.strip():
            err(p, "Không được để trống.")


def check_shape(package: Any) -> list[dict[str, str]]:
    """Kiểm hình dạng gói (trường, kiểu) trước khi kiểm luật. Trả về danh sách lỗi `{path, message}`."""
    errors: list[dict[str, str]] = []
    if not isinstance(package, dict):
        return [{"path": "", "message": "Gói phải là object."}]
    for key in sorted(set(package) - {"curriculum", "blocks", "courses"}):
        errors.append({"path": key, "message": "Trường không có trong gói CTĐT."})
    _shape(package.get("curriculum"), _CURRICULUM, "curriculum", errors)
    cur = package.get("curriculum")
    if isinstance(cur, dict):
        if isinstance(cur.get("source"), dict):
            _shape(cur["source"], _SOURCE, "curriculum.source", errors)
            issued = cur["source"].get("issued_date")
            if isinstance(issued, str) and issued.strip():
                try:
                    date.fromisoformat(issued)
                except ValueError:
                    errors.append({"path": "curriculum.source.issued_date", "message": "Ngày theo dạng YYYY-MM-DD."})
        if isinstance(cur.get("degree_level"), str) and cur["degree_level"] not in DEGREE_LEVELS:
            errors.append({"path": "curriculum.degree_level", "message": f"Phải là một trong {', '.join(DEGREE_LEVELS)}."})
    for section, fields in (("blocks", _BLOCK), ("courses", _COURSE)):
        items = package.get(section)
        if not isinstance(items, list) or not items:
            errors.append({"path": section, "message": "Phải là danh sách khác rỗng."})
            continue
        for i, item in enumerate(items):
            _shape(item, fields, f"{section}[{i}]", errors)
            if not isinstance(item, dict):
                continue
            if section == "blocks" and isinstance(item.get("selection_rule"), str) \
                    and item["selection_rule"] not in SELECTION_RULES:
                errors.append({"path": f"blocks[{i}].selection_rule",
                               "message": f"Phải là một trong {', '.join(SELECTION_RULES)}."})
            if section == "courses":
                for j, group in enumerate(item.get("prerequisites") or []):
                    if not isinstance(group, list) or not all(isinstance(c, str) and c.strip() for c in group):
                        errors.append({"path": f"courses[{i}].prerequisites[{j}]",
                                       "message": "Mỗi nhóm tiên quyết là danh sách mã học phần."})
                skills = item.get("skills")
                if isinstance(skills, list) and not all(isinstance(s, str) and s.strip() for s in skills):
                    errors.append({"path": f"courses[{i}].skills", "message": "Phải là danh sách mã kỹ năng."})
    return errors


class CurriculumStore:
    """Thêm, thay, kích hoạt, ngừng khung chương trình của một trường (mặc định `HUS`).

    `after_write`: hàm gọi sau mỗi thao tác ghi đã commit, ví dụ `repo.clear_cache` để tiến trình này thấy ngay
    khung mới (FIX-5)."""

    def __init__(self, engine, university_code: str = DEFAULT_UNIVERSITY,
                 after_write: Callable[[], None] | None = None):
        self.engine = engine
        self.university_code = university_code
        self.after_write = after_write

    # ---------------- Đọc ----------------
    def list_curricula(self) -> list[dict[str, Any]]:
        """Mọi khung của trường, sắp theo mã, kèm `student_count` = số tài khoản đang chọn khung đó (§6.14)."""
        with self.engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT cu.code AS curriculum_code, cu.name, m.code AS major_code, cu.total_credits, cu.status,
                       (SELECT count(*) FROM student_profiles sp
                        WHERE sp.curriculum_code = cu.code AND sp.university_code = u.code) AS student_count
                FROM curricula cu JOIN majors m ON m.id = cu.major_id JOIN universities u ON u.id = m.university_id
                WHERE u.code = :u ORDER BY cu.code COLLATE ucs_basic"""), {"u": self.university_code}).mappings().all()
        return [dict(r) for r in rows]

    def package(self, curriculum_code: str) -> dict[str, Any]:
        """Dựng lại gói CTĐT của một khung từ database (không có `status`)."""
        with self.engine.connect() as conn:
            return self._package(conn, self._curriculum_row(conn, curriculum_code)["id"])

    # ---------------- Ghi ----------------
    def add(self, package: dict[str, Any]) -> dict[str, str]:
        """Thêm một khung mới ở trạng thái `draft`."""
        self._raise_shape(package)
        code = package["curriculum"]["curriculum_code"]
        try:
            with self.engine.begin() as conn:
                uni_id = self._university_id(conn)
                if self._find(conn, code) is not None:
                    raise CurriculumExists(code)
                self._validate(conn, uni_id, package, replacing=None)
                self._insert(conn, uni_id, package)
        except IntegrityError as exc:       # hai admin thêm cùng mã một lúc
            if self._exists(code):
                raise CurriculumExists(code) from exc
            raise
        self._written()
        return {"curriculum_code": code, "status": "draft"}

    def replace(self, curriculum_code: str, package: dict[str, Any]) -> dict[str, str]:
        """Thay toàn bộ một khung `draft` bằng gói mới, cùng luật như `add`."""
        self._raise_shape(package)
        if package["curriculum"]["curriculum_code"] != curriculum_code:
            raise CurriculumInvalid([{"path": "curriculum.curriculum_code",
                                      "message": f"Phải trùng mã khung trên đường dẫn ({curriculum_code})."}])
        with self.engine.begin() as conn:
            uni_id = self._university_id(conn)
            row = self._curriculum_row(conn, curriculum_code, lock=True)
            if row["status"] != "draft":
                raise CurriculumNotDraft(curriculum_code, row["status"])
            self._validate(conn, uni_id, package, replacing=row["id"])
            conn.execute(text("DELETE FROM curricula WHERE id = :i"), {"i": row["id"]})   # khối, học phần: CASCADE
            self._insert(conn, uni_id, package)
        self._written()
        return {"curriculum_code": curriculum_code, "status": "draft"}

    def activate(self, curriculum_code: str) -> dict[str, str]:
        """`draft` -> `active`, sau khi kiểm lại gói đang lưu bằng RULES-10 (§6.15)."""
        with self.engine.begin() as conn:
            uni_id = self._university_id(conn)
            row = self._curriculum_row(conn, curriculum_code, lock=True)
            if row["status"] != "draft":
                raise CurriculumNotDraft(curriculum_code, row["status"])
            package = self._package(conn, row["id"])
            self._validate(conn, uni_id, package, replacing=row["id"])
            conn.execute(text("UPDATE curricula SET status = 'active' WHERE id = :i"), {"i": row["id"]})
        self._written()
        return {"curriculum_code": curriculum_code, "status": "active"}

    def retire(self, curriculum_code: str) -> dict[str, str]:
        """`active` -> `retired` (§6.15)."""
        with self.engine.begin() as conn:
            self._university_id(conn)
            row = self._curriculum_row(conn, curriculum_code, lock=True)
            if row["status"] != "active":
                raise CurriculumNotActive(curriculum_code, row["status"])
            conn.execute(text("UPDATE curricula SET status = 'retired' WHERE id = :i"), {"i": row["id"]})
        self._written()
        return {"curriculum_code": curriculum_code, "status": "retired"}

    # ---------------- Nội bộ ----------------
    def _written(self) -> None:
        if self.after_write is not None:
            self.after_write()

    @staticmethod
    def _raise_shape(package: Any) -> None:
        errors = check_shape(package)
        if errors:
            raise CurriculumInvalid(errors)

    def _university_id(self, conn) -> int:
        uni_id = conn.execute(text("SELECT id FROM universities WHERE code = :u"), {"u": self.university_code}).scalar()
        if uni_id is None:
            raise CurriculumError(f"Chưa có trường {self.university_code} trong database.")
        return uni_id

    def _find(self, conn, code: str, lock: bool = False):
        sql = """SELECT cu.id, cu.status FROM curricula cu JOIN majors m ON m.id = cu.major_id
                 JOIN universities u ON u.id = m.university_id WHERE cu.code = :c AND u.code = :u"""
        return conn.execute(text(sql + (" FOR UPDATE OF cu" if lock else "")),
                            {"c": code, "u": self.university_code}).mappings().first()

    def _curriculum_row(self, conn, code: str, lock: bool = False):
        row = self._find(conn, code, lock)
        if row is None:
            raise CurriculumNotFound(code)
        return row

    def _exists(self, code: str) -> bool:
        with self.engine.connect() as conn:
            return conn.execute(text("SELECT EXISTS (SELECT 1 FROM curricula WHERE code = :c)"), {"c": code}).scalar()

    def _validate(self, conn, uni_id: int, package: dict[str, Any], replacing: int | None) -> None:
        """Kiểm gói bằng RULES-10 cộng các mã cần tra database. Sai thì ném `CurriculumInvalid`."""
        cur = package["curriculum"]
        faculties = {r.code for r in conn.execute(text("SELECT code FROM faculties WHERE university_id = :u"),
                                                  {"u": uni_id})}
        # Học phần đang thuộc một khung khác: tên và tín chỉ phải giữ nguyên (§6.14 quy định 3).
        existing = {r.code: {"name": r.name, "credits": r.credits} for r in conn.execute(text("""
            SELECT DISTINCT c.code, c.name, c.credits FROM courses c
            JOIN curriculum_courses cc ON cc.course_id = c.id
            WHERE c.university_id = :u AND cc.curriculum_id IS DISTINCT FROM :r"""), {"u": uni_id, "r": replacing})}
        errors = list(validate_curriculum_package(package, existing, faculties))

        def err(path: str, message: str) -> None:
            errors.append({"path": path, "message": message})

        if conn.execute(text("SELECT NOT EXISTS (SELECT 1 FROM grading_schemes WHERE code = :g AND university_id = :u)"),
                        {"g": cur["grading_scheme_code"], "u": uni_id}).scalar():
            err("curriculum.grading_scheme_code", f"Chưa có thang điểm {cur['grading_scheme_code']}.")
        major = conn.execute(text("""SELECT f.code AS faculty_code FROM majors m LEFT JOIN faculties f ON f.id = m.faculty_id
                                     WHERE m.university_id = :u AND m.code = :m"""),
                             {"u": uni_id, "m": cur["major_code"]}).mappings().first()
        if major is not None and major["faculty_code"] != cur["faculty_code"]:
            err("curriculum.faculty_code",
                f"Ngành {cur['major_code']} đã có và thuộc khoa {major['faculty_code']}, không phải {cur['faculty_code']}.")
        src = cur["source"]
        old = conn.execute(text("SELECT title FROM data_sources WHERE code = :c"), {"c": src["code"]}).scalar()
        if old is not None and old != src["title"]:
            err("curriculum.source.title", f"Văn bản {src['code']} đã có với tiêu đề khác.")
        sources = {r.code for r in conn.execute(text("SELECT code FROM data_sources"))} | {src["code"]}
        topics = {r.code for r in conn.execute(text("SELECT code FROM topics"))}
        skills = {r.code for r in conn.execute(text("SELECT code FROM skills"))}
        for i, c in enumerate(package["courses"]):
            if c.get("topic_code") is not None and c["topic_code"] not in topics:
                err(f"courses[{i}].topic_code", f"Không có chủ đề {c['topic_code']}.")
            for k, s in enumerate(c.get("skills") or []):
                if s in c["skills"][:k]:  # ràng buộc UNIQUE của course_skills; RULES-10 không xét kỹ năng
                    err(f"courses[{i}].skills[{k}]", f"Kỹ năng {s} bị trùng.")
                elif s not in skills:
                    err(f"courses[{i}].skills[{k}]", f"Không có kỹ năng {s}.")
            ref = c.get("recommended_semester_source")
            if ref is not None and ref not in sources:
                err(f"courses[{i}].recommended_semester_source", f"Không có văn bản {ref}.")
        if errors:
            raise CurriculumInvalid(errors)

    def _insert(self, conn, uni_id: int, package: dict[str, Any]) -> None:
        """Ghi một gói đã kiểm thành khung `draft`. Học phần chưa thuộc khung nào khác được ghi theo gói."""
        cur, src = package["curriculum"], package["curriculum"]["source"]
        source_id = conn.execute(text("SELECT id FROM data_sources WHERE code = :c"), {"c": src["code"]}).scalar()
        if source_id is None:
            source_id = conn.execute(text("""
                INSERT INTO data_sources (code, title, document_number, issued_date, issuer, file_name, note)
                VALUES (:code, :title, :document_number, CAST(:issued_date AS date), :issuer, :file_name, :note)
                RETURNING id"""), {k: src.get(k) for k, _, _ in _SOURCE}).scalar()
        faculty_id = conn.execute(text("SELECT id FROM faculties WHERE university_id = :u AND code = :f"),
                                  {"u": uni_id, "f": cur["faculty_code"]}).scalar()
        major_id = conn.execute(text("SELECT id FROM majors WHERE university_id = :u AND code = :m"),
                                {"u": uni_id, "m": cur["major_code"]}).scalar()
        if major_id is None:
            major_id = conn.execute(text("""
                INSERT INTO majors (university_id, faculty_id, code, name, name_en, degree_level, is_pilot)
                VALUES (:u, :f, :code, :name, :name_en, :degree, :pilot) RETURNING id"""),
                {"u": uni_id, "f": faculty_id, "code": cur["major_code"], "name": cur["major_name"],
                 "name_en": cur.get("major_name_en"), "degree": cur.get("degree_level") or "bachelor",
                 "pilot": bool(cur.get("is_pilot"))}).scalar()
        scheme_id = conn.execute(text("SELECT id FROM grading_schemes WHERE university_id = :u AND code = :g"),
                                 {"u": uni_id, "g": cur["grading_scheme_code"]}).scalar()
        curriculum_id = conn.execute(text("""
            INSERT INTO curricula (code, major_id, name, name_en, program_type, effective_from_cohort,
                                   effective_to_cohort, total_credits, standard_semesters, max_credits_per_term,
                                   grading_scheme_id, source_id, status)
            VALUES (:code, :major, :name, :name_en, :ptype, :efrom, :eto, :total, :sems, :maxc, :scheme, :src, 'draft')
            RETURNING id"""), {"code": cur["curriculum_code"], "major": major_id, "name": cur["name"],
                               "name_en": cur.get("name_en"), "ptype": cur["program_type"],
                               "efrom": cur["effective_from_cohort"], "eto": cur.get("effective_to_cohort"),
                               "total": cur["total_credits"], "sems": cur["standard_semesters"],
                               "maxc": cur["max_credits_per_term"], "scheme": scheme_id, "src": source_id}).scalar()

        block_ids = {}
        for b in package["blocks"]:
            block_ids[b["block_code"]] = conn.execute(text("""
                INSERT INTO curriculum_blocks (curriculum_id, code, name, selection_rule, required_credits,
                                               counts_toward_total, sort_order, note)
                VALUES (:c, :code, :name, :rule, :req, :counts, :sort, :note) RETURNING id"""),
                {"c": curriculum_id, "code": b["block_code"], "name": b["block_name"], "rule": b["selection_rule"],
                 "req": b["required_credits"], "counts": b["counts_toward_total"], "sort": b["sort_order"],
                 "note": b.get("note")}).scalar()
        for b in package["blocks"]:
            if b.get("parent_block_code") is not None:
                conn.execute(text("UPDATE curriculum_blocks SET parent_block_id = :p WHERE id = :i"),
                             {"p": block_ids[b["parent_block_code"]], "i": block_ids[b["block_code"]]})

        # Học phần đang thuộc khung khác giữ nguyên; học phần còn lại (mới, hoặc không còn khung nào dùng) ghi theo gói.
        in_use = {r.code for r in conn.execute(text("""
            SELECT DISTINCT c.code FROM courses c JOIN curriculum_courses cc ON cc.course_id = c.id
            WHERE c.university_id = :u"""), {"u": uni_id})}
        topic_ids = {r.code: r.id for r in conn.execute(text("SELECT id, code FROM topics"))}
        skill_ids = {r.code: r.id for r in conn.execute(text("SELECT id, code FROM skills"))}
        source_ids = {r.code: r.id for r in conn.execute(text("SELECT id, code FROM data_sources"))}
        course_ids = {}
        for c in package["courses"]:
            values = {"u": uni_id, "code": c["course_code"], "name": c["course_name"], "name_en": c.get("course_name_en"),
                      "credits": c["credits"], "lh": c.get("lecture_hours"), "ph": c.get("practice_hours"),
                      "sh": c.get("self_study_hours"), "lang": c.get("teaching_language") or "vi"}
            course_id = conn.execute(text("SELECT id FROM courses WHERE university_id = :u AND code = :code"),
                                     values).scalar()
            if course_id is None:
                course_id = conn.execute(text("""
                    INSERT INTO courses (university_id, code, name, name_en, credits, lecture_hours, practice_hours,
                                         self_study_hours, teaching_language)
                    VALUES (:u, :code, :name, :name_en, :credits, :lh, :ph, :sh, :lang) RETURNING id"""), values).scalar()
            elif c["course_code"] not in in_use:
                conn.execute(text("""
                    UPDATE courses SET name = :name, name_en = :name_en, credits = :credits, lecture_hours = :lh,
                                       practice_hours = :ph, self_study_hours = :sh, teaching_language = :lang
                    WHERE id = :id"""), {**values, "id": course_id})
            if c["course_code"] not in in_use:
                conn.execute(text("DELETE FROM course_topics WHERE course_id = :i"), {"i": course_id})
                conn.execute(text("DELETE FROM course_skills WHERE course_id = :i"), {"i": course_id})
                if c.get("topic_code") is not None:
                    conn.execute(text("INSERT INTO course_topics (course_id, topic_id, is_primary) VALUES (:c, :t, TRUE)"),
                                 {"c": course_id, "t": topic_ids[c["topic_code"]]})
                for s in c.get("skills") or []:
                    conn.execute(text("INSERT INTO course_skills (course_id, skill_id, weight) VALUES (:c, :s, 1.0)"),
                                 {"c": course_id, "s": skill_ids[s]})
            course_ids[c["course_code"]] = course_id

        all_courses = {r.code: r.id for r in conn.execute(text("SELECT id, code FROM courses WHERE university_id = :u"),
                                                          {"u": uni_id})}
        for c in package["courses"]:
            cc_id = conn.execute(text("""
                INSERT INTO curriculum_courses (curriculum_id, block_id, course_id, sort_no, recommended_semester,
                                                recommended_semester_source_id, note)
                VALUES (:cur, :block, :course, :sort, :sem, :src, :note) RETURNING id"""),
                {"cur": curriculum_id, "block": block_ids[c["block_code"]], "course": course_ids[c["course_code"]],
                 "sort": c["sort_no"], "sem": c["recommended_semester"],
                 "src": source_ids.get(c.get("recommended_semester_source")), "note": c.get("note")}).scalar()
            for g, group in enumerate(c["prerequisites"], start=1):
                for required in group:
                    conn.execute(text("""
                        INSERT INTO prerequisites (curriculum_course_id, group_no, required_course_code,
                                                   required_course_id, requirement_type)
                        VALUES (:cc, :g, :code, :rid, 'prerequisite')"""),
                        {"cc": cc_id, "g": g, "code": required, "rid": all_courses.get(required)})

    def _package(self, conn, curriculum_id: int) -> dict[str, Any]:
        cur = conn.execute(text("""
            SELECT cu.code AS curriculum_code, m.code AS major_code, m.name AS major_name, m.name_en AS major_name_en,
                   f.code AS faculty_code, m.degree_level, m.is_pilot, cu.name, cu.name_en, cu.program_type,
                   cu.effective_from_cohort, cu.effective_to_cohort, cu.total_credits, cu.standard_semesters,
                   cu.max_credits_per_term, g.code AS grading_scheme_code, s.code AS s_code, s.title AS s_title,
                   s.document_number AS s_document_number, s.issued_date AS s_issued_date, s.issuer AS s_issuer,
                   s.file_name AS s_file_name, s.note AS s_note
            FROM curricula cu JOIN majors m ON m.id = cu.major_id LEFT JOIN faculties f ON f.id = m.faculty_id
            JOIN grading_schemes g ON g.id = cu.grading_scheme_id LEFT JOIN data_sources s ON s.id = cu.source_id
            WHERE cu.id = :i"""), {"i": curriculum_id}).mappings().one()
        curriculum = {k: v for k, v in cur.items() if not k.startswith("s_") and v is not None}
        if cur["s_code"] is not None:
            source = {k[2:]: v for k, v in cur.items() if k.startswith("s_") and v is not None}
            if "issued_date" in source:
                source["issued_date"] = source["issued_date"].isoformat()
            curriculum["source"] = source
        blocks = []
        for b in conn.execute(text("""
                SELECT b.code AS block_code, p.code AS parent_block_code, b.name AS block_name, b.selection_rule,
                       b.required_credits, b.counts_toward_total, b.sort_order, b.note
                FROM curriculum_blocks b LEFT JOIN curriculum_blocks p ON p.id = b.parent_block_id
                WHERE b.curriculum_id = :i ORDER BY b.sort_order, b.code COLLATE ucs_basic"""), {"i": curriculum_id}).mappings():
            blocks.append({k: v for k, v in b.items() if v is not None})
        prereq: dict[str, dict[int, list[str]]] = {}
        for p in conn.execute(text("""
                SELECT c.code AS course_code, p.group_no, p.required_course_code
                FROM prerequisites p JOIN curriculum_courses cc ON cc.id = p.curriculum_course_id
                JOIN courses c ON c.id = cc.course_id WHERE cc.curriculum_id = :i ORDER BY p.id"""),
                {"i": curriculum_id}):
            prereq.setdefault(p.course_code, {}).setdefault(p.group_no, []).append(p.required_course_code)
        skills: dict[str, list[str]] = {}
        for r in conn.execute(text("""
                SELECT c.code AS course_code, s.code FROM curriculum_courses cc JOIN courses c ON c.id = cc.course_id
                JOIN course_skills cs ON cs.course_id = c.id JOIN skills s ON s.id = cs.skill_id
                WHERE cc.curriculum_id = :i
                ORDER BY c.code COLLATE ucs_basic, s.code COLLATE ucs_basic"""), {"i": curriculum_id}):
            skills.setdefault(r.course_code, []).append(r.code)
        courses = []
        for c in conn.execute(text("""
                SELECT c.code AS course_code, c.name AS course_name, c.name_en AS course_name_en, c.credits,
                       c.lecture_hours, c.practice_hours, c.self_study_hours, c.teaching_language,
                       (SELECT t.code FROM course_topics ct JOIN topics t ON t.id = ct.topic_id
                        WHERE ct.course_id = c.id AND ct.is_primary LIMIT 1) AS topic_code,
                       b.code AS block_code, cc.sort_no, cc.recommended_semester, s.code AS recommended_semester_source,
                       cc.note
                FROM curriculum_courses cc JOIN courses c ON c.id = cc.course_id
                JOIN curriculum_blocks b ON b.id = cc.block_id
                LEFT JOIN data_sources s ON s.id = cc.recommended_semester_source_id
                WHERE cc.curriculum_id = :i ORDER BY cc.sort_no, c.code COLLATE ucs_basic"""), {"i": curriculum_id}).mappings():
            item = {k: v for k, v in c.items() if v is not None}
            if c["course_code"] in skills:
                item["skills"] = skills[c["course_code"]]
            groups = prereq.get(c["course_code"], {})
            item["prerequisites"] = [groups[g] for g in sorted(groups)]
            courses.append(item)
        return {"curriculum": curriculum, "blocks": blocks, "courses": courses}

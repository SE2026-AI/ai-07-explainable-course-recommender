"""Tầng truy cập dữ liệu trả đúng số liệu mà tầng API và tầng nghiệp vụ sẽ dùng.

Các bài ở đây kiểm chính lớp `Repository`, không kiểm luật học vụ: mỗi hàm phải trả đủ cột mà
hợp đồng API cần, và các số phải khớp với CSV gốc hoặc khớp lẫn nhau.
"""
import pandas as pd
import pytest
from conftest import curricula_codes

CURRICULA = curricula_codes()
SEED = "data/seed/"


def test_universities_match_csv(repo):
    universities = repo.universities()
    csv = pd.read_csv(SEED + "universities.csv")
    assert set(universities.columns) >= {"university_code", "name", "name_en", "short_name", "is_demo"}
    assert list(universities["university_code"]) == sorted(csv["code"])
    assert (universities["is_demo"] == 0).all(), "dữ liệu thật không được chứa trường giả lập"


def test_terms_include_target_term(repo):
    terms = repo.terms("HUS")
    csv = pd.read_csv(SEED + "terms.csv", dtype=str)
    assert list(terms["term_code"]) == sorted(csv["code"]), "thiếu học kỳ, hoặc chưa sắp theo mã"
    assert repo.setting("target_term_code") in set(terms["term_code"])
    assert terms["term_no"].isin([1, 2, 3]).all()
    assert repo.terms("KHONG-CO-TRUONG-NAY").empty


@pytest.mark.parametrize("curriculum", CURRICULA)
def test_blocks_form_a_tree(repo_all, curriculum):
    blocks = repo_all.blocks(curriculum)
    codes = set(blocks["block_code"])
    parents = blocks["parent_block_code"].dropna()
    assert not blocks.empty
    assert set(parents) <= codes, f"{curriculum}: khối cha không tồn tại {set(parents) - codes}"
    assert len(blocks) - len(parents) >= 1, f"{curriculum}: không có khối gốc"
    assert blocks["selection_rule"].isin(["all", "choose_credits", "container"]).all()
    assert (blocks["block_code"].value_counts() == 1).all(), f"{curriculum}: mã khối bị trùng"


@pytest.mark.parametrize("curriculum", CURRICULA)
def test_blocks_cover_elective_blocks(repo_all, curriculum):
    """`blocks` là bản đầy đủ, nên phải phủ được `elective_blocks` và khớp số tín chỉ cần chọn."""
    blocks, electives = repo_all.blocks(curriculum), repo_all.elective_blocks(curriculum)
    assert set(electives["block_code"]) == set(blocks[blocks["selection_rule"] == "choose_credits"]["block_code"])
    required = blocks.set_index("block_code")["required_credits"]
    for _, block in electives.iterrows():
        assert required[block["block_code"]] == block["required_credits"], \
            f"{curriculum} khối {block['block_code']}"


def test_data_issues_match_csv(repo):
    issues = repo.data_issues()
    csv = pd.read_csv(SEED + "data_issues.csv")
    assert len(issues) == len(csv)
    assert set(issues.columns) >= {"source_code", "source_title", "document_number", "entity_type",
                                   "entity_key", "issue_type", "description", "status"}
    assert issues["status"].isin(["open", "resolved_in_data", "closed"]).all()
    assert issues["source_title"].notna().all(), "mỗi vấn đề phải truy được về một văn bản"


def test_block_progress_sums_to_credits_earned(repo):
    """Tín chỉ đã đạt của các khối tính vào tổng phải cộng lại bằng credits_earned của sinh viên."""
    students = repo.students().sort_values("student_code").head(10)
    assert not students.empty
    for _, student in students.iterrows():
        progress = repo.block_progress(student["student_id"])
        counted = progress[progress["counts_toward_total"] == 1]["earned_credits"].sum()
        assert counted == student["credits_earned"], f"sinh viên {student['student_code']}"
        assert (progress[progress["selection_rule"] == "container"]["earned_credits"] == 0).all()
        assert len(progress) == len(repo.blocks(student["curriculum_code"])), "thiếu khối chưa học môn nào"


def _same(a, b):
    """So hai giá trị của một ô, coi NaN bằng NaN."""
    if isinstance(a, float) and isinstance(b, float) and pd.isna(a) and pd.isna(b):
        return True
    return a == b


def test_student_matches_its_row_in_students_for_every_student(repo_all):
    """`student()` lọc kết quả theo học kỳ bằng SQL riêng, vì view `v_student_progress` không nhận tham số.
    Ở học kỳ cần gợi ý, hai đường phải cho cùng giá trị ở MỌI cột — đây là chốt chặn hai bản công thức
    tín chỉ và GPA lệch nhau."""
    students = repo_all.students()
    assert not students.empty
    for _, expected in students.iterrows():
        actual = repo_all.student(expected["university_code"], expected["student_code"])
        assert list(actual.index) == list(expected.index)
        diff = [col for col in expected.index if not _same(actual[col], expected[col])]
        assert not diff, f"{expected['university_code']}/{expected['student_code']}: lệch ở {diff}"


def test_student_sees_only_results_from_terms_before_the_requested_one(repo_all):
    """Hợp đồng mục 3.1: T04 trượt MAT2505 ở kỳ 20242, học lại đạt ở kỳ 20251. Nhìn từ đầu kỳ 20251 thì
    môn đó vẫn đang nợ, và T04 mới học năm thứ hai."""
    before = repo_all.student("HUS", "T04", "20251")
    assert "MAT2505" in before["outstanding_courses"] and "MAT2505" not in before["passed_courses"]
    assert before["latest_attempts"]["MAT2505"] == {"term_code": "20242", "attempt_no": 1, "score": 3.5,
                                                     "letter_grade": "F", "status": "failed"}
    assert before["year_of_study"] == 2
    now = repo_all.student("HUS", "T04")
    assert "MAT2505" in now["passed_courses"] and "MAT2505" not in now["outstanding_courses"]
    assert now["latest_attempts"]["MAT2505"]["term_code"] == "20251"
    assert now["year_of_study"] == 3
    assert before["credits_earned"] < now["credits_earned"]


def test_block_progress_uses_the_same_term_as_student(repo_all):
    for term in ("20251", None):
        student = repo_all.student("HUS", "T04", term)
        progress = repo_all.block_progress(student["student_id"], term)
        assert progress[progress["counts_toward_total"] == 1]["earned_credits"].sum() == student["credits_earned"]


def test_student_is_none_when_unknown_and_rejects_a_term_outside_the_calendar(repo_all):
    assert repo_all.student("HUS", "KHONG-CO") is None
    assert repo_all.student("DEMO", "26000001") is None, "mã sinh viên chỉ duy nhất trong một trường"
    with pytest.raises(KeyError):
        repo_all.student("HUS", "T04", "19991")


def test_student_programs_tell_a_missing_student_from_a_known_one(repo_all):
    assert repo_all.student_programs("HUS", "KHONG-CO").empty
    programs = repo_all.student_programs("HUS", "T04")
    assert len(programs) == 1 and bool(programs.iloc[0]["is_primary"]) and programs.iloc[0]["status"] == "active"


def test_term_looks_up_the_calendar_of_that_university_only(repo_all):
    assert repo_all.term("HUS", "20251")["term_no"] == 1
    with pytest.raises(KeyError):
        repo_all.term("KHONG-CO-TRUONG-NAY", "20251")


@pytest.mark.parametrize("curriculum", CURRICULA)
def test_prerequisite_graph_rebuilds_the_groups_of_curriculum_courses(repo_all, curriculum):
    """Hợp đồng mục 6.9: gom cạnh theo môn rồi theo `group_no` phải ra đúng `prerequisite_groups` của
    mục 6.3, mọi đầu mút đều là một nút, và thứ tự tất định theo mục 3.3."""
    nodes, edges = repo_all.prerequisite_graph(curriculum)
    courses = repo_all.curriculum_courses(curriculum)
    assert list(nodes["course_code"]) == list(courses["course_code"]), "nút phải theo sort_no như học phần của khung"
    assert set(edges["course_code"]) | set(edges["required_course_code"]) <= set(nodes["course_code"])
    order = ["course_code", "group_no", "required_course_code"]
    assert edges[order].values.tolist() == edges.sort_values(order)[order].values.tolist()
    rebuilt = {code: [list(g["required_course_code"]) for _, g in rows.groupby("group_no")]
               for code, rows in edges.groupby("course_code")}
    for row in courses.itertuples():
        assert rebuilt.get(row.course_code, []) == row.prerequisite_groups, row.course_code


def test_prerequisite_graph_keeps_an_or_group_on_one_group_number(repo_all):
    """DEMO: CS202 cần CS101 HOẶC MAT2505 — hai cạnh, cùng một `group_no`."""
    _, edges = repo_all.prerequisite_graph("DEMO-7480201-2024")
    cs202 = edges[edges["course_code"] == "CS202"]
    assert sorted(cs202["required_course_code"]) == ["CS101", "MAT2505"]
    assert cs202["group_no"].nunique() == 1


@pytest.mark.parametrize("curriculum", CURRICULA)
def test_curriculum_course_lists_are_deterministic(repo_all, curriculum):
    """Hợp đồng mục 1, nguyên tắc 7: thứ tự không được phụ thuộc thứ tự dòng của database."""
    for row in repo_all.curriculum_courses(curriculum).itertuples():
        assert row.skills == sorted(row.skills), row.course_code
        assert row.topics[1:] == sorted(row.topics[1:]), row.course_code
        if isinstance(row.primary_topic, str):
            assert row.topics[0] == row.primary_topic, row.course_code
        for group in row.prerequisite_groups:
            assert group == sorted(group), row.course_code


def test_code_lists_follow_python_sorting_whatever_the_database_locale():
    """Locale `en_US.utf8` (mặc định của image postgres, cũng là của CI) bỏ qua dấu `_` khi sắp, nên `ORDER BY code`
    xếp `cong_x` trước `co_so_x`, ngược với `sorted()`. Repository sắp bằng `COLLATE ucs_basic` để không phụ thuộc
    locale."""
    from sqlalchemy import text

    from src.data.db.build import scratch_build
    from src.data.repository import Repository

    codes = ["cong_x", "co_so_x", "MAT_Z"]
    with scratch_build(["data/seed"]) as engine:
        with engine.begin() as c:
            course_id = c.execute(text("SELECT id FROM courses WHERE code = 'MAT2400'")).scalar()
            for code in codes:
                skill_id = c.execute(text("INSERT INTO skills (code, name) VALUES (:c, :n) RETURNING id"),
                                     {"c": code, "n": f"Kỹ năng {code}"}).scalar()
                c.execute(text("INSERT INTO course_skills (course_id, skill_id) VALUES (:i, :s)"),
                          {"i": course_id, "s": skill_id})
        courses = Repository(engine=engine).curriculum_courses("HUS-7480113QTD-2022").set_index("course_code")
        skills = courses.loc["MAT2400", "skills"]
        added = [skill for skill in skills if skill in codes]
        assert added == sorted(codes)
        assert skills == sorted(skills)


def test_grade_conversions_of_hus_have_nine_levels_and_only_f_fails(repo_all):
    scale = repo_all.grade_conversions("HUS-7480113QTD-2022")
    assert list(scale.columns) == ["letter", "min_score", "max_score", "grade_point", "is_pass"]
    assert list(scale["letter"]) == ["A+", "A", "B+", "B", "C+", "C", "D+", "D", "F"]
    assert list(scale.loc[scale["is_pass"] == 0, "letter"]) == ["F"]
    assert scale.iloc[0].to_dict() == {"letter": "A+", "min_score": 9.0, "max_score": 10.0, "grade_point": 4.0,
                                       "is_pass": 1}


def test_grade_conversions_follow_the_scale_of_the_curriculum_not_a_constant(repo_all):
    """Trường DEMO có thang riêng: năm mức, đạt từ 5,0 chứ không phải 4,0 như HUS."""
    scale = repo_all.grade_conversions("DEMO-7480201-2024")
    assert list(scale["letter"]) == ["A", "B", "C", "D", "F"]
    assert scale.loc[scale["letter"] == "D", "min_score"].item() == 5.0
    with pytest.raises(KeyError):
        repo_all.grade_conversions("KHONG-CO-KHUNG-NAY")


@pytest.mark.parametrize("curriculum", CURRICULA)
def test_grade_conversions_agree_with_the_pass_score_of_the_curriculum(repo_all, curriculum):
    """Tầng luật quyết định đạt hay trượt bằng `pass_score` (mục 6.10), còn điểm chữ lấy từ bảng này: hai nguồn
    phải nói cùng một điều. Mức đạt thấp nhất bắt đầu đúng ở `pass_score`, và các mức phủ hết từ 0 tới
    `max_score` theo thứ tự giảm dần, không chồng lên nhau."""
    scale = repo_all.grade_conversions(curriculum)
    grading = repo_all.curriculum(curriculum)
    assert list(scale["min_score"]) == sorted(scale["min_score"], reverse=True)
    assert scale[scale["is_pass"] == 1]["min_score"].min() == float(grading["pass_score"])
    assert scale[scale["is_pass"] == 0]["max_score"].max() < float(grading["pass_score"])
    assert scale.iloc[0]["max_score"] == float(grading["max_score"]) and scale.iloc[-1]["min_score"] == 0
    assert (scale["max_score"].iloc[1:].to_numpy() < scale["min_score"].iloc[:-1].to_numpy()).all()

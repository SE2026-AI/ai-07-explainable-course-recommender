"""Dữ liệu tham chiếu (trường, ngành, khung, học phần…) đúng với văn bản và tự nhất quán.
Mọi bài chạy cho MỌI khung CTĐT có trong dữ liệu."""
import pytest
from conftest import curricula_codes

from src.data.curriculum_store import CurriculumStore
from src.rules.curriculum_package import validate_curriculum_package

CURRICULA = curricula_codes()


@pytest.fixture(scope="module")
def goi_ctdt(repo_all):
    """Gói CTĐT (§6.14 v2) của mọi khung trong database, kể cả khung DEMO của test, dựng lại bằng CurriculumStore."""
    rows = repo_all._q("""SELECT c.code, u.code AS university_code FROM curricula c
                          JOIN majors m ON m.id = c.major_id JOIN universities u ON u.id = m.university_id""")
    return {r.code: (r.university_code, CurriculumStore(repo_all.engine, university_code=r.university_code).package(r.code))
            for r in rows.itertuples()}


@pytest.mark.parametrize("cur", CURRICULA)
def test_khung_dung_luat_goi_ctdt(repo_all, goi_ctdt, cur):
    """Luật cấu trúc khung chỉ viết một lần, ở RULES-10 (§6.14 quy định 4 v2): tổng tín chỉ, khối cha bằng tổng khối
    con, khối `all` bằng tổng tín chỉ môn, môn chỉ ở khối lá, khối tự chọn ghép được đúng số tín chỉ, tiên quyết
    (mỗi nhóm có mã thuộc khung, học kỳ sớm hơn, không tạo vòng), mã trùng. Cùng luật với API admin và `build_seed`."""
    uni, package = goi_ctdt[cur]
    existing = {c["course_code"]: {"name": c["course_name"], "credits": c["credits"]}
                for code, (u, other) in goi_ctdt.items() if u == uni and code != cur for c in other["courses"]}
    faculties = set(repo_all._q("""SELECT f.code FROM faculties f JOIN universities u ON u.id = f.university_id
                                   WHERE u.code = :u""", u=uni)["code"])
    assert validate_curriculum_package(package, existing, faculties) == []


def test_gio_hoc_khop_tin_chi_tru_loi_da_ghi_nhan(repo_all):
    hp = repo_all._q("""SELECT u.code AS u, c.code, c.credits, c.lecture_hours + c.practice_hours + c.self_study_hours AS h
                        FROM courses c JOIN universities u ON u.id = c.university_id WHERE c.lecture_hours IS NOT NULL""")
    lech = {f"{r.u}:{r.code}" for r in hp.itertuples() if r.h != r.credits * 50}
    da_ghi = set(repo_all._q("SELECT entity_key FROM data_issues WHERE issue_type = 'hours_mismatch'")["entity_key"])
    assert lech == da_ghi


@pytest.mark.parametrize("cur", CURRICULA)
def test_moi_hoc_phan_co_chu_de_chinh_va_ky_nang(repo_all, cur):
    """Thiếu đặc trưng thì thuật toán không nối được điểm môn đã học với môn tự chọn liên quan."""
    c = repo_all.curriculum_courses(cur)
    assert c["primary_topic"].notna().all(), list(c.loc[c["primary_topic"].isna(), "course_code"])
    assert (c["skills"].str.len() > 0).all(), list(c.loc[c["skills"].str.len() == 0, "course_code"])


@pytest.mark.parametrize("cur", CURRICULA)
def test_moi_khoi_tu_chon_co_mon_thuoc_nhieu_chu_de_hoac_mot_lua_chon(repo_all, cur):
    """Khối tự chọn có từ 2 chủ đề trở lên thì điểm mạnh theo chủ đề mới giúp phân biệt được môn nên chọn."""
    c = repo_all.curriculum_courses(cur).dropna(subset=["elective_block"])
    so_chu_de = c.groupby("elective_block")["primary_topic"].nunique()
    assert (so_chu_de >= 1).all()
    assert (so_chu_de >= 2).sum() >= 1, f"{cur}: mọi khối tự chọn chỉ có một chủ đề"


def test_thang_diem_lien_tuc_va_khop_diem_dat(repo_all):
    g = repo_all._q("""SELECT s.code, s.pass_score, s.max_score, c.letter, c.min_score, c.max_score AS hi, c.is_pass
                       FROM grade_conversions c JOIN grading_schemes s ON s.id = c.grading_scheme_id""")
    for code, d in g.groupby("code"):
        d = d.sort_values("min_score")
        assert float(d["min_score"].iloc[0]) == 0 and float(d["hi"].iloc[-1]) == float(d["max_score"].iloc[0])
        assert ((d["min_score"].astype(float) >= float(d["pass_score"].iloc[0])) == d["is_pass"].astype(bool)).all(), code


@pytest.mark.parametrize("cur", CURRICULA)
def test_hoc_phan_cung_truong_voi_khung(repo_all, cur):
    r = repo_all._q("""SELECT DISTINCT cu.code, mu.code AS u1, cu2.code AS u2 FROM curriculum_courses cc
                       JOIN curricula cu ON cu.id = cc.curriculum_id JOIN majors m ON m.id = cu.major_id
                       JOIN universities mu ON mu.id = m.university_id JOIN courses c ON c.id = cc.course_id
                       JOIN universities cu2 ON cu2.id = c.university_id WHERE cu.code = :c""", c=cur)
    assert (r["u1"] == r["u2"]).all()

"""Tầng dữ liệu gói CTĐT của admin (ADMIN-1, #78; hợp đồng v2 mục 6.14–6.15) và công cụ nạp gói.

Chạy trên một database tạm chỉ có `data/seed`, như production. Mỗi test dùng mã khung riêng vì các thao tác của
kho tự commit.
"""
import copy
import json

import pytest
from conftest import SERVER, seed_curricula_count
from sqlalchemy import text

from src.data.curriculum_store import (
    CurriculumExists,
    CurriculumInvalid,
    CurriculumNotActive,
    CurriculumNotDraft,
    CurriculumNotFound,
    CurriculumStore,
    check_shape,
)
from src.data.db.build import scratch_build
from tools import build_db, import_curricula


@pytest.fixture(scope="module")
def engine():
    with scratch_build(["data/seed"], SERVER) as e:
        yield e


@pytest.fixture
def store(engine):
    return CurriculumStore(engine)


def make_package(code="HUS-9999901-2026", major="9999901", new_course="TST1001"):
    """Gói nhỏ hợp lệ: một học phần đã có (PHI1006, dùng chung) và một học phần mới."""
    return {
        "curriculum": {
            "curriculum_code": code, "major_code": major, "major_name": "Ngành thử", "faculty_code": "MIM",
            "name": "Chương trình chuẩn", "name_en": "Standard Program", "program_type": "standard",
            "effective_from_cohort": 2026, "total_credits": 6, "standard_semesters": 8, "max_credits_per_term": 40,
            "grading_scheme_code": "HUS_10",
            "source": {"code": f"QD_{code}", "title": f"Quyết định thử {code}", "document_number": "1/QĐ",
                       "issued_date": "2026-06-30"},
        },
        "blocks": [
            {"block_code": "I", "block_name": "Khối chung", "selection_rule": "container", "required_credits": 6,
             "counts_toward_total": True, "sort_order": 1},
            {"block_code": "I.1", "parent_block_code": "I", "block_name": "Bắt buộc", "selection_rule": "all",
             "required_credits": 6, "counts_toward_total": True, "sort_order": 2},
        ],
        "courses": [
            {"course_code": "PHI1006", "course_name": "Triết học Mác - Lênin", "credits": 3, "block_code": "I.1",
             "sort_no": 1, "recommended_semester": 1, "prerequisites": [], "topic_code": "chinh_tri_xa_hoi"},
            {"course_code": new_course, "course_name": "Học phần thử", "credits": 3, "block_code": "I.1",
             "sort_no": 2, "recommended_semester": 2, "prerequisites": [["PHI1006"]], "topic_code": "toan",
             "skills": ["thuat_toan"], "recommended_semester_source": "TEAM_ASSUMPTION"},
        ],
    }


def scalar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def paths(exc_info):
    return [e["path"] for e in exc_info.value.errors]


def test_them_khung_vao_draft_va_doc_lai_duoc_goi(store, engine):
    calls = []
    store.after_write = lambda: calls.append(1)
    package = make_package()
    assert store.add(package) == {"curriculum_code": "HUS-9999901-2026", "status": "draft"}
    assert calls == [1]
    listed = {c["curriculum_code"]: c for c in store.list_curricula()}
    assert listed["HUS-9999901-2026"] == {"curriculum_code": "HUS-9999901-2026", "name": "Chương trình chuẩn",
                                          "major_code": "9999901", "total_credits": 6, "status": "draft",
                                          "student_count": 0}
    back = store.package("HUS-9999901-2026")
    assert back["courses"][1]["prerequisites"] == [["PHI1006"]]
    assert back["courses"][1]["skills"] == ["thuat_toan"]
    assert back["blocks"][1]["parent_block_code"] == "I"
    assert back["curriculum"]["faculty_code"] == "MIM" and back["curriculum"]["source"]["issued_date"] == "2026-06-30"
    # Gói đọc lại phải đúng là gói đã nạp, trừ các trường mặc định database tự điền.
    for key in ("curriculum_code", "major_code", "total_credits", "grading_scheme_code"):
        assert back["curriculum"][key] == package["curriculum"][key]
    assert scalar(engine, "SELECT required_course_id IS NOT NULL FROM prerequisites p "
                          "JOIN curriculum_courses cc ON cc.id = p.curriculum_course_id "
                          "JOIN curricula cu ON cu.id = cc.curriculum_id WHERE cu.code = 'HUS-9999901-2026'")


def test_ma_khung_da_co(store):
    with pytest.raises(CurriculumExists):
        store.add(make_package("HUS-7460108-2022"))


def test_goi_sai_luat_khong_ghi_gi(store, engine):
    package = make_package("HUS-9999902-2026", "9999902", "TST1002")
    package["curriculum"]["total_credits"] = 7
    before = scalar(engine, "SELECT count(*) FROM curricula")
    with pytest.raises(CurriculumInvalid) as exc:
        store.add(package)
    assert "curriculum.total_credits" in paths(exc)
    assert scalar(engine, "SELECT count(*) FROM curricula") == before
    assert scalar(engine, "SELECT count(*) FROM courses WHERE code = 'TST1002'") == 0
    assert scalar(engine, "SELECT count(*) FROM majors WHERE code = '9999902'") == 0


def test_hoc_phan_dung_chung_phai_trung_ten_va_tin_chi(store):
    package = make_package("HUS-9999903-2026", "9999903", "TST1003")
    package["courses"][0]["course_name"] = "Triết học"
    with pytest.raises(CurriculumInvalid) as exc:
        store.add(package)
    assert "courses[0]" in paths(exc)


def test_ma_tham_chieu_phai_co(store):
    package = make_package("HUS-9999904-2026", "9999904", "TST1004")
    package["curriculum"]["grading_scheme_code"] = "XYZ"
    package["courses"][1].update(topic_code="xyz", skills=["thuat_toan", "xyz"], recommended_semester_source="NOPE")
    with pytest.raises(CurriculumInvalid) as exc:
        store.add(package)
    assert {"curriculum.grading_scheme_code", "courses[1].topic_code", "courses[1].skills[1]",
            "courses[1].recommended_semester_source"} <= set(paths(exc))


def test_nganh_da_co_phai_cung_khoa(store, engine):
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO faculties (university_id, code, name) "
                          "SELECT id, 'TSTF', 'Khoa thử' FROM universities WHERE code = 'HUS'"))
    package = make_package("HUS-7460108-2026", "7460108", "TST1005")
    package["curriculum"]["faculty_code"] = "TSTF"
    with pytest.raises(CurriculumInvalid) as exc:
        store.add(package)
    assert "curriculum.faculty_code" in paths(exc)


def test_hinh_dang_goi():
    package = make_package()
    package["status"] = "active"
    package["curriculum"]["total_credits"] = "6"
    package["curriculum"]["source"]["issued_date"] = "30/06/2026"
    del package["blocks"][0]["block_name"]
    package["courses"][0]["prerequisites"] = ["PHI1002"]
    assert {e["path"] for e in check_shape(package)} == {
        "status", "curriculum.total_credits", "curriculum.source.issued_date", "blocks[0].block_name",
        "courses[0].prerequisites[0]"}
    assert check_shape(make_package()) == []


def test_ma_trung_va_vong_khoi_bi_tu_choi_truoc_khi_ghi(store):
    package = make_package("HUS-9999905-2026", "9999905", "TST1005")
    package["courses"].append(dict(package["courses"][1]))
    package["courses"][1].update(prerequisites=[["PHI1006", "PHI1006"]], skills=["thuat_toan", "thuat_toan"])
    package["blocks"][0]["parent_block_code"] = "I.1"
    expected = {"courses[2].course_code", "courses[1].prerequisites[0][1]", "courses[1].skills[1]",
                "blocks[0].parent_block_code", "blocks[1].parent_block_code"}
    assert check_shape(package) == []  # các luật này nằm ở RULES-10 và _validate, báo cùng mọi lỗi khác
    with pytest.raises(CurriculumInvalid) as exc:
        store.add(package)
    assert expected <= set(paths(exc))


def test_thay_khung_draft_sua_duoc_hoc_phan_moi_cua_no(store, engine):
    code = "HUS-9999906-2026"
    store.add(make_package(code, "9999906", "TST1006"))
    package = make_package(code, "9999906", "TST1006")
    package["courses"][1].update(course_name="Học phần thử (sửa)", credits=4)
    package["blocks"][0]["required_credits"] = package["blocks"][1]["required_credits"] = 7
    package["curriculum"]["total_credits"] = 7
    assert store.replace(code, package) == {"curriculum_code": code, "status": "draft"}
    assert scalar(engine, "SELECT name || '/' || credits FROM courses WHERE code = 'TST1006'") == "Học phần thử (sửa)/4"
    assert scalar(engine, "SELECT count(*) FROM curricula WHERE code = :c", c=code) == 1
    assert store.package(code)["curriculum"]["total_credits"] == 7


def test_thay_khung_khong_hop_le(store):
    with pytest.raises(CurriculumNotFound):
        store.replace("HUS-0000000-2026", make_package("HUS-0000000-2026"))
    with pytest.raises(CurriculumNotDraft):
        store.replace("HUS-7460108-2022", make_package("HUS-7460108-2022"))
    with pytest.raises(CurriculumInvalid) as exc:
        store.replace("HUS-9999901-2026", make_package("HUS-9999999-2026"))
    assert paths(exc) == ["curriculum.curriculum_code"]


def test_kich_hoat_va_ngung(store):
    code = "HUS-9999907-2026"
    store.add(make_package(code, "9999907", "TST1007"))
    with pytest.raises(CurriculumNotActive):
        store.retire(code)
    assert store.activate(code) == {"curriculum_code": code, "status": "active"}
    with pytest.raises(CurriculumNotDraft):
        store.activate(code)
    with pytest.raises(CurriculumNotDraft):
        store.replace(code, make_package(code, "9999907", "TST1007"))
    assert store.retire(code) == {"curriculum_code": code, "status": "retired"}
    with pytest.raises(CurriculumNotActive) as exc:
        store.retire(code)
    assert exc.value.status == "retired"
    with pytest.raises(CurriculumNotFound):
        store.activate("HUS-0000000-2026")


def test_kich_hoat_kiem_lai_goi(store, engine):
    code = "HUS-9999908-2026"
    store.add(make_package(code, "9999908", "TST1008"))
    with engine.begin() as conn:     # dữ liệu bị sửa ngoài kho sau khi nạp: tổng tín chỉ lệch
        conn.execute(text("UPDATE curricula SET total_credits = 99 WHERE code = :c"), {"c": code})
    with pytest.raises(CurriculumInvalid) as exc:
        store.activate(code)
    assert "curriculum.total_credits" in paths(exc)
    assert scalar(engine, "SELECT status FROM curricula WHERE code = :c", c=code) == "draft"


def test_dem_sinh_vien_dang_chon_khung(store, engine):
    with engine.begin() as conn:
        uid = conn.execute(text("INSERT INTO users (email, password_hash) VALUES ('sv.dem@hus.edu.vn', 'x') "
                                "RETURNING id")).scalar()
        conn.execute(text("INSERT INTO student_profiles (user_id, university_code, curriculum_code) "
                          "VALUES (:u, 'HUS', 'HUS-7460108-2022')"), {"u": uid})
    counts = {c["curriculum_code"]: c["student_count"] for c in store.list_curricula()}
    assert counts["HUS-7460108-2022"] == 1
    assert counts["HUS-7480113QTD-2022"] == 0


def _url(engine):
    return engine.url.render_as_string(hide_password=False)


def test_cong_cu_nap_goi(engine, tmp_path, capsys):
    package = make_package("HUS-9999909-2026", "9999909", "TST1009")
    package["status"] = "active"                          # file gói trong repo có status: bị bỏ qua
    path = tmp_path / "goi.json"
    path.write_text(json.dumps(package, ensure_ascii=False), encoding="utf-8")
    assert import_curricula.main([str(path), "--url", _url(engine)]) == 0
    assert "HUS-9999909-2026 (draft)" in capsys.readouterr().out
    assert scalar(engine, "SELECT status FROM curricula WHERE code = 'HUS-9999909-2026'") == "draft"

    bad = copy.deepcopy(package)
    bad["curriculum"]["curriculum_code"] = "HUS-9999910-2026"
    bad["curriculum"]["total_credits"] = 1
    path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    assert import_curricula.main([str(path), "--url", _url(engine)]) == 1
    assert "curriculum.total_credits" in capsys.readouterr().err
    assert scalar(engine, "SELECT count(*) FROM curricula WHERE code = 'HUS-9999910-2026'") == 0


def test_xuat_khung_ra_file_goi(store, engine, tmp_path):
    code = "HUS-9999911-2026"
    store.add(make_package(code, "9999911", "TST1011"))
    path = tmp_path / "xuat.json"
    assert import_curricula.main(["--export", code, str(path), "--url", _url(engine)]) == 0
    exported = json.loads(path.read_text(encoding="utf-8"))
    assert exported.pop("status") == "draft"
    assert exported == store.package(code)
    assert import_curricula.main(["--export", "HUS-0000000-2026", str(path), "--url", _url(engine)]) == 1


# Test cuối của file: nạp lại data/seed xóa mọi khung các test trên đã thêm.
def test_nap_lai_production_khong_lang_le_xoa_khung_admin(store, engine, capsys):
    """`build_db --production --reload-reference` thay dữ liệu tham chiếu bằng data/seed: khung admin nạp thêm và
    trạng thái admin đã đổi sẽ mất, nên lệnh từ chối nếu không có `--discard-admin-changes`."""
    url, code = _url(engine), "HUS-9999912-2026"
    store.add(make_package(code, "9999912", "TST1012"))
    with engine.begin() as conn:      # admin ngừng một khung của data/seed
        conn.execute(text("UPDATE curricula SET status = 'retired' WHERE code = 'HUS-7460108-2022'"))
    drift = "\n".join(build_db.reference_drift(engine, ["data/seed"]))
    assert f"{code} (draft, 0 tài khoản đang chọn): không có trong CSV, sẽ bị xóa" in drift
    assert "đang chọn): đang retired, sẽ thành active" in drift and "HUS-7460108-2022 (" in drift
    assert "HUS-7480113QTD-2022" not in drift

    assert build_db._production(url, reload=True) == ({}, 1)
    err = capsys.readouterr().err
    assert code in err and "--discard-admin-changes" in err
    assert scalar(engine, "SELECT count(*) FROM curricula WHERE code = :c", c=code) == 1

    profiles = scalar(engine, "SELECT count(*) FROM student_profiles")
    counts, exit_code = build_db._production(url, reload=True, discard_admin_changes=True)
    assert exit_code == 0 and counts["curricula"] == seed_curricula_count()
    assert build_db.reference_drift(engine, ["data/seed"]) == []
    assert scalar(engine, "SELECT count(*) FROM student_profiles") == profiles      # dữ liệu người dùng còn nguyên

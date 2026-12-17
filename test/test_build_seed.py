"""Gói CTĐT trong data/curricula sinh ra đúng các CSV của data/seed (DATA-7, #78). Không cần database."""
import json
import shutil
from pathlib import Path

import pytest

from tools import build_seed
from tools.build_seed import PackageError, build

ROOT = Path(__file__).resolve().parents[1]
CODE = "HUS-7460108-2022"


@pytest.fixture
def repo(tmp_path):
    """Bản sao data/curricula và data/seed để test sửa thoải mái."""
    shutil.copytree(ROOT / "data" / "curricula", tmp_path / "curricula")
    shutil.copytree(ROOT / "data" / "seed", tmp_path / "seed")
    return tmp_path


def run(repo, write=True):
    return build(repo / "curricula", repo / "seed", write=write)


def edit(repo, code, change):
    path = repo / "curricula" / "HUS" / f"{code}.json"
    package = json.loads(path.read_text(encoding="utf-8"))
    change(package)
    path.write_text(json.dumps(package, ensure_ascii=False), encoding="utf-8", newline="\n")


def errors_of(repo):
    with pytest.raises(PackageError) as exc:
        run(repo)
    return exc.value.errors


def test_goi_trong_repo_sinh_dung_csv_da_commit():
    assert build(ROOT / "data" / "curricula", ROOT / "data" / "seed", write=False) == []


def test_chay_lai_ra_y_het(repo):
    for name in ("courses", "curricula", "prerequisites"):
        (repo / "seed" / f"{name}.csv").write_text("hỏng\n", encoding="utf-8")
    assert {p.name for p in run(repo)} == {"courses.csv", "curricula.csv", "prerequisites.csv"}
    first = {p.name: p.read_bytes() for p in (repo / "seed").glob("*.csv")}
    assert run(repo) == []
    assert {p.name: p.read_bytes() for p in (repo / "seed").glob("*.csv")} == first


@pytest.mark.parametrize("status", ["draft", "retired"])
def test_doi_goi_thi_doi_csv(repo, status):
    edit(repo, CODE, lambda p: p.update(status=status))
    assert [p.name for p in run(repo)] == ["curricula.csv"]
    lines = (repo / "seed" / "curricula.csv").read_text(encoding="utf-8-sig").splitlines()
    [line] = [line for line in lines if line.startswith(f"{CODE},")]
    assert line.endswith(f",{status}")


def test_kiem_tra_khong_ghi(repo):
    edit(repo, CODE, lambda p: p.update(status="draft"))
    before = (repo / "seed" / "curricula.csv").read_bytes()
    assert [p.name for p in run(repo, write=False)] == ["curricula.csv"]
    assert (repo / "seed" / "curricula.csv").read_bytes() == before


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda p: p.update(status="active2"), "status: phải là một trong"),
        (lambda p: p["curriculum"].pop("faculty_code"), "curriculum.faculty_code: thiếu"),
        (lambda p: p["curriculum"].update(total_credits="127"), "curriculum.total_credits: phải là int"),
        (lambda p: p["curriculum"].update(total_credits=True), "curriculum.total_credits: phải là int"),
        (lambda p: p["blocks"][0].update(extra=1), "blocks[0].extra: trường lạ"),
        (lambda p: p["blocks"][0].update(selection_rule="some"), "blocks[0].selection_rule: phải là một trong"),
        (lambda p: p["courses"][0].update(prerequisites=["MAT2400"]), "courses[0].prerequisites[0]: phải là danh sách"),
        (lambda p: p["curriculum"].update(curriculum_code="HUS-X"), "phải trùng tên file"),
        (lambda p: p["curriculum"].update(faculty_code="XYZ"), "khoa XYZ không có trong faculties.csv"),
        (lambda p: p["curriculum"].update(grading_scheme_code="X"), "không có thang điểm X"),
        (lambda p: p["courses"][0].update(topic_code="xyz"), "chủ đề xyz không có trong topics.csv"),
        (lambda p: p["courses"][0].update(skills=["xyz"]), "kỹ năng xyz không có trong skills.csv"),
        (lambda p: p["courses"][0].update(recommended_semester_source="X"), "không có văn bản X"),
        (lambda p: p["courses"].append(dict(p["courses"][0])), "lặp trong gói"),
    ],
)
def test_goi_sai_thi_khong_ghi_gi(repo, change, message):
    before = {p.name: p.read_bytes() for p in (repo / "seed").glob("*.csv")}
    edit(repo, CODE, change)
    errors = errors_of(repo)
    assert any(message in e for e in errors), errors
    assert {p.name: p.read_bytes() for p in (repo / "seed").glob("*.csv")} == before


def test_hoc_phan_dung_chung_phai_khai_bao_giong_nhau(repo):
    # PHI1006 có ở cả hai khung.
    edit(repo, CODE, lambda p: next(c for c in p["courses"] if c["course_code"] == "PHI1006").update(credits=4))
    assert any("học phần PHI1006 khác" in e and "credits" in e for e in errors_of(repo))


def test_nganh_dung_chung_phai_khai_bao_giong_nhau(repo):
    def same_major(p):
        p["curriculum"].update(major_code="7480113QTD", major_name="Tên khác")
    edit(repo, CODE, same_major)
    assert any("ngành 7480113QTD khai báo khác" in e for e in errors_of(repo))


def test_file_phai_co_trong_index(repo):
    shutil.copy(repo / "curricula" / "HUS" / f"{CODE}.json", repo / "curricula" / "HUS" / "HUS-X-2026.json")
    assert any("chưa có trong index.json" in e for e in errors_of(repo))
    index_path = repo / "curricula" / "HUS" / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index["curricula"].append("HUS-Y-2026")
    index_path.write_text(json.dumps(index), encoding="utf-8")
    assert any("không có file HUS-Y-2026.json" in e for e in errors_of(repo))


def test_luat_rules_10_duoc_goi(repo, monkeypatch):
    calls = []

    def fake(package, existing, faculties):
        calls.append((package["curriculum"]["curriculum_code"], set(existing), set(faculties)))
        return [{"path": "blocks[0].required_credits", "message": "sai"}]

    monkeypatch.setattr(build_seed, "validate_curriculum_package", fake)
    errors = errors_of(repo)
    assert any(e.endswith("blocks[0].required_credits: sai") for e in errors)
    index = json.loads((repo / "curricula" / "HUS" / "index.json").read_text(encoding="utf-8"))
    assert [c[0] for c in calls] == index["curricula"] and calls[0][0] == CODE
    assert "MIM" in calls[0][2]
    # Khung thứ hai thấy học phần khung đầu đã khai báo (dùng chung) là học phần đã có.
    assert "PHI1006" in calls[1][1] and "PHI1006" not in calls[0][1]

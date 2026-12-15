"""Kiểm thử API-9 theo hợp đồng v1 1.2.0: ẩn khung `draft`, thêm khoa và `program_type` từ dữ liệu."""
from __future__ import annotations

import copy
import csv
import json
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.api.app import create_app
from src.api.deps import get_repo
from src.data.curriculum_store import CurriculumStore
from src.data.db.build import scratch_build
from src.data.repository import Repository

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEED_DIR = PROJECT_ROOT / "data" / "seed"
PACKAGES_HUS_DIR = PROJECT_ROOT / "data" / "curricula" / "HUS"
BASE_CURRICULUM = "HUS-7480113QTD-2022"


def _make_package_variant(
    store: CurriculumStore,
    *,
    curriculum_code: str,
    major_code: str,
    major_name: str,
    source_code: str,
    program_type: str = "standard",
) -> dict:
    pkg = copy.deepcopy(store.package(BASE_CURRICULUM))
    pkg["curriculum"]["curriculum_code"] = curriculum_code
    pkg["curriculum"]["major_code"] = major_code
    pkg["curriculum"]["major_name"] = major_name
    pkg["curriculum"]["faculty_code"] = "MIM"
    pkg["curriculum"]["program_type"] = program_type
    pkg["curriculum"]["source"]["code"] = source_code
    return pkg


def test_draft_curricula_hidden_across_all_v1_endpoints_while_active_and_retired_visible():
    """Khung `draft` không hiện ở `/v1/meta`, `/v1/.../curricula` và trả 404 ở mọi đường dẫn v1; `retired` vẫn đọc được."""
    with scratch_build(["data/seed"]) as engine:
        repo = Repository(engine=engine)
        try:
            store = CurriculumStore(engine, after_write=repo.clear_cache)

            draft_code = "HUS-9998801-2026"
            retired_code = "HUS-9998802-2026"
            store.add(
                _make_package_variant(
                    store,
                    curriculum_code=draft_code,
                    major_code="9998801",
                    major_name="Ngành Nháp API9",
                    source_code="SRC_DRAFT_API9",
                )
            )
            store.add(
                _make_package_variant(
                    store,
                    curriculum_code=retired_code,
                    major_code="9998802",
                    major_name="Ngành Ngừng Tuyển API9",
                    source_code="SRC_RET_API9",
                )
            )
            store.activate(retired_code)
            store.retire(retired_code)

            # Khẳng định hai khung mới thật sự nằm trong Repository.curricula() sau khi clear_cache
            all_rows = repo.curricula().set_index("curriculum_code")
            assert draft_code in all_rows.index and all_rows.loc[draft_code, "status"] == "draft"
            assert retired_code in all_rows.index and all_rows.loc[retired_code, "status"] == "retired"

            app = create_app()
            app.dependency_overrides[get_repo] = lambda: repo
            with TestClient(app, raise_server_exceptions=False) as client:
                meta = client.get("/v1/meta")
                assert meta.status_code == 200
                meta_codes = meta.json()["curriculum_codes"]
                assert draft_code not in meta_codes
                assert retired_code in meta_codes
                assert meta_codes == sorted(meta_codes)

                cur_list = client.get("/v1/universities/HUS/curricula")
                assert cur_list.status_code == 200
                list_codes = [item["curriculum_code"] for item in cur_list.json()]
                assert draft_code not in list_codes
                assert retired_code in list_codes

                # Khung retired đọc chi tiết bình thường
                assert client.get(f"/v1/universities/HUS/curricula/{retired_code}").status_code == 200

                # Mọi đường dẫn v1 chứa mã draft trả 404 curriculum_not_found y như mã không tồn tại
                v1_calls = [
                    ("GET", "/v1/universities/HUS/curricula/{code}", None),
                    ("GET", "/v1/universities/HUS/curricula/{code}/courses", None),
                    ("GET", "/v1/universities/HUS/curricula/{code}/prerequisite-graph", None),
                    (
                        "POST",
                        "/v1/universities/HUS/curricula/{code}/transcript",
                        {"semesters_completed": 0, "results": []},
                    ),
                    (
                        "POST",
                        "/v1/universities/HUS/curricula/{code}/recommendations",
                        {"semesters_completed": 0, "results": []},
                    ),
                    (
                        "POST",
                        "/v1/universities/HUS/curricula/{code}/plan-check",
                        {"semesters_completed": 0, "results": [], "course_codes": []},
                    ),
                ]
                for method, template, payload in v1_calls:
                    r_draft = (
                        client.request(method, template.format(code=draft_code), json=payload)
                        if payload is not None
                        else client.request(method, template.format(code=draft_code))
                    )
                    r_missing = (
                        client.request(method, template.format(code="NO-SUCH-CODE"), json=payload)
                        if payload is not None
                        else client.request(method, template.format(code="NO-SUCH-CODE"))
                    )
                    assert r_draft.status_code == 404, f"{method} {template}: {r_draft.text}"
                    assert r_draft.json()["error"]["code"] == "curriculum_not_found"
                    assert r_missing.status_code == 404
                    assert r_missing.json()["error"]["code"] == "curriculum_not_found"
                    assert set(r_draft.json()["error"]["details"]) == set(r_missing.json()["error"]["details"])
        finally:
            repo.engine.dispose()


def test_curricula_list_and_detail_return_faculty_and_program_type_from_seed_files(repo):
    """`faculty_code`, `faculty_name` và `program_type` khớp với dữ liệu gốc trong `data/seed` và `data/curricula/HUS/`."""
    with (SEED_DIR / "faculties.csv").open(encoding="utf-8-sig", newline="") as f:
        faculties = {
            (r["university_code"], r["code"]): r["name"]
            for r in csv.DictReader(f)
        }
    with (SEED_DIR / "majors.csv").open(encoding="utf-8-sig", newline="") as f:
        majors = {
            (r["university_code"], r["code"]): r["faculty_code"]
            for r in csv.DictReader(f)
        }
    index = json.loads((PACKAGES_HUS_DIR / "index.json").read_text(encoding="utf-8"))
    packages = {}
    for code in index["curricula"]:
        pkg = json.loads((PACKAGES_HUS_DIR / f"{code}.json").read_text(encoding="utf-8"))
        if pkg.get("status", "active") != "draft":
            packages[pkg["curriculum"]["curriculum_code"]] = pkg["curriculum"]

    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo
    with TestClient(app, raise_server_exceptions=False) as client:
        r_list = client.get("/v1/universities/HUS/curricula")
        assert r_list.status_code == 200
        items = r_list.json()
        assert len(items) == len(packages)

        for item in items:
            code = item["curriculum_code"]
            expected_cur = packages[code]
            expected_fac_code = majors[("HUS", expected_cur["major_code"])]
            expected_fac_name = faculties[("HUS", expected_fac_code)]
            assert item["program_type"] == expected_cur["program_type"]
            assert item["faculty_code"] == expected_fac_code
            assert item["faculty_name"] == expected_fac_name

            r_detail = client.get(f"/v1/universities/HUS/curricula/{code}")
            assert r_detail.status_code == 200
            detail = r_detail.json()
            assert detail["program_type"] == expected_cur["program_type"]
            assert "faculty_code" not in detail
            assert "faculty_name" not in detail


def test_demo_curricula_return_faculty_and_program_type_from_demo_seed(repo_all):
    """Khung DEMO lấy `faculty_code`, `faculty_name` và `program_type` đúng từ `test/fixtures/seed_demo/`."""
    demo_dir = PROJECT_ROOT / "test" / "fixtures" / "seed_demo"
    with (demo_dir / "faculties.csv").open(encoding="utf-8-sig", newline="") as f:
        faculties = {r["code"]: r["name"] for r in csv.DictReader(f)}
    with (demo_dir / "majors.csv").open(encoding="utf-8-sig", newline="") as f:
        majors = {r["code"]: r["faculty_code"] for r in csv.DictReader(f)}
    with (demo_dir / "curricula.csv").open(encoding="utf-8-sig", newline="") as f:
        curricula = {r["code"]: r for r in csv.DictReader(f)}

    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo_all
    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.get("/v1/universities/DEMO/curricula")
        assert r.status_code == 200
        for item in r.json():
            row = curricula[item["curriculum_code"]]
            fac_code = majors[row["major_code"]]
            assert item["program_type"] == row["program_type"]
            assert item["faculty_code"] == fac_code
            assert item["faculty_name"] == faculties[fac_code]


def test_non_standard_program_type_from_data_in_list_and_detail():
    """Khung có `program_type != 'standard'` (ví dụ `high_quality`) phải hiển thị đúng ở cả list và detail."""
    with scratch_build(["data/seed"]) as engine:
        repo = Repository(engine=engine)
        try:
            store = CurriculumStore(engine, after_write=repo.clear_cache)
            hq_code = "HUS-9998803-2026"
            store.add(
                _make_package_variant(
                    store,
                    curriculum_code=hq_code,
                    major_code="9998803",
                    major_name="Ngành Chất Lượng Cao API9",
                    source_code="SRC_HQ_API9",
                    program_type="high_quality",
                )
            )
            store.activate(hq_code)

            app = create_app()
            app.dependency_overrides[get_repo] = lambda: repo
            with TestClient(app, raise_server_exceptions=False) as client:
                r_list = client.get("/v1/universities/HUS/curricula")
                assert r_list.status_code == 200
                by_code = {item["curriculum_code"]: item for item in r_list.json()}
                assert by_code[hq_code]["program_type"] == "high_quality"

                r_detail = client.get(f"/v1/universities/HUS/curricula/{hq_code}")
                assert r_detail.status_code == 200
                detail = r_detail.json()
                assert detail["program_type"] == "high_quality"
                assert "faculty_code" not in detail
                assert "faculty_name" not in detail
        finally:
            repo.engine.dispose()


def test_major_without_faculty_omits_faculty_fields_cleanly():
    """Ngành không có khoa (`majors.faculty_id IS NULL`) phải vắng mặt `faculty_code`/`faculty_name` trong JSON."""
    with scratch_build(["data/seed"]) as engine:
        repo = Repository(engine=engine)
        try:
            with engine.begin() as conn:
                conn.execute(text("UPDATE majors SET faculty_id = NULL WHERE code = '7460108'"))
            repo.clear_cache()

            cur_df = repo.curricula().set_index("curriculum_code")
            assert pd.isna(cur_df.loc["HUS-7460108-2022", "faculty_code"])
            assert pd.isna(cur_df.loc["HUS-7460108-2022", "faculty_name"])

            app = create_app()
            app.dependency_overrides[get_repo] = lambda: repo
            with TestClient(app, raise_server_exceptions=False) as client:
                r = client.get("/v1/universities/HUS/curricula")
                assert r.status_code == 200
                by_code = {item["curriculum_code"]: item for item in r.json()}

                no_fac = by_code["HUS-7460108-2022"]
                assert "faculty_code" not in no_fac
                assert "faculty_name" not in no_fac

                with_fac = by_code["HUS-7480113QTD-2022"]
                assert "faculty_code" in with_fac and with_fac["faculty_code"] != "nan"
                assert "faculty_name" in with_fac and with_fac["faculty_name"] != "nan"
                assert '"nan"' not in r.text
        finally:
            repo.engine.dispose()


def test_openapi_curriculum_schemas_separate_summary_and_detail():
    """OpenAPI giữ nguyên tên `CurriculumSummaryOut` và `CurriculumDetailOut`, chỉ summary có trường khoa."""
    spec = create_app().openapi()
    schemas = spec["components"]["schemas"]
    summary_props = schemas["CurriculumSummaryOut"]["properties"]
    detail_props = schemas["CurriculumDetailOut"]["properties"]
    assert {"faculty_code", "faculty_name"} <= set(summary_props)
    assert "faculty_code" not in detail_props
    assert "faculty_name" not in detail_props

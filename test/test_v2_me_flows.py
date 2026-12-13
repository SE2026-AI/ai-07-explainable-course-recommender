"""Kiểm thử toàn diện các luồng `/v2/me/*` và bất biến mục 7 (API-7b)."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.deps import get_repo
from src.api.serialization import drop_inapplicable_nulls
from src.data.curriculum_store import CurriculumStore
from src.data.db.build import scratch_build
from src.data.repository import Repository

FIXTURES = sorted(Path("test/fixtures/transcripts").glob("*.json"))
CURRICULUM_HUS = "HUS-7480113QTD-2022"
CURRICULUM_HUS_ALT = "HUS-7460108-2022"


@pytest.fixture(scope="module")
def flows_repo():
    with scratch_build(["data/seed"]) as engine:
        yield Repository(engine=engine)


@pytest.fixture()
def flows_app(flows_repo):
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: flows_repo
    return app


def _client(app, ip: str = "198.51.100.90") -> TestClient:
    return TestClient(app, base_url="https://testserver", client=(ip, 50000), raise_server_exceptions=False)


def _register_client(app, prefix: str = "flow", ip: str | None = None) -> TestClient:
    c = _client(app, ip=ip or f"198.51.{uuid4().bytes[0] % 200 + 1}.{uuid4().bytes[1] % 200 + 1}")
    email = f"{prefix}.{uuid4().hex[:8]}@hus.edu.vn"
    r = c.post("/v2/auth/register", json={"email": email, "password": "mat-khau-du-dai"})
    assert r.status_code == 201, r.text
    return c


def _load_fixture(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------
# 1. Bất biến mục 7: 4 bảng điểm mẫu khớp /v1 qua HTTP
# ---------------------------------------------------------------------


@pytest.mark.parametrize("fixture_path", FIXTURES, ids=lambda path: path.stem)
def test_v2_me_progress_and_recommendations_match_v1_on_four_fixtures(flows_app, fixture_path: Path):
    """Với 4 bảng điểm mẫu: `/v2/me/progress` trùng §6.10 v1 (trừ graduation_conditions) và gợi ý trùng §6.11."""
    fixture = _load_fixture(fixture_path)
    req = fixture["request"]
    cur = fixture["curriculum_code"]
    uni = fixture["university_code"]
    transcript_body = {
        "semesters_completed": req["semesters_completed"],
        "results": req["results"],
    }

    client = _register_client(flows_app, prefix=f"par_{fixture_path.stem}")
    assert client.put("/v2/me/profile", json={"curriculum_code": cur, "cohort_year": 2024}).status_code == 200
    assert client.put("/v2/me/transcript", json=transcript_body).status_code == 200

    # --- Progress ---
    r_v2_prog = client.get("/v2/me/progress")
    r_v1_prog = client.post(f"/v1/universities/{uni}/curricula/{cur}/transcript", json=transcript_body)
    assert r_v2_prog.status_code == 200, r_v2_prog.text
    assert r_v1_prog.status_code == 200, r_v1_prog.text

    v2_prog = r_v2_prog.json()
    v1_prog = r_v1_prog.json()
    grad_conditions = v2_prog.pop("graduation_conditions")
    assert v2_prog == v1_prog
    assert [c["block_code"] for c in grad_conditions] == sorted(c["block_code"] for c in grad_conditions)
    assert grad_conditions  # Các khung HUS đều có khối I.3 không tính tổng tín chỉ

    # --- Recommendations (tường minh min/max từ fixture) ---
    rec_opts = {"min_credits": req["min_credits"], "max_credits": req["max_credits"]}
    r_v2_rec = client.post("/v2/me/recommendations", json=rec_opts)
    r_v1_rec = client.post(
        f"/v1/universities/{uni}/curricula/{cur}/recommendations",
        json={**transcript_body, **rec_opts},
    )
    assert r_v2_rec.status_code == 200, r_v2_rec.text
    assert r_v1_rec.status_code == 200, r_v1_rec.text
    assert r_v2_rec.json() == r_v1_rec.json()

    # --- Recommendations với body rỗng `{}` (dùng mặc định như v1 khi bỏ min/max) ---
    r_v2_default = client.post("/v2/me/recommendations", json={})
    r_v1_default = client.post(f"/v1/universities/{uni}/curricula/{cur}/recommendations", json=transcript_body)
    assert r_v2_default.status_code == 200, r_v2_default.text
    assert r_v2_default.json() == r_v1_default.json()


@pytest.mark.parametrize("fixture_path", FIXTURES, ids=lambda path: path.stem)
def test_v2_me_put_and_get_plan_check_match_v1_on_four_fixtures(flows_app, fixture_path: Path):
    """`PUT /v2/me/plans/{semester}` và `GET /v2/me/plans/{semester}` trả `check` khớp §6.12 v1."""
    fixture = _load_fixture(fixture_path)
    req = fixture["request"]
    cur = fixture["curriculum_code"]
    uni = fixture["university_code"]
    planned = list(fixture["expected"]["recommendations"]["items"])
    next_sem = int(req["semesters_completed"]) + 1
    transcript_body = {"semesters_completed": req["semesters_completed"], "results": req["results"]}

    client = _register_client(flows_app, prefix=f"planpar_{fixture_path.stem}")
    assert client.put("/v2/me/profile", json={"curriculum_code": cur}).status_code == 200
    assert client.put("/v2/me/transcript", json=transcript_body).status_code == 200

    # Ca không đặt min/max: lưu null trong plan nhưng check trùng v1 mặc định
    r_put_null = client.put(f"/v2/me/plans/{next_sem}", json={"course_codes": planned})
    assert r_put_null.status_code == 200, r_put_null.text
    put_null = r_put_null.json()
    assert put_null["min_credits"] is None and put_null["max_credits"] is None

    r_get_null = client.get(f"/v2/me/plans/{next_sem}")
    assert r_get_null.status_code == 200
    assert r_get_null.json() == put_null

    r_v1_null = client.post(
        f"/v1/universities/{uni}/curricula/{cur}/plan-check",
        json={**transcript_body, "course_codes": planned},
    )
    assert r_v1_null.status_code == 200
    v1_null = r_v1_null.json()
    assert put_null["check"] == {
        k: v1_null[k] for k in ("total_credits", "max_credits_per_term", "valid", "violations", "warnings")
    }

    # Ca đặt min/max tường minh
    r_put_exp = client.put(
        f"/v2/me/plans/{next_sem}",
        json={
            "course_codes": planned,
            "min_credits": req["min_credits"],
            "max_credits": req["max_credits"],
            "version": 1,
        },
    )
    assert r_put_exp.status_code == 200, r_put_exp.text
    put_exp = r_put_exp.json()
    assert put_exp["version"] == 2
    assert put_exp["min_credits"] == req["min_credits"]
    assert put_exp["max_credits"] == req["max_credits"]

    r_v1_exp = client.post(
        f"/v1/universities/{uni}/curricula/{cur}/plan-check",
        json={
            **transcript_body,
            "course_codes": planned,
            "min_credits": req["min_credits"],
            "max_credits": req["max_credits"],
        },
    )
    v1_exp = r_v1_exp.json()
    assert put_exp["check"] == {
        k: v1_exp[k] for k in ("total_credits", "max_credits_per_term", "valid", "violations", "warnings")
    }


def test_graduation_conditions_reflect_passed_and_exempted_hus1012(flows_app):
    """`graduation_conditions` trong `/v2/me/progress` đánh dấu `met=True` khi đạt bằng điểm hoặc được miễn."""
    c1 = _register_client(flows_app, prefix="grad_score")
    assert c1.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS}).status_code == 200
    assert c1.put(
        "/v2/me/transcript",
        json={"semesters_completed": 1, "results": [{"course_code": "HUS1012", "semester": 1, "score": 6.5}]},
    ).status_code == 200
    cond1 = c1.get("/v2/me/progress").json()["graduation_conditions"]
    assert len(cond1) == 1
    assert cond1[0]["block_code"] == "I.3"
    assert cond1[0]["met"] is True
    assert cond1[0]["missing_courses"] == []
    assert "Đã hoàn thành điều kiện tốt nghiệp" in cond1[0]["text"]

    c2 = _register_client(flows_app, prefix="grad_ex")
    assert c2.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS}).status_code == 200
    assert c2.put(
        "/v2/me/transcript",
        json={"semesters_completed": 1, "results": [{"course_code": "HUS1012", "semester": 1, "exempted": True}]},
    ).status_code == 200
    cond2 = c2.get("/v2/me/progress").json()["graduation_conditions"]
    assert cond2 == cond1


# ---------------------------------------------------------------------
# 2. PUT /v2/me/profile: 404, 409, đổi khung xóa kế hoạch, giữ semesters_completed
# ---------------------------------------------------------------------


def test_profile_not_found_including_demo_curriculum(repo_all):
    """Khung không tồn tại hoặc thuộc trường khác (`DEMO`) đều trả `404 curriculum_not_found` trên v2."""
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo_all
    client = _register_client(app, prefix="prof404")

    for bad_code in ("KHONG-TON-TAI", "DEMO-7480201-2024"):
        r = client.put("/v2/me/profile", json={"curriculum_code": bad_code, "cohort_year": 2024})
        assert r.status_code == 404, r.text
        err = r.json()["error"]
        assert err["code"] == "curriculum_not_found"
        assert err["details"] == {"curriculum_code": bad_code}


def test_profile_rejects_draft_and_retired_curricula():
    """Khung `draft` hoặc `retired` trả `409 curriculum_not_active` với `details = {curriculum_code, status}`."""
    with scratch_build(["data/seed"]) as engine:
        repo = Repository(engine=engine)
        store = CurriculumStore(engine, after_write=repo.clear_cache)

        pkg_draft = copy.deepcopy(store.package(CURRICULUM_HUS))
        pkg_draft["curriculum"]["curriculum_code"] = "HUS-9991111-2026"
        pkg_draft["curriculum"]["major_code"] = "9991111"
        pkg_draft["curriculum"]["major_name"] = "Ngành Draft Test"
        pkg_draft["curriculum"]["faculty_code"] = "MIM"
        pkg_draft["curriculum"]["source"]["code"] = "SRC_DRAFT_TEST"
        store.add(pkg_draft)

        pkg_ret = copy.deepcopy(store.package(CURRICULUM_HUS))
        pkg_ret["curriculum"]["curriculum_code"] = "HUS-9992222-2026"
        pkg_ret["curriculum"]["major_code"] = "9992222"
        pkg_ret["curriculum"]["major_name"] = "Ngành Retired Test"
        pkg_ret["curriculum"]["faculty_code"] = "MIM"
        pkg_ret["curriculum"]["source"]["code"] = "SRC_RET_TEST"
        store.add(pkg_ret)
        store.activate("HUS-9992222-2026")
        store.retire("HUS-9992222-2026")

        app = create_app()
        app.dependency_overrides[get_repo] = lambda: repo
        client = _register_client(app, prefix="prof_status")

        r_draft = client.put("/v2/me/profile", json={"curriculum_code": "HUS-9991111-2026"})
        assert r_draft.status_code == 409
        assert r_draft.json()["error"]["code"] == "curriculum_not_active"
        assert r_draft.json()["error"]["details"] == {"curriculum_code": "HUS-9991111-2026", "status": "draft"}

        r_ret = client.put("/v2/me/profile", json={"curriculum_code": "HUS-9992222-2026"})
        assert r_ret.status_code == 409
        assert r_ret.json()["error"]["code"] == "curriculum_not_active"
        assert r_ret.json()["error"]["details"] == {"curriculum_code": "HUS-9992222-2026", "status": "retired"}


def test_profile_switch_blocks_non_empty_transcript_and_deletes_plans_when_switched(flows_app):
    """Đổi khung khi bảng điểm có kết quả -> 409 `transcript_not_empty`; xóa kết hoạch & giữ `semesters_completed` khi đổi."""
    client = _register_client(flows_app, prefix="switch")

    assert client.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS, "cohort_year": 2024}).status_code == 200
    assert client.put(
        "/v2/me/transcript",
        json={
            "semesters_completed": 2,
            "results": [
                {"course_code": "PHI1006", "semester": 1, "score": 7.5},
                {"course_code": "MAT2400", "semester": 1, "score": 8.0},
            ],
        },
    ).status_code == 200
    assert client.put("/v2/me/plans/3", json={"course_codes": ["MAT2505", "MAT2323"]}).status_code == 200

    # Gửi lại đúng khung đang dùng (kể cả bỏ cohort_year) -> được phép và giữ kế hoạch
    r_same = client.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS})
    assert r_same.status_code == 200
    same_data = r_same.json()
    assert "cohort_year" not in same_data
    assert same_data["semesters_completed"] == 2
    assert len(client.get("/v2/me/plans").json()["plans"]) == 1

    # Đổi sang khung khác khi bảng điểm còn kết quả -> 409 transcript_not_empty
    r_blocked = client.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS_ALT, "cohort_year": 2023})
    assert r_blocked.status_code == 409
    assert r_blocked.json()["error"]["code"] == "transcript_not_empty"
    assert r_blocked.json()["error"]["details"] == {"results": 2}

    # Xóa sạch kết quả nhưng giữ semesters_completed=2 -> đổi khung thành công, kế hoạch cũ bị xóa
    assert client.put("/v2/me/transcript", json={"semesters_completed": 2, "results": []}).status_code == 200
    r_switched = client.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS_ALT})
    assert r_switched.status_code == 200
    switched = r_switched.json()
    assert switched["curriculum_code"] == CURRICULUM_HUS_ALT
    assert switched["semesters_completed"] == 2
    assert "cohort_year" not in switched

    assert client.get("/v2/me/plans").json() == {"plans": []}
    assert client.get("/v2/me/plans/3").status_code == 404


# ---------------------------------------------------------------------
# 3. GET/PUT /v2/me/transcript & POST /v2/me/recommendations validation
# ---------------------------------------------------------------------


def test_transcript_validation_sorting_and_rollback_on_error(flows_app):
    """`PUT /v2/me/transcript` lưu đúng thứ tự `course_code`, `+07:00`, sai không ghi đè dữ liệu cũ."""
    client = _register_client(flows_app, prefix="trval")
    assert client.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS}).status_code == 200

    valid_payload = {
        "semesters_completed": 2,
        "results": [
            {"course_code": "PHI1006", "semester": 1, "score": 7.5},
            {"course_code": "FLF1107", "semester": 1, "exempted": True},
        ],
    }
    r_ok = client.put("/v2/me/transcript", json=valid_payload)
    assert r_ok.status_code == 200, r_ok.text
    tr_ok = r_ok.json()
    assert tr_ok["results"] == [
        {"course_code": "FLF1107", "semester": 1, "exempted": True},
        {"course_code": "PHI1006", "semester": 1, "score": 7.5},
    ]
    assert tr_ok["updated_at"].endswith("+07:00")
    assert client.get("/v2/me").json()["profile"]["semesters_completed"] == 2

    # Lỗi từ normalize_transcript giữ nguyên field path của §6.10 v1 và không ghi đè bản cũ
    for bad_body, expected_field in (
        (
            {"semesters_completed": 1, "results": [{"course_code": "PHI1006", "semester": 2, "score": 7.0}]},
            "results[0].semester",
        ),
        (
            {"semesters_completed": 1, "results": [{"course_code": "PHI1006", "semester": 1, "score": 11.0}]},
            "results[0].score",
        ),
        (
            {"semesters_completed": 1, "results": [{"course_code": "NOPE999", "semester": 1, "score": 7.0}]},
            "results[0].course_code",
        ),
        (
            {
                "semesters_completed": 1,
                "results": [
                    {"course_code": "PHI1006", "semester": 1, "score": 7.0},
                    {"course_code": "PHI1006", "semester": 1, "score": 8.0},
                ],
            },
            "results[1].course_code",
        ),
    ):
        r_bad = client.put("/v2/me/transcript", json=bad_body)
        assert r_bad.status_code == 422, r_bad.text
        err = r_bad.json()["error"]
        assert err["code"] == "validation_error"
        assert set(err["details"]["fields"]) == {expected_field}

    assert client.get("/v2/me/transcript").json()["results"] == tr_ok["results"]

    # Lỗi nghiệp vụ ở POST /v2/me/recommendations giữ field path như v1
    r_bad_rec = client.post(
        "/v2/me/recommendations",
        json={"skip": ["PHI1006"], "weights": {"khong_ton_tai": 1.0}},
    )
    assert r_bad_rec.status_code == 422
    assert set(r_bad_rec.json()["error"]["details"]["fields"]) == {"weights.khong_ton_tai"}

    r_bad_skip = client.post("/v2/me/recommendations", json={"skip": ["PHI1006"]})
    assert r_bad_skip.status_code == 422
    assert set(r_bad_skip.json()["error"]["details"]["fields"]) == {"skip[0]"}


# ---------------------------------------------------------------------
# 4. GET /v2/me/plans và PUT /v2/me/plans/{semester}: đủ thứ tự lỗi, xung đột phiên bản
# ---------------------------------------------------------------------


def test_plans_upsert_list_order_errors_and_version_conflict(flows_app):
    """Kiểm tra đủ thứ tự lỗi (a)–(f), lưu giữ thứ tự mã môn, vi phạm vẫn lưu, danh sách & `editable`."""
    client = _register_client(flows_app, prefix="plans")

    # (a) semester ngoài 1..12 -> 422 ở `semester` ngay cả khi chưa chọn khung
    for bad_sem in (0, 13):
        r_rng = client.put(f"/v2/me/plans/{bad_sem}", json={"course_codes": []})
        assert r_rng.status_code == 422
        assert set(r_rng.json()["error"]["details"]["fields"]) == {"semester"}

    # (b) Chưa chọn khung -> 409 profile_required
    assert client.put("/v2/me/plans/1", json={"course_codes": []}).json()["error"]["code"] == "profile_required"
    assert client.get("/v2/me/plans").json()["error"]["code"] == "profile_required"

    # Chọn khung, lưu bảng điểm kỳ 1 (chưa chọn gì khác -> kỳ kế tiếp là 2)
    assert client.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS}).status_code == 200
    # Gửi version khi chưa có kế hoạch -> 409 plan_version_conflict với details.version = None
    assert client.put("/v2/me/plans/1", json={"course_codes": ["PHI1006"]}).status_code == 200
    assert client.put(
        "/v2/me/transcript",
        json={"semesters_completed": 1, "results": [{"course_code": "PHI1006", "semester": 1, "score": 8.0}]},
    ).status_code == 200

    # (c) Kỳ đã qua (kỳ 1) -> 409 plan_read_only; kỳ sau kỳ kế tiếp (kỳ 3) -> 422 ở semester
    r_past = client.put("/v2/me/plans/1", json={"course_codes": ["PHI1006"]})
    assert r_past.status_code == 409
    assert r_past.json()["error"]["code"] == "plan_read_only"
    assert r_past.json()["error"]["details"] == {"semester": 1, "next_semester": 2}

    r_fut = client.put("/v2/me/plans/3", json={"course_codes": ["MAT2505"]})
    assert r_fut.status_code == 422
    assert set(r_fut.json()["error"]["details"]["fields"]) == {"semester"}

    # So sánh khác biệt quy tắc: remove/undo trên kỳ 3 vẫn trả 409 plan_read_only
    assert client.post("/v2/me/plans/3/remove", json={"course_codes": ["MAT2505"]}).status_code == 409

    # (d) Mã lặp hoặc ngoài khung -> 422 ở course_codes[i]
    r_dup = client.put("/v2/me/plans/2", json={"course_codes": ["MAT2505", "NOPE999", "MAT2505"]})
    assert r_dup.status_code == 422
    assert set(r_dup.json()["error"]["details"]["fields"]) == {"course_codes[1]", "course_codes[2]"}

    # (f) Gửi version sai khi chưa có kế hoạch kỳ 2 -> 409 plan_version_conflict {version: None}
    r_init_conflict = client.put("/v2/me/plans/2", json={"course_codes": ["MAT2505"], "version": 1})
    assert r_init_conflict.status_code == 409
    assert r_init_conflict.json()["error"]["code"] == "plan_version_conflict"
    assert r_init_conflict.json()["error"]["details"] == {"version": None}

    # Tạo kế hoạch kỳ 2 có vi phạm (chưa đủ tiên quyết MAT3533 + <10 TC) & giữ nguyên thứ tự mã môn
    r_v1 = client.put("/v2/me/plans/2", json={"course_codes": ["MAT3533", "PHI1006"]})
    assert r_v1.status_code == 200, r_v1.text
    d1 = r_v1.json()
    assert d1["version"] == 1
    assert d1["editable"] is True
    assert d1["course_codes"] == ["MAT3533", "PHI1006"]
    assert d1["check"]["valid"] is False

    # Lưu lại đúng danh sách môn vẫn tăng version lên 2
    r_v2 = client.put("/v2/me/plans/2", json={"course_codes": ["MAT3533", "PHI1006"], "version": 1})
    assert r_v2.status_code == 200
    assert r_v2.json()["version"] == 2

    # Gửi version cũ (1) -> 409 plan_version_conflict với version hiện tại là 2
    r_stale = client.put("/v2/me/plans/2", json={"course_codes": ["MAT2505"], "version": 1})
    assert r_stale.status_code == 409
    assert r_stale.json()["error"]["code"] == "plan_version_conflict"
    assert r_stale.json()["error"]["details"] == {"version": 2}

    # `GET /v2/me/plans` sắp theo semester, không có `check`, kỳ 1 readonly và kỳ 2 editable
    r_list = client.get("/v2/me/plans")
    assert r_list.status_code == 200
    plans = r_list.json()["plans"]
    assert [p["semester"] for p in plans] == [1, 2]
    assert [p["editable"] for p in plans] == [False, True]
    assert all("check" not in p for p in plans)


def test_put_plan_rejects_credits_exceeding_curriculum_cap():
    """Kiểm tra bước (e) `min_credits`/`max_credits` vượt `max_credits_per_term` bằng khung HUS có trần 12."""
    with scratch_build(["data/seed"]) as engine:
        repo = Repository(engine=engine)
        store = CurriculumStore(engine, after_write=repo.clear_cache)
        pkg = copy.deepcopy(store.package(CURRICULUM_HUS))
        pkg["curriculum"]["curriculum_code"] = "HUS-9993333-2026"
        pkg["curriculum"]["major_code"] = "9993333"
        pkg["curriculum"]["major_name"] = "Ngành Cap Test"
        pkg["curriculum"]["faculty_code"] = "MIM"
        pkg["curriculum"]["max_credits_per_term"] = 12
        pkg["curriculum"]["source"]["code"] = "SRC_CAP_TEST"
        store.add(pkg)
        store.activate("HUS-9993333-2026")

        app = create_app()
        app.dependency_overrides[get_repo] = lambda: repo
        client = _register_client(app, prefix="cap")
        assert client.put("/v2/me/profile", json={"curriculum_code": "HUS-9993333-2026"}).status_code == 200

        r_min = client.put("/v2/me/plans/1", json={"course_codes": ["PHI1006"], "min_credits": 15})
        assert r_min.status_code == 422
        assert set(r_min.json()["error"]["details"]["fields"]) == {"min_credits"}

        r_max = client.put("/v2/me/plans/1", json={"course_codes": ["PHI1006"], "min_credits": 10, "max_credits": 15})
        assert r_max.status_code == 422
        assert set(r_max.json()["error"]["details"]["fields"]) == {"max_credits"}


# ---------------------------------------------------------------------
# 5. Điểm tồn đọng, phạm vi null và gỡ VT-097 khỏi /v1
# ---------------------------------------------------------------------


def test_drop_inapplicable_nulls_scopes_min_max_credits_only_to_v2_plans():
    """`min_credits`/`max_credits` chỉ giữ `null` trong đối tượng kế hoạch v2 (§6.11), chỗ khác phải bị bỏ."""
    plan_obj = {
        "semester": 2,
        "editable": True,
        "version": 1,
        "course_codes": ["MAT2505"],
        "min_credits": None,
        "max_credits": None,
        "cohort_year": None,
    }
    cleaned_plan = drop_inapplicable_nulls(plan_obj)
    assert cleaned_plan["min_credits"] is None
    assert cleaned_plan["max_credits"] is None
    assert "cohort_year" not in cleaned_plan

    non_plan_obj = {
        "total_credits": 10,
        "min_credits": None,
        "max_credits": None,
        "gpa": None,
    }
    cleaned_other = drop_inapplicable_nulls(non_plan_obj)
    assert cleaned_other == {"total_credits": 10, "gpa": None}


def test_recommendation_input_schemas_share_fields_and_preserve_component_names():
    """`MeRecommendationsIn` và `TranscriptRecommendationIn` có đủ tên và tập trường tùy chọn giống nhau trong OpenAPI."""
    spec = create_app().openapi()
    schemas = spec["components"]["schemas"]
    me_props = schemas["MeRecommendationsIn"]["properties"]
    tr_props = schemas["TranscriptRecommendationIn"]["properties"]
    shared_keys = ("min_credits", "max_credits", "skip", "include", "weights")
    for key in shared_keys:
        assert me_props[key] == tr_props[key]


def test_v1_vt097_routes_are_removed_from_app(flows_app):
    """Hai route VT-097 cũ dưới `/v1` đã bị gỡ và trả `404 route_not_found`."""
    client = _client(flows_app)
    for path, payload in (
        ("/v1/universities/HUS/students/T01/plan/remove", {"term": "20261", "course_codes": ["MAT2505"]}),
        ("/v1/universities/HUS/students/T01/plan/undo", {"term": "20261", "undo_token": None}),
    ):
        r = client.post(path, json=payload)
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "route_not_found"

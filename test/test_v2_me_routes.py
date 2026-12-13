"""Kiểm thử các route `/v2/me/*` và hợp đồng `docs/api/openapi.json` (API-7a, #79)."""
from __future__ import annotations

import json
import pathlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.deps import get_plan_undo_service, get_repo
from src.api.services.plan_undo import PlanUndoV2Service
from src.data.accounts import AccountStore
from src.data.db.build import scratch_build
from src.data.repository import Repository
from src.data.user_data import UserDataStore

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
CURRICULUM_HUS = "HUS-7480113QTD-2022"


class _FakeClock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now = self.now + timedelta(seconds=seconds)


@pytest.fixture(scope="module")
def v2_me_repo():
    with scratch_build(["data/seed"]) as engine:
        yield Repository(engine=engine)


@pytest.fixture()
def v2_me_app(v2_me_repo):
    app = create_app()
    clock = _FakeClock()
    app.dependency_overrides[get_repo] = lambda: v2_me_repo
    app.dependency_overrides[get_plan_undo_service] = lambda: PlanUndoV2Service(
        repo=v2_me_repo,
        user_store=UserDataStore(v2_me_repo.engine),
        clock_fn=clock,
    )
    app.state.test_clock = clock
    return app


def _client(app, ip: str = "198.51.100.70") -> TestClient:
    return TestClient(
        app,
        base_url="https://testserver",
        client=(ip, 50000),
        raise_server_exceptions=False,
    )


def _register_client(app, prefix: str = "v2me", ip: str = "198.51.100.71") -> tuple[TestClient, int, str]:
    c = _client(app, ip=ip)
    email = f"{prefix}.{uuid4().hex[:8]}@hus.edu.vn"
    resp = c.post("/v2/auth/register", json={"email": email, "password": "mat-khau-du-dai"})
    assert resp.status_code == 201, resp.text
    repo = app.dependency_overrides[get_repo]()
    uid = int(AccountStore(repo.engine).user_by_email(email)["id"])
    return c, uid, email


def test_openapi_has_all_v2_auth_and_me_routes_per_contract():
    """`docs/api/openapi.json` phải khai báo đủ các path và HTTP method mục 6.1–6.12 trong hợp đồng v2."""
    spec = json.loads((PROJECT_ROOT / "docs" / "api" / "openapi.json").read_text(encoding="utf-8"))
    paths = spec["paths"]

    expected_operations = [
        ("/v2/auth/register", "post"),
        ("/v2/auth/login", "post"),
        ("/v2/auth/logout", "post"),
        ("/v2/me", "get"),
        ("/v2/me", "delete"),
        ("/v2/me/password", "post"),
        ("/v2/me/profile", "put"),
        ("/v2/me/transcript", "get"),
        ("/v2/me/transcript", "put"),
        ("/v2/me/progress", "get"),
        ("/v2/me/recommendations", "post"),
        ("/v2/me/plans", "get"),
        ("/v2/me/plans/{semester}", "get"),
        ("/v2/me/plans/{semester}", "put"),
        ("/v2/me/plans/{semester}/remove", "post"),
        ("/v2/me/plans/{semester}/undo", "post"),
    ]
    for path, method in expected_operations:
        assert path in paths, f"Thiếu path {path} trong openapi.json"
        assert method in paths[path], f"Thiếu method {method.upper()} cho {path} trong openapi.json"

    # Hợp đồng v2 mục 6.11 yêu cầu PUT /v2/me/plans/{semester} và POST /v2/me/recommendations nhận JSON
    assert "requestBody" in paths["/v2/me/plans/{semester}"]["put"]
    assert "requestBody" in paths["/v2/me/recommendations"]["post"]
    assert "200" in paths["/v2/me/progress"]["get"]["responses"]
    assert "200" in paths["/v2/me/plans"]["get"]["responses"]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PUT", "/v2/me/profile", {"curriculum_code": CURRICULUM_HUS, "cohort_year": 2024}),
        ("GET", "/v2/me/transcript", None),
        ("PUT", "/v2/me/transcript", {"semesters_completed": 0, "results": []}),
        ("GET", "/v2/me/progress", None),
        ("POST", "/v2/me/recommendations", {}),
        ("GET", "/v2/me/plans", None),
        ("GET", "/v2/me/plans/2", None),
        ("PUT", "/v2/me/plans/2", {"course_codes": []}),
        ("POST", "/v2/me/plans/2/remove", {"course_codes": ["PHI1006"]}),
        ("POST", "/v2/me/plans/2/undo", {}),
    ],
)
def test_v2_me_routes_require_authentication(v2_me_app, method: str, path: str, body: dict | None):
    """Mọi endpoint `/v2/me/*` khi chưa đăng nhập đều trả `401 unauthenticated`."""
    client = _client(v2_me_app)
    resp = client.request(method, path, json=body) if body is not None else client.request(method, path)
    assert resp.status_code == 401, resp.text
    err = resp.json()["error"]
    assert err["code"] == "unauthenticated"
    assert "request_id" not in err


def test_v2_me_routes_validate_csrf_schema_and_execute_live(v2_me_app):
    """Mọi endpoint `/v2/me/*` kiểm CSRF, validate schema và nối logic thật (không còn 501 stub)."""
    client, _, _ = _register_client(v2_me_app, prefix="liveflow")

    # Kiểm tra CSRF vẫn áp dụng trên các route `/v2/me/*`
    assert client.put("/v2/me/profile", data={"curriculum_code": CURRICULUM_HUS}).status_code == 403
    assert client.post(
        "/v2/me/recommendations",
        json={},
        headers={"Origin": "https://attacker.example"},
    ).status_code == 403

    # Schema 422 hoạt động trước tầng nghiệp vụ
    assert client.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS, "cohort_year": 1999}).status_code == 422
    assert client.post("/v2/me/recommendations", json={"min_credits": 22, "max_credits": 18}).status_code == 422
    assert client.put(
        "/v2/me/plans/2",
        json={"course_codes": [f"M{i:02d}" for i in range(31)]},
    ).status_code == 422

    # Chưa chọn khung -> 409 profile_required
    for method, path, payload in (
        ("GET", "/v2/me/transcript", None),
        ("PUT", "/v2/me/transcript", {"semesters_completed": 1, "results": []}),
        ("GET", "/v2/me/progress", None),
        ("POST", "/v2/me/recommendations", {}),
        ("GET", "/v2/me/plans", None),
        ("PUT", "/v2/me/plans/1", {"course_codes": ["PHI1006"]}),
    ):
        resp = client.request(method, path, json=payload) if payload is not None else client.request(method, path)
        assert resp.status_code == 409, f"{method} {path}: {resp.text}"
        assert resp.json()["error"]["code"] == "profile_required"

    # Chọn khung -> lưu bảng điểm -> xem tiến độ -> gợi ý -> lưu và liệt kê kế hoạch
    r_prof = client.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_HUS, "cohort_year": 2024})
    assert r_prof.status_code == 200, r_prof.text
    assert r_prof.json()["curriculum_code"] == CURRICULUM_HUS

    r_tr_init = client.get("/v2/me/transcript")
    assert r_tr_init.status_code == 200, r_tr_init.text
    assert r_tr_init.json() == {"curriculum_code": CURRICULUM_HUS, "semesters_completed": 0, "results": []}

    r_tr_put = client.put(
        "/v2/me/transcript",
        json={"semesters_completed": 1, "results": [{"course_code": "PHI1006", "semester": 1, "score": 7.5}]},
    )
    assert r_tr_put.status_code == 200, r_tr_put.text
    assert r_tr_put.json()["updated_at"].endswith("+07:00")

    r_prog = client.get("/v2/me/progress")
    assert r_prog.status_code == 200, r_prog.text
    assert "graduation_conditions" in r_prog.json()

    r_rec = client.post("/v2/me/recommendations", json={})
    assert r_rec.status_code == 200, r_rec.text
    assert r_rec.json()["target_semester"] == 2
    assert r_rec.json()["credit_window"]["min_credits"] == 10

    r_plan = client.put("/v2/me/plans/2", json={"course_codes": ["MAT2505", "MAT2400"]})
    assert r_plan.status_code == 200, r_plan.text
    assert r_plan.json()["version"] == 1
    assert r_plan.json()["course_codes"] == ["MAT2505", "MAT2400"]

    r_plans = client.get("/v2/me/plans")
    assert r_plans.status_code == 200, r_plans.text
    assert len(r_plans.json()["plans"]) == 1
    assert "check" not in r_plans.json()["plans"][0]


def test_v2_me_plan_get_remove_undo_live_over_http(v2_me_app, v2_me_repo):
    """Các route GET plan, remove và undo chạy thật với PostgreSQL và cookie phiên của người đang đăng nhập."""
    client_a, uid_a, _ = _register_client(v2_me_app, prefix="livea", ip="198.51.100.81")
    client_b, uid_b, _ = _register_client(v2_me_app, prefix="liveb", ip="198.51.100.82")
    store = UserDataStore(v2_me_repo.engine)

    # Chưa chọn khung -> 409 profile_required
    assert client_a.get("/v2/me/plans/2").json()["error"]["code"] == "profile_required"
    assert (
        client_a.post("/v2/me/plans/2/remove", json={"course_codes": ["PHI1006"]}).json()["error"]["code"]
        == "profile_required"
    )
    assert client_a.post("/v2/me/plans/2/undo", json={}).json()["error"]["code"] == "profile_required"

    # Tạo hồ sơ và bảng điểm cho A; chưa có kế hoạch -> GET 404 plan_not_found, undo 409 none
    store.save_profile(uid_a, CURRICULUM_HUS, cohort_year=2024)
    store.save_transcript(
        uid_a,
        1,
        [
            {"course_code": "MAT2400", "semester": 1, "score": 6.0},
            {"course_code": "MAT2501", "semester": 1, "score": 7.0},
            {"course_code": "MAT3500", "semester": 1, "score": 7.0},
            {"course_code": "PHI1006", "semester": 1, "score": 7.5},
        ],
    )
    assert client_a.get("/v2/me/plans/2").status_code == 404

    # Lưu kế hoạch kỳ 2 với min_credits=None, max_credits=None (MAT2502=4 + PEC1008=2 + FLF1107=5 = 11 TC)
    store.save_plan(uid_a, 2, ["MAT2502", "PEC1008", "FLF1107"])

    r_get = client_a.get("/v2/me/plans/2")
    assert r_get.status_code == 200, r_get.text
    get_data = r_get.json()
    assert get_data["semester"] == 2
    assert get_data["editable"] is True
    assert get_data["version"] == 1
    assert get_data["course_codes"] == ["MAT2502", "PEC1008", "FLF1107"]
    assert "min_credits" in get_data and get_data["min_credits"] is None
    assert "max_credits" in get_data and get_data["max_credits"] is None
    assert get_data["updated_at"].endswith("+07:00")
    assert get_data["check"]["total_credits"] == 11
    assert get_data["check"]["max_credits_per_term"] == 40
    assert get_data["check"]["valid"] is True

    # Bỏ PEC1008 (còn 9 TC < mặc định 10 TC -> báo credit_below_minimum), vẫn giữ min/max = null ở plan
    r_rem = client_a.post("/v2/me/plans/2/remove", json={"course_codes": ["PEC1008"]})
    assert r_rem.status_code == 200, r_rem.text
    rem_data = r_rem.json()
    assert rem_data["plan"]["version"] == 2
    assert rem_data["plan"]["course_codes"] == ["MAT2502", "FLF1107"]
    assert "min_credits" in rem_data["plan"] and rem_data["plan"]["min_credits"] is None
    assert "max_credits" in rem_data["plan"] and rem_data["plan"]["max_credits"] is None
    assert rem_data["plan"]["check"]["total_credits"] == 9
    assert rem_data["plan"]["check"]["valid"] is False
    assert any(v["code"] == "credit_below_minimum" for v in rem_data["plan"]["check"]["violations"])
    undo_token = rem_data["undo"]["undo_token"]
    assert undo_token.startswith("u-")
    assert rem_data["undo"]["removed_codes"] == ["PEC1008"]

    # Người khác dùng token của A -> 409 undo_unavailable reason="none" (TC-12 qua HTTP)
    store.save_profile(uid_b, CURRICULUM_HUS, cohort_year=2024)
    store.save_transcript(uid_b, 1, [])
    store.save_plan(uid_b, 2, ["PHI1006", "MAT2400"])
    r_cross = client_b.post("/v2/me/plans/2/undo", json={"undo_token": undo_token})
    assert r_cross.status_code == 409
    assert r_cross.json()["error"]["code"] == "undo_unavailable"
    assert r_cross.json()["error"]["details"] == {"reason": "none"}

    # Chủ sở hữu A hoàn tác thành công với token -> version=3, token dùng lại bị 409 consumed
    r_undo = client_a.post("/v2/me/plans/2/undo", json={"undo_token": undo_token})
    assert r_undo.status_code == 200, r_undo.text
    undo_data = r_undo.json()
    assert undo_data["restored_codes"] == ["PEC1008"]
    assert undo_data["plan"]["version"] == 3
    assert undo_data["plan"]["course_codes"] == ["MAT2502", "PEC1008", "FLF1107"]
    assert undo_data["plan"]["check"]["total_credits"] == 11
    assert undo_data["plan"]["check"]["valid"] is True

    r_again = client_a.post("/v2/me/plans/2/undo", json={"undo_token": undo_token})
    assert r_again.status_code == 409
    assert r_again.json()["error"]["details"] == {"reason": "consumed"}

    # Quick-undo bằng body `{}` (không gửi undo_token)
    r_rem2 = client_a.post("/v2/me/plans/2/remove", json={"course_codes": ["FLF1107"]})
    assert r_rem2.status_code == 200
    r_quick = client_a.post("/v2/me/plans/2/undo", json={})
    assert r_quick.status_code == 200
    assert r_quick.json()["restored_codes"] == ["FLF1107"]
    assert r_quick.json()["plan"]["version"] == 5

    # Quá TTL 300s -> 409 expired; kỳ đã qua -> 409 plan_read_only; lỗi đầu vào -> 422
    r_rem3 = client_a.post("/v2/me/plans/2/remove", json={"course_codes": ["PEC1008"]})
    assert r_rem3.status_code == 200
    v2_me_app.state.test_clock.advance(300.0)
    r_exp = client_a.post("/v2/me/plans/2/undo", json={})
    assert r_exp.status_code == 409
    assert r_exp.json()["error"]["details"] == {"reason": "expired"}

    assert client_a.post("/v2/me/plans/2/remove", json={"course_codes": []}).status_code == 422
    assert client_a.post("/v2/me/plans/2/remove", json={"course_codes": ["HUS1012"]}).status_code == 422
    assert client_a.get("/v2/me/plans/0").status_code == 422
    assert client_a.post("/v2/me/plans/1/remove", json={"course_codes": ["MAT2502"]}).status_code == 409

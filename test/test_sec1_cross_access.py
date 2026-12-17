"""SEC-1 (#92): sinh viên A không đọc, sửa hay hoàn tác được dữ liệu của sinh viên B qua `/v2/me/*` (hợp đồng v2 §7).

`/v2/me/*` không nhận mã người dùng trên đường dẫn: người dùng lấy từ cookie phiên. Test dựng đủ dữ liệu cho B
(hồ sơ, bảng điểm, kế hoạch, một lần bỏ môn còn hoàn tác được), rồi cho A gọi mọi endpoint `/v2/me/*`, cả khi A
chưa có hồ sơ lẫn khi A đã có kế hoạch riêng cùng kỳ. Sau đó kiểm: không phản hồi nào của A chứa dữ liệu của B,
dữ liệu của B không đổi, và `undo_token` của B vẫn dùng được cho chính B.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.deps import get_repo
from src.data.db.build import scratch_build
from src.data.repository import Repository

PASSWORD = "mat-khau-du-dai"
CURRICULUM_B = "HUS-7480113QTD-2022"
CURRICULUM_A = "HUS-7460108-2022"
B_TRANSCRIPT = {
    "semesters_completed": 1,
    "results": [
        {"course_code": "PHI1006", "semester": 1, "score": 7.5},
        {"course_code": "MAT2400", "semester": 1, "score": 3.0},
    ],
}
B_PLAN = ["MAT2400", "MAT2505", "PEC1008"]
B_REMOVED = ["PEC1008"]

ADMIN_CALLS = [
    ("GET", "/v2/admin/users?email=a@hus.edu.vn", None),
    ("POST", f"/v2/admin/users/{uuid4()}/reset-password", {"new_password": "mat-khau-tam-thoi"}),
    ("GET", "/v2/admin/curricula", None),
    ("POST", "/v2/admin/curricula", {"curriculum": {}, "blocks": [], "courses": []}),
    ("PUT", f"/v2/admin/curricula/{CURRICULUM_B}", {"curriculum": {}, "blocks": [], "courses": []}),
    ("POST", f"/v2/admin/curricula/{CURRICULUM_B}/activate", {}),
    ("POST", f"/v2/admin/curricula/{CURRICULUM_B}/retire", {}),
]


@pytest.fixture(scope="module")
def sec_app():
    with scratch_build(["data/seed"]) as engine:
        repo = Repository(engine=engine)
        app = create_app()
        app.dependency_overrides[get_repo] = lambda: repo
        yield app
        engine.dispose()


def _register(app, prefix: str, ip: str) -> tuple[TestClient, str]:
    client = TestClient(app, base_url="https://testserver", client=(ip, 50000), raise_server_exceptions=False)
    email = f"{prefix}.{uuid4().hex[:8]}@hus.edu.vn"
    response = client.post("/v2/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return client, email


def _ok(response, status: int = 200) -> dict:
    assert response.status_code == status, response.text
    return response.json() if response.content else {}


def _state(client: TestClient) -> dict:
    """Mọi dữ liệu đọc được của một tài khoản, để so trước và sau khi người khác gọi API."""
    me = _ok(client.get("/v2/me"))
    return {
        "me": me,
        "transcript": _ok(client.get("/v2/me/transcript")),
        "plans": _ok(client.get("/v2/me/plans")),
        "plan": _ok(client.get("/v2/me/plans/2")),
    }


def _calls_of_a(undo_token_b: str) -> list[tuple[str, str, dict | None]]:
    return [
        ("GET", "/v2/me", None),
        ("GET", "/v2/me/transcript", None),
        ("GET", "/v2/me/progress", None),
        ("POST", "/v2/me/recommendations", {}),
        ("GET", "/v2/me/plans", None),
        ("GET", "/v2/me/plans/2", None),
        ("POST", "/v2/me/plans/2/remove", {"course_codes": B_REMOVED}),
        ("POST", "/v2/me/plans/2/undo", {"undo_token": undo_token_b}),
        ("POST", "/v2/me/plans/2/undo", {}),
    ]


def _assert_no_data_of_b(response, email_b: str, undo_token_b: str) -> None:
    text = response.text
    assert email_b not in text
    assert undo_token_b not in text
    assert CURRICULUM_B not in text


def test_student_a_never_reads_changes_or_undoes_data_of_student_b(sec_app):
    client_b, email_b = _register(sec_app, "sec1.b", "198.51.100.201")
    client_a, email_a = _register(sec_app, "sec1.a", "198.51.100.202")

    # B: hồ sơ, bảng điểm, kế hoạch kỳ 2, rồi bỏ một môn để có undo_token còn hạn.
    _ok(client_b.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_B, "cohort_year": 2024}))
    _ok(client_b.put("/v2/me/transcript", json=B_TRANSCRIPT))
    _ok(client_b.put("/v2/me/plans/2", json={"course_codes": B_PLAN, "min_credits": 10, "max_credits": 20}))
    removed = _ok(client_b.post("/v2/me/plans/2/remove", json={"course_codes": B_REMOVED}))
    undo_token_b = removed["undo"]["undo_token"]
    before_b = _state(client_b)

    # A chưa có hồ sơ: mọi endpoint dữ liệu học tập trả 409 profile_required, không lộ gì của B.
    for method, path, body in _calls_of_a(undo_token_b):
        response = client_a.request(method, path, json=body)
        _assert_no_data_of_b(response, email_b, undo_token_b)
        if path == "/v2/me":
            assert response.json()["user"]["email"] == email_a
            assert response.json()["profile"] is None
        else:
            assert response.status_code == 409, f"{method} {path}: {response.text}"
            assert response.json()["error"]["code"] == "profile_required"

    # A có hồ sơ, bảng điểm và kế hoạch riêng cùng kỳ 2: vẫn chỉ thấy và sửa được dữ liệu của chính mình.
    _ok(client_a.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_A}))
    _ok(client_a.put("/v2/me/transcript", json={"semesters_completed": 1, "results": []}))
    assert _ok(client_a.get("/v2/me/plans")) == {"plans": []}
    assert client_a.get("/v2/me/plans/2").json()["error"]["code"] == "plan_not_found"
    assert client_a.post("/v2/me/plans/2/remove", json={"course_codes": B_REMOVED}).status_code == 404

    stolen = client_a.post("/v2/me/plans/2/undo", json={"undo_token": undo_token_b})
    assert stolen.status_code == 409
    assert stolen.json()["error"] == {
        "code": "undo_unavailable",
        "message": stolen.json()["error"]["message"],
        "details": {"reason": "none"},
    }

    plan_a = _ok(client_a.put("/v2/me/plans/2", json={"course_codes": ["MAT2400"]}))
    assert plan_a["version"] == 1, "kế hoạch của A không được nối tiếp phiên bản kế hoạch của B"
    assert plan_a["course_codes"] == ["MAT2400"]
    for method, path, body in _calls_of_a(undo_token_b):
        _assert_no_data_of_b(client_a.request(method, path, json=body), email_b, undo_token_b)

    # Dữ liệu của B không đổi, và token của B chưa bị tiêu thụ.
    assert _state(client_b) == before_b
    undone = _ok(client_b.post("/v2/me/plans/2/undo", json={"undo_token": undo_token_b}))
    assert undone["restored_codes"] == B_REMOVED
    assert undone["plan"]["course_codes"] == B_PLAN


def test_password_change_and_account_deletion_of_a_leave_b_untouched(sec_app):
    client_b, email_b = _register(sec_app, "sec1.b2", "198.51.100.203")
    client_a, _ = _register(sec_app, "sec1.a2", "198.51.100.204")
    _ok(client_b.put("/v2/me/profile", json={"curriculum_code": CURRICULUM_B}))
    _ok(client_b.put("/v2/me/transcript", json=B_TRANSCRIPT))
    before_b = _ok(client_b.get("/v2/me/transcript"))

    _ok(client_a.post("/v2/me/password", json={"current_password": PASSWORD, "new_password": "mat-khau-moi-cua-a"}),
        204)
    _ok(client_a.request("DELETE", "/v2/me", json={"password": "mat-khau-moi-cua-a"}), 204)
    assert client_a.get("/v2/me").status_code == 401

    assert _ok(client_b.get("/v2/me"))["user"]["email"] == email_b
    assert _ok(client_b.get("/v2/me/transcript")) == before_b
    relogin = TestClient(sec_app, base_url="https://testserver", client=("198.51.100.205", 50000))
    _ok(relogin.post("/v2/auth/login", json={"email": email_b, "password": PASSWORD}))


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_CALLS)
def test_student_calling_admin_endpoints_gets_403(sec_app, method, path, body):
    client, _ = _register(sec_app, "sec1.sv", f"198.51.100.{210 + ADMIN_CALLS.index((method, path, body))}")
    response = client.request(method, path, json=body)
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "forbidden"

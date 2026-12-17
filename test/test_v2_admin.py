"""Kiểm thử các endpoint quản trị `/v2/admin/*` (API-8, hợp đồng v2 mục 6.13–6.15)."""
from __future__ import annotations

import copy
import json
import os
import pathlib
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.api.app import create_app
from src.api.deps import get_curriculum_store, get_repo
from src.api.services.auth import hash_password
from src.data.accounts import AccountStore
from src.data.curriculum_store import CurriculumError, CurriculumStore
from src.data.db.build import scratch_build
from src.data.repository import Repository

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
HUS_CURRICULUM = "HUS-7480113QTD-2022"


def _valid_package(
    curriculum_code: str = "HUS-9998801-2026",
    major_code: str = "9998801",
    new_course_code: str = "ADM1001",
) -> dict[str, Any]:
    """Dựng một gói CTĐT tối thiểu hợp lệ để thử nghiệm endpoint `/v2/admin/curricula`."""
    return {
        "curriculum": {
            "curriculum_code": curriculum_code,
            "major_code": major_code,
            "major_name": f"Ngành thử nghiệm {major_code}",
            "faculty_code": "MIM",
            "name": f"Chương trình thử nghiệm {major_code}",
            "name_en": f"Trial Program {major_code}",
            "program_type": "standard",
            "effective_from_cohort": 2026,
            "total_credits": 6,
            "standard_semesters": 8,
            "max_credits_per_term": 40,
            "grading_scheme_code": "HUS_10",
            "source": {
                "code": f"SRC_{major_code}",
                "title": f"Quyết định thử nghiệm {major_code}",
                "document_number": f"{major_code}/QĐ-KHTN",
                "issued_date": "2026-06-30",
            },
        },
        "blocks": [
            {
                "block_code": "I",
                "block_name": "Khối kiến thức chung",
                "selection_rule": "container",
                "required_credits": 6,
                "counts_toward_total": True,
                "sort_order": 1,
            },
            {
                "block_code": "I.1",
                "parent_block_code": "I",
                "block_name": "Học phần bắt buộc",
                "selection_rule": "all",
                "required_credits": 6,
                "counts_toward_total": True,
                "sort_order": 2,
            },
        ],
        "courses": [
            {
                "course_code": "PHI1006",
                "course_name": "Triết học Mác - Lênin",
                "credits": 3,
                "block_code": "I.1",
                "sort_no": 1,
                "recommended_semester": 1,
                "prerequisites": [],
            },
            {
                "course_code": new_course_code,
                "course_name": f"Học phần quản trị {new_course_code}",
                "credits": 3,
                "block_code": "I.1",
                "sort_no": 2,
                "recommended_semester": 2,
                "prerequisites": [["PHI1006"]],
            },
        ],
    }


@pytest.fixture(scope="module")
def admin_repo():
    server = os.environ.get("TEST_DATABASE_URL")
    with scratch_build(["data/seed"], server) as engine:
        yield Repository(engine=engine)


@pytest.fixture()
def admin_app(admin_repo):
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: admin_repo
    return app


def _new_client(app, ip: str = "198.51.100.80") -> TestClient:
    return TestClient(
        app,
        base_url="https://testserver",
        client=(ip, 50000),
        raise_server_exceptions=False,
    )


def _create_logged_in_user(
    app,
    *,
    role: str = "student",
    prefix: str = "user",
    password: str = "mat-khau-du-dai",
    ip: str = "198.51.100.81",
) -> tuple[TestClient, dict[str, Any]]:
    repo: Repository = app.dependency_overrides[get_repo]()
    accounts = AccountStore(repo.engine)
    email = f"{prefix}.{uuid4().hex[:8]}@hus.edu.vn"
    created = accounts.create_user(email, hash_password(password), role=role)
    client = _new_client(app, ip=ip)
    r_login = client.post("/v2/auth/login", json={"email": email, "password": password})
    assert r_login.status_code == 200, r_login.text
    return client, created


def test_openapi_has_all_admin_routes_and_no_package_download():
    """`docs/api/openapi.json` phải có đủ 7 endpoint `/v2/admin/*`, đúng tên schema và không lộ endpoint tải gói."""
    spec = json.loads((PROJECT_ROOT / "docs" / "api" / "openapi.json").read_text(encoding="utf-8"))
    paths = spec["paths"]

    expected_ops = [
        ("/v2/admin/users", "get"),
        ("/v2/admin/users/{user_id}/reset-password", "post"),
        ("/v2/admin/curricula", "get"),
        ("/v2/admin/curricula", "post"),
        ("/v2/admin/curricula/{curriculum_code}", "put"),
        ("/v2/admin/curricula/{curriculum_code}/activate", "post"),
        ("/v2/admin/curricula/{curriculum_code}/retire", "post"),
    ]
    for path, method in expected_ops:
        assert path in paths, f"Thiếu path {path} trong openapi.json"
        assert method in paths[path], f"Thiếu method {method.upper()} cho {path} trong openapi.json"

    # Hợp đồng không có endpoint tải gói CTĐT về (`store.package()`).
    assert "get" not in paths.get("/v2/admin/curricula/{curriculum_code}", {})

    # Kiểm tra các schema phản hồi/yêu cầu có tên rõ ràng để gen TypeScript.
    schemas = spec["components"]["schemas"]
    for schema_name in (
        "AdminUserListOut",
        "AdminResetPasswordIn",
        "AdminCurriculumSummaryOut",
        "AdminCurriculumListOut",
        "AdminCurriculumStatusOut",
    ):
        assert schema_name in schemas, f"Thiếu schema {schema_name} trong openapi.json"

    # Không làm đổi tập path `/v1/*`
    v1_paths = {p for p in paths if p.startswith("/v1/")}
    assert len(v1_paths) == 16


def test_admin_endpoints_require_auth_admin_role_and_csrf(admin_app):
    """Chưa đăng nhập -> `401`; sinh viên -> `403 forbidden`; POST/PUT vẫn bị CSRF chặn -> `403`."""
    student_client, student = _create_logged_in_user(admin_app, role="student", prefix="sv", ip="198.51.100.82")
    admin_client, _admin = _create_logged_in_user(admin_app, role="admin", prefix="adm", ip="198.51.100.83")
    anon_client = _new_client(admin_app, ip="198.51.100.84")

    routes = [
        ("GET", f"/v2/admin/users?email={student['email']}", None),
        ("POST", f"/v2/admin/users/{student['user_id']}/reset-password", {"new_password": "mat-khau-moi-123"}),
        ("GET", "/v2/admin/curricula", None),
        ("POST", "/v2/admin/curricula", _valid_package("HUS-9998802-2026", "9998802", "ADM1002")),
        ("PUT", "/v2/admin/curricula/HUS-9998802-2026", _valid_package("HUS-9998802-2026", "9998802", "ADM1002")),
        ("POST", "/v2/admin/curricula/HUS-9998802-2026/activate", {}),
        ("POST", "/v2/admin/curricula/HUS-9998802-2026/retire", {}),
    ]

    for method, url, payload in routes:
        r_anon = anon_client.request(method, url, json=payload)
        assert r_anon.status_code == 401, f"{method} {url} (anon) -> {r_anon.status_code}"
        assert r_anon.json()["error"]["code"] == "unauthenticated"

        r_sv = student_client.request(method, url, json=payload)
        assert r_sv.status_code == 403, f"{method} {url} (student) -> {r_sv.status_code}"
        assert r_sv.json()["error"]["code"] == "forbidden"

    # Middleware CSRF vẫn kiểm tra Origin và Content-Type JSON cho route ghi /v2/admin/*
    r_bad_origin = admin_client.post(
        f"/v2/admin/users/{student['user_id']}/reset-password",
        json={"new_password": "mat-khau-moi-123"},
        headers={"Origin": "https://evil.example"},
    )
    assert r_bad_origin.status_code == 403
    assert r_bad_origin.json()["error"]["code"] == "forbidden"

    r_non_json = admin_client.put(
        "/v2/admin/curricula/HUS-9998802-2026",
        content=b"khong-phai-json",
    )
    assert r_non_json.status_code == 403
    assert r_non_json.json()["error"]["code"] == "forbidden"


def test_admin_get_users_lookup_and_reset_password(admin_app):
    """Kiểm tra tra cứu user theo email và đặt lại mật khẩu (xóa mọi phiên, xử lý UUID sai/thiếu)."""
    admin_client, _admin = _create_logged_in_user(admin_app, role="admin", prefix="adm.usr", ip="198.51.100.85")
    sv_client_1, sv = _create_logged_in_user(
        admin_app,
        role="student",
        prefix="sv.target",
        password="mat-khau-cu-123",
        ip="198.51.100.86",
    )
    # Mở thêm phiên thứ hai cho cùng tài khoản sinh viên để kiểm tra xóa hết mọi phiên
    sv_client_2 = _new_client(admin_app, ip="198.51.100.87")
    assert sv_client_2.post(
        "/v2/auth/login",
        json={"email": sv["email"], "password": "mat-khau-cu-123"},
    ).status_code == 200

    # Thiếu hoặc rỗng email -> 422 ở email
    r_missing = admin_client.get("/v2/admin/users")
    assert r_missing.status_code == 422
    assert r_missing.json()["error"]["code"] == "validation_error"
    assert "email" in r_missing.json()["error"]["details"]["fields"]

    r_blank = admin_client.get("/v2/admin/users", params={"email": "   "})
    assert r_blank.status_code == 422
    assert "email" in r_blank.json()["error"]["details"]["fields"]

    # Tìm đúng theo email sau chuẩn hóa; không trả `id` hay `password_hash`
    r_hit = admin_client.get("/v2/admin/users", params={"email": f"  {sv['email'].upper()}  "})
    assert r_hit.status_code == 200
    users = r_hit.json()["users"]
    assert len(users) == 1
    assert users[0]["user_id"] == str(sv["user_id"])
    assert users[0]["email"] == sv["email"]
    assert users[0]["role"] == "student"
    assert "created_at" in users[0]
    assert "id" not in users[0]
    assert "password_hash" not in users[0]

    # Tìm không khớp nguyên văn hoặc không tồn tại -> danh sách rỗng
    prefix_email = sv["email"].split("@")[0]
    assert admin_client.get("/v2/admin/users", params={"email": prefix_email}).json() == {"users": []}
    assert admin_client.get("/v2/admin/users", params={"email": "khongco@hus.edu.vn"}).json() == {"users": []}

    # UUID sai định dạng hoặc không tồn tại -> 404 user_not_found
    r_bad_uuid = admin_client.post(
        "/v2/admin/users/khong-phai-uuid/reset-password",
        json={"new_password": "mat-khau-moi-123"},
    )
    assert r_bad_uuid.status_code == 404
    assert r_bad_uuid.json()["error"]["code"] == "user_not_found"
    assert r_bad_uuid.json()["error"]["details"] == {"user_id": "khong-phai-uuid"}

    unknown_uuid = str(uuid4())
    r_not_found = admin_client.post(
        f"/v2/admin/users/{unknown_uuid}/reset-password",
        json={"new_password": "mat-khau-moi-123"},
    )
    assert r_not_found.status_code == 404
    assert r_not_found.json()["error"]["code"] == "user_not_found"
    assert r_not_found.json()["error"]["details"] == {"user_id": unknown_uuid}

    # Mật khẩu ngắn (< 8 ký tự) -> 422 validation_error
    r_short = admin_client.post(
        f"/v2/admin/users/{sv['user_id']}/reset-password",
        json={"new_password": "123"},
    )
    assert r_short.status_code == 422
    assert r_short.json()["error"]["code"] == "validation_error"
    assert "new_password" in r_short.json()["error"]["details"]["fields"]

    # Đặt lại thành công -> 204, mọi phiên cũ bị hủy, chỉ đăng nhập được bằng mật khẩu mới
    r_reset = admin_client.post(
        f"/v2/admin/users/{sv['user_id']}/reset-password",
        json={"new_password": "mat-khau-tam-moi-999"},
    )
    assert r_reset.status_code == 204
    assert r_reset.content == b""

    assert sv_client_1.get("/v2/me").status_code == 401
    assert sv_client_2.get("/v2/me").status_code == 401

    login_check = _new_client(admin_app, ip="198.51.100.88")
    assert login_check.post(
        "/v2/auth/login",
        json={"email": sv["email"], "password": "mat-khau-cu-123"},
    ).status_code == 401
    assert login_check.post(
        "/v2/auth/login",
        json={"email": sv["email"], "password": "mat-khau-tam-moi-999"},
    ).status_code == 200


def test_admin_curricula_lifecycle_errors_and_cache_invalidation(admin_app):
    """Kiểm tra đủ vòng đời draft -> active -> retired, đếm `student_count`, mọi mã lỗi và xóa cache."""
    admin_client, _admin = _create_logged_in_user(admin_app, role="admin", prefix="adm.cur", ip="198.51.100.89")
    sv_client, _sv = _create_logged_in_user(admin_app, role="student", prefix="sv.cur", ip="198.51.100.90")
    repo: Repository = admin_app.dependency_overrides[get_repo]()

    # Sinh viên chọn khung sẵn có -> `student_count` phải phản ánh đúng trong GET /v2/admin/curricula
    assert sv_client.put("/v2/me/profile", json={"curriculum_code": HUS_CURRICULUM}).status_code == 200
    r_list = admin_client.get("/v2/admin/curricula")
    assert r_list.status_code == 200
    by_code = {c["curriculum_code"]: c for c in r_list.json()["curricula"]}
    assert by_code[HUS_CURRICULUM]["status"] == "active"
    assert by_code[HUS_CURRICULUM]["student_count"] >= 1
    assert set(by_code[HUS_CURRICULUM].keys()) == {
        "curriculum_code",
        "name",
        "major_code",
        "total_credits",
        "status",
        "student_count",
    }

    # Tạo khung mới (POST -> 201, draft)
    code = f"HUS-999{uuid4().hex[:4].upper()}-2026"
    major_code = f"99{uuid4().hex[:5].upper()}"
    course_code = f"ADM{uuid4().hex[:4].upper()}"
    pkg = _valid_package(code, major_code, course_code)

    r_post = admin_client.post("/v2/admin/curricula", json=pkg)
    assert r_post.status_code == 201, r_post.text
    assert r_post.json() == {"curriculum_code": code, "status": "draft"}

    # Khung `draft` xuất hiện ở danh sách admin, ẩn ở v1 và chưa cho sinh viên chọn
    admin_codes = {c["curriculum_code"]: c for c in admin_client.get("/v2/admin/curricula").json()["curricula"]}
    assert admin_codes[code]["status"] == "draft"
    v1_codes = {c["curriculum_code"] for c in sv_client.get("/v1/universities/HUS/curricula").json()}
    assert code not in v1_codes
    assert sv_client.put("/v2/me/profile", json={"curriculum_code": code}).json()["error"]["code"] == "curriculum_not_active"

    # Trùng mã khung -> 409 curriculum_exists
    r_dup = admin_client.post("/v2/admin/curricula", json=pkg)
    assert r_dup.status_code == 409
    assert r_dup.json()["error"]["code"] == "curriculum_exists"
    assert r_dup.json()["error"]["details"] == {"curriculum_code": code}

    # Lỗi hình dạng / luật qua check_shape & store -> 422 curriculum_invalid (không phải validation_error)
    bad_shape = _valid_package("HUS-BADSHAPE-2026", "9988771", "BADSHP1")
    bad_shape["status"] = "active"
    bad_shape["curriculum"]["total_credits"] = "6"
    r_bad_shape = admin_client.post("/v2/admin/curricula", json=bad_shape)
    assert r_bad_shape.status_code == 422
    assert r_bad_shape.json()["error"]["code"] == "curriculum_invalid"
    shape_paths = {e["path"] for e in r_bad_shape.json()["error"]["details"]["errors"]}
    assert {"status", "curriculum.total_credits"} <= shape_paths

    # Body không phải JSON object (list) -> Pydantic trả validation_error 422
    assert admin_client.post("/v2/admin/curricula", json=[1, 2]).json()["error"]["code"] == "validation_error"

    # retire khi đang `draft` -> 409 curriculum_not_active
    r_retire_draft = admin_client.post(f"/v2/admin/curricula/{code}/retire", json={})
    assert r_retire_draft.status_code == 409
    assert r_retire_draft.json()["error"]["code"] == "curriculum_not_active"
    assert r_retire_draft.json()["error"]["details"] == {"curriculum_code": code, "status": "draft"}

    # PUT khi đang `draft` -> 200 và cập nhật đúng dữ liệu
    updated_pkg = copy.deepcopy(pkg)
    updated_pkg["courses"][1]["course_name"] = "Học phần đã cập nhật qua PUT"
    r_put = admin_client.put(f"/v2/admin/curricula/{code}", json=updated_pkg)
    assert r_put.status_code == 200
    assert r_put.json() == {"curriculum_code": code, "status": "draft"}

    # PUT với mã khung trong body khác đường dẫn -> 422 curriculum_invalid
    mismatched = copy.deepcopy(pkg)
    mismatched["curriculum"]["curriculum_code"] = "HUS-KHAC-2026"
    r_mismatch = admin_client.put(f"/v2/admin/curricula/{code}", json=mismatched)
    assert r_mismatch.status_code == 422
    assert r_mismatch.json()["error"]["code"] == "curriculum_invalid"
    assert r_mismatch.json()["error"]["details"]["errors"][0]["path"] == "curriculum.curriculum_code"

    # PUT / activate / retire khung không tồn tại -> 404 curriculum_not_found
    missing_pkg = _valid_package("HUS-KHONGCO-2026", "9998899", "ADM8899")
    assert admin_client.put("/v2/admin/curricula/HUS-KHONGCO-2026", json=missing_pkg).json()["error"] == {
        "code": "curriculum_not_found",
        "message": "Không tìm thấy khung chương trình 'HUS-KHONGCO-2026'.",
        "details": {"curriculum_code": "HUS-KHONGCO-2026"},
    }
    assert admin_client.post("/v2/admin/curricula/HUS-KHONGCO-2026/activate", json={}).status_code == 404
    assert admin_client.post("/v2/admin/curricula/HUS-KHONGCO-2026/retire", json={}).status_code == 404

    # Activate phải nhận body rỗng `{}`; gửi khóa lạ -> 422 validation_error
    assert admin_client.post(f"/v2/admin/curricula/{code}/activate", json={"unexpected": True}).status_code == 422

    # Đọc v1 trước khi activate để làm nóng cache của Repository
    assert code not in {c["curriculum_code"] for c in sv_client.get("/v1/universities/HUS/curricula").json()}

    # Activate draft -> active (200) và cache của Repository phải được xóa ngay
    r_act = admin_client.post(f"/v2/admin/curricula/{code}/activate", json={})
    assert r_act.status_code == 200
    assert r_act.json() == {"curriculum_code": code, "status": "active"}

    v1_after_activate = {c["curriculum_code"] for c in sv_client.get("/v1/universities/HUS/curricula").json()}
    assert code in v1_after_activate
    assert sv_client.get(f"/v1/universities/HUS/curricula/{code}").status_code == 200

    # PUT hoặc activate lại khung đã `active` -> 409 curriculum_not_draft
    r_put_active = admin_client.put(f"/v2/admin/curricula/{code}", json=pkg)
    assert r_put_active.status_code == 409
    assert r_put_active.json()["error"]["code"] == "curriculum_not_draft"
    assert r_put_active.json()["error"]["details"] == {"curriculum_code": code, "status": "active"}

    r_act_again = admin_client.post(f"/v2/admin/curricula/{code}/activate", json={})
    assert r_act_again.status_code == 409
    assert r_act_again.json()["error"]["code"] == "curriculum_not_draft"
    assert r_act_again.json()["error"]["details"] == {"curriculum_code": code, "status": "active"}

    # Retire khung đang `active` -> 200 `retired`, sau đó retire lại -> 409 curriculum_not_active
    r_ret = admin_client.post(f"/v2/admin/curricula/{code}/retire", json={})
    assert r_ret.status_code == 200
    assert r_ret.json() == {"curriculum_code": code, "status": "retired"}

    assert sv_client.put("/v2/me/profile", json={"curriculum_code": code}).json()["error"]["code"] == "curriculum_not_active"

    r_ret_again = admin_client.post(f"/v2/admin/curricula/{code}/retire", json={})
    assert r_ret_again.status_code == 409
    assert r_ret_again.json()["error"]["code"] == "curriculum_not_active"
    assert r_ret_again.json()["error"]["details"] == {"curriculum_code": code, "status": "retired"}

    # Thử activate một khung draft nhưng dữ liệu vi phạm luật -> 422 curriculum_invalid và vẫn ở draft
    bad_draft_code = f"HUS-BADACT-{uuid4().hex[:4].upper()}-2026"
    bad_draft_major = f"98{uuid4().hex[:5].upper()}"
    bad_draft_course = f"ADB{uuid4().hex[:4].upper()}"
    assert (
        admin_client.post(
            "/v2/admin/curricula",
            json=_valid_package(bad_draft_code, bad_draft_major, bad_draft_course),
        ).status_code
        == 201
    )
    with repo.engine.begin() as conn:
        conn.execute(
            text("UPDATE curricula SET total_credits = 99 WHERE code = :code"),
            {"code": bad_draft_code},
        )
    r_act_bad = admin_client.post(f"/v2/admin/curricula/{bad_draft_code}/activate", json={})
    assert r_act_bad.status_code == 422
    assert r_act_bad.json()["error"]["code"] == "curriculum_invalid"
    err_paths = {e["path"] for e in r_act_bad.json()["error"]["details"]["errors"]}
    assert "curriculum.total_credits" in err_paths

    latest_list = {c["curriculum_code"]: c for c in admin_client.get("/v2/admin/curricula").json()["curricula"]}
    assert latest_list[bad_draft_code]["status"] == "draft"


def test_unmapped_curriculum_error_propagates_as_500(admin_app):
    """`CurriculumError` khác (ví dụ thiếu trường `HUS`) không bị đổi mã lỗi mà trả `500 internal_error`."""
    admin_client, _admin = _create_logged_in_user(admin_app, role="admin", prefix="adm.500", ip="198.51.100.91")
    repo: Repository = admin_app.dependency_overrides[get_repo]()

    class _BrokenStore(CurriculumStore):
        def add(self, package: dict[str, Any]) -> dict[str, str]:
            raise CurriculumError("Không tìm thấy trường đại học HUS trong cơ sở dữ liệu.")

    admin_app.dependency_overrides[get_curriculum_store] = lambda: _BrokenStore(repo.engine)
    try:
        r_err = admin_client.post("/v2/admin/curricula", json=_valid_package())
        assert r_err.status_code == 500
        assert r_err.json()["error"]["code"] == "internal_error"
    finally:
        admin_app.dependency_overrides.pop(get_curriculum_store, None)

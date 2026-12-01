"""Kiểm thử tầng bảo mật, chống CSRF và dependency xác thực/phân quyền cho API v2 (AUTH-1, #62)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.api.app import create_app
from src.api.deps import AuthenticatedUser, current_user, get_repo, require_admin
from src.api.serialization import drop_inapplicable_nulls
from src.api.services.auth import (
    SESSION_COOKIE_NAME,
    cookie_secure_enabled,
    generate_session_token,
    hash_ip,
    hash_password,
    hash_token,
    mask_email,
    verify_dummy_password,
    verify_password,
)
from src.data.accounts import AccountStore
from src.data.db.build import scratch_build
from src.data.repository import Repository


@pytest.fixture(scope="module")
def auth_repo():
    with scratch_build(["data/seed"]) as engine:
        yield Repository(engine=engine)


@pytest.fixture()
def auth_app(auth_repo):
    """Ứng dụng gắn thêm các route thử nghiệm cho `current_user` và `require_admin`."""
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: auth_repo

    @app.get("/v2/_test/protected")
    def _protected(user: AuthenticatedUser = Depends(current_user)):  # noqa: B008
        return {"user_id": user.user_id, "role": user.role}

    @app.post("/v2/_test/write")
    def _write_probe(payload: dict):
        return {"ok": True, "payload": payload}

    @app.post("/v1/_test/write")
    def _v1_write_probe(payload: dict):
        return {"ok": True, "payload": payload}

    @app.get("/v2/_test/admin-only")
    def _admin_only(admin: AuthenticatedUser = Depends(require_admin)):  # noqa: B008
        return {"admin_id": admin.user_id}

    return app


def test_password_hashing_and_token_helpers(monkeypatch: pytest.MonkeyPatch):
    hashed = hash_password("mat-khau-du-dai")
    assert hashed.startswith("$argon2id$")
    assert verify_password("mat-khau-du-dai", hashed) is True
    assert verify_password("mat-khau-khac", hashed) is False
    assert verify_password("bat-ky", "khong-phai-hash") is False
    verify_dummy_password("bat-ky")

    t1 = generate_session_token()
    t2 = generate_session_token()
    assert t1 != t2
    assert len(hash_token(t1)) == 64
    assert hash_ip("127.0.0.1") == hash_ip(" 127.0.0.1 ")
    assert len(hash_ip("127.0.0.1") or "") == 64
    assert hash_ip(None) is None
    assert hash_ip("   ") is None

    assert mask_email("SV.Nguyen@HUS.EDU.VN") == "s***@hus.edu.vn"
    assert mask_email("a@hus.edu.vn") == "***@hus.edu.vn"
    assert mask_email("khong-co-a-cong") == "***"

    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    assert cookie_secure_enabled() is True
    monkeypatch.setenv("COOKIE_SECURE", "0")
    assert cookie_secure_enabled() is False


def test_drop_inapplicable_nulls_preserves_v2_profile_null():
    cleaned = drop_inapplicable_nulls({"user": {"email": "a@hus.edu.vn"}, "profile": None, "extra": None})
    assert cleaned == {"user": {"email": "a@hus.edu.vn"}, "profile": None}

    profile_cleaned = drop_inapplicable_nulls(
        {
            "user": {"email": "a@hus.edu.vn"},
            "profile": {"curriculum_code": "HUS-7480113QTD-2022", "cohort_year": None},
        }
    )
    assert "cohort_year" not in profile_cleaned["profile"]


def test_csrf_middleware_blocks_non_json_and_foreign_origin_on_v2(auth_app, monkeypatch: pytest.MonkeyPatch):
    client = TestClient(auth_app, base_url="https://testserver", raise_server_exceptions=False)

    # Form POST (không phải application/json) -> 403 forbidden trước bước validation 422
    r_form = client.post("/v2/_test/write", data={"a": "1"})
    assert r_form.status_code == 403
    assert r_form.json()["error"]["code"] == "forbidden"

    # text/plain cũng bị chặn 403
    r_text = client.post(
        "/v2/_test/write",
        content='{"a": 1}',
        headers={"Content-Type": "text/plain"},
    )
    assert r_text.status_code == 403
    assert r_text.json()["error"]["code"] == "forbidden"

    # Sai Origin hoặc Origin: null -> 403 forbidden
    r_evil = client.post("/v2/_test/write", json={"a": 1}, headers={"Origin": "https://evil.example"})
    assert r_evil.status_code == 403
    assert r_evil.json()["error"]["code"] == "forbidden"

    r_null_origin = client.post("/v2/_test/write", json={"a": 1}, headers={"Origin": "null"})
    assert r_null_origin.status_code == 403
    assert r_null_origin.json()["error"]["code"] == "forbidden"

    # Đúng Origin hoặc không có Origin với application/json; charset=utf-8 -> hợp lệ
    r_same = client.post(
        "/v2/_test/write",
        content='{"a": 1}',
        headers={"Content-Type": "application/json; charset=utf-8", "Origin": "https://testserver"},
    )
    assert r_same.status_code == 200

    monkeypatch.setenv("WEB_ORIGIN", "https://web.ai07.vn")
    assert client.post("/v2/_test/write", json={"a": 1}, headers={"Origin": "https://web.ai07.vn"}).status_code == 200
    assert client.post("/v2/_test/write", json={"a": 1}, headers={"Origin": "https://testserver"}).status_code == 403

    # /v1 không bị middleware CSRF v2 thay đổi
    assert client.post("/v1/_test/write", json={"a": 1}, headers={"Origin": "https://evil.example"}).status_code == 200


def test_current_user_and_require_admin_dependencies(auth_app, auth_repo):
    accounts = AccountStore(auth_repo.engine)
    now = datetime.now(UTC)

    student = accounts.create_user(f"sv.{uuid4().hex[:8]}@hus.edu.vn", hash_password("mat-khau-du-dai"))
    admin = accounts.create_user(f"ad.{uuid4().hex[:8]}@hus.edu.vn", hash_password("mat-khau-du-dai"), role="admin")

    student_tok = generate_session_token()
    admin_tok = generate_session_token()
    expired_tok = generate_session_token()
    accounts.create_session(student["id"], hash_token(student_tok), now + timedelta(days=7))
    accounts.create_session(admin["id"], hash_token(admin_tok), now + timedelta(days=7))
    accounts.create_session(student["id"], hash_token(expired_tok), now + timedelta(days=1))
    with auth_repo.engine.begin() as conn:
        conn.execute(
            text(
                """UPDATE sessions
                   SET created_at = CURRENT_TIMESTAMP - INTERVAL '2 days',
                       expires_at = CURRENT_TIMESTAMP - INTERVAL '1 minute'
                   WHERE token_hash = :t"""
            ),
            {"t": hash_token(expired_tok)},
        )

    client = TestClient(auth_app, base_url="https://testserver", raise_server_exceptions=False)

    # Thiếu cookie -> 401 unauthenticated
    r_no_cookie = client.get("/v2/_test/protected")
    assert r_no_cookie.status_code == 401
    assert r_no_cookie.json()["error"]["code"] == "unauthenticated"

    # Cookie sai hoặc hết hạn -> 401 unauthenticated
    client.cookies.set(SESSION_COOKIE_NAME, "khong-ton-tai")
    r_bad = client.get("/v2/_test/protected")
    assert r_bad.status_code == 401
    assert r_bad.json()["error"]["code"] == "unauthenticated"

    client.cookies.set(SESSION_COOKIE_NAME, expired_tok)
    r_exp = client.get("/v2/_test/protected")
    assert r_exp.status_code == 401
    assert r_exp.json()["error"]["code"] == "unauthenticated"

    # Cookie sinh viên hợp lệ -> qua /protected nhưng bị 403 forbidden ở /admin-only
    client.cookies.set(SESSION_COOKIE_NAME, student_tok)
    r_sv_ok = client.get("/v2/_test/protected")
    assert r_sv_ok.status_code == 200
    assert r_sv_ok.json()["user_id"] == student["user_id"]

    r_sv_admin = client.get("/v2/_test/admin-only")
    assert r_sv_admin.status_code == 403
    assert r_sv_admin.json()["error"]["code"] == "forbidden"

    # Cookie admin -> qua cả /admin-only
    client.cookies.set(SESSION_COOKIE_NAME, admin_tok)
    r_ad_ok = client.get("/v2/_test/admin-only")
    assert r_ad_ok.status_code == 200
    assert r_ad_ok.json()["admin_id"] == admin["user_id"]


def test_create_admin_cli_creates_admin_who_can_login_and_access_admin(auth_app, auth_repo, capsys):
    from tools.create_admin import main as create_admin_main

    admin_email = f"CLI.Admin.{uuid4().hex[:8]}@HUS.EDU.VN"
    admin_password = "cli-admin-mat-khau-du-dai"
    db_url = auth_repo.engine.url.render_as_string(hide_password=False)

    exit_ok = create_admin_main(["--email", f"  {admin_email}  ", "--password", admin_password, "--url", db_url])
    out_ok = capsys.readouterr()
    assert exit_ok == 0
    assert admin_email.lower() in out_ok.out
    assert admin_password not in out_ok.out
    assert admin_password not in out_ok.err

    # Trùng email, sai định dạng email hoặc mật khẩu ngắn -> trả về mã lỗi khác 0
    assert create_admin_main(["--email", admin_email.lower(), "--password", admin_password, "--url", db_url]) == 1
    assert create_admin_main(["--email", "khong-hop-le", "--password", admin_password, "--url", db_url]) == 1
    assert create_admin_main(["--email", f"bad.{uuid4().hex[:6]}@hus.edu.vn", "--password", "ngan", "--url", db_url]) == 1
    capsys.readouterr()

    client = TestClient(auth_app, base_url="https://testserver", raise_server_exceptions=False)
    r_login = client.post("/v2/auth/login", json={"email": admin_email.lower(), "password": admin_password})
    assert r_login.status_code == 200
    assert r_login.json()["user"]["role"] == "admin"

    r_admin = client.get("/v2/_test/admin-only")
    assert r_admin.status_code == 200
    assert r_admin.json()["admin_id"] == r_login.json()["user"]["user_id"]

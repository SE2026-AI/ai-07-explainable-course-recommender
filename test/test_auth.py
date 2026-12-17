"""Kiểm thử tầng bảo mật, chống CSRF và dependency xác thực/phân quyền cho API v2 (AUTH-1, #62)."""
from __future__ import annotations

import hashlib
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from argon2 import PasswordHasher, Type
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
    needs_rehash,
    verify_dummy_password,
    verify_password,
)
from src.data.accounts import AccountStore
from src.data.db.build import scratch_build
from src.data.repository import Repository
from src.data.user_data import UserDataStore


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
    assert hashed.startswith("$argon2id$v=19$m=19456,t=2,p=1$"), "tham số tối thiểu OWASP cho argon2id"
    assert verify_password("mat-khau-du-dai", hashed) is True
    # Hash dựng bằng tham số mặc định cũ (64 MiB, 3 vòng, 4 luồng) vẫn kiểm được.
    old_hash = PasswordHasher(type=Type.ID).hash("mat-khau-du-dai")
    assert verify_password("mat-khau-du-dai", old_hash) is True and needs_rehash(old_hash) is True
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


def test_hash_ip_hmac_and_startup_requires_ip_hash_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("IP_HASH_KEY", "alpha-key-at-least-32-characters-0001")
    h1 = hash_ip("198.51.100.1")
    h2 = hash_ip(" 198.51.100.1 ")
    assert h1 is not None and len(h1) == 64
    assert h1 == h2

    # Đổi khóa -> ra hash khác
    monkeypatch.setenv("IP_HASH_KEY", "beta-key-at-least-32-characters-0002")
    h_diff = hash_ip("198.51.100.1")
    assert h_diff is not None and len(h_diff) == 64
    assert h_diff != h1

    # Khác SHA-256 thuần (không khóa)
    plain_sha256 = hashlib.sha256(b"198.51.100.1").hexdigest()
    assert h1 != plain_sha256
    assert h_diff != plain_sha256

    # Thiếu khóa hoặc khóa ngắn hơn 32 ký tự -> app không khởi động
    app = create_app()
    monkeypatch.delenv("IP_HASH_KEY", raising=False)
    with pytest.raises(RuntimeError, match="IP_HASH_KEY"):
        with TestClient(app):
            pass

    monkeypatch.setenv("IP_HASH_KEY", "short-key-under-32")
    with pytest.raises(RuntimeError, match="IP_HASH_KEY"):
        with TestClient(app):
            pass

    monkeypatch.setenv("IP_HASH_KEY", " " * 32)
    with pytest.raises(RuntimeError, match="IP_HASH_KEY"):
        with TestClient(app):
            pass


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


def test_create_admin_cli_creates_admin_who_can_login_and_access_admin(
    auth_app, auth_repo, capsys, monkeypatch: pytest.MonkeyPatch
):
    import tools.create_admin as create_admin_mod
    from tools.create_admin import main as create_admin_main

    # --password phải bị ẩn khỏi docstring và --help; nhập ẩn bằng getpass là mặc định
    assert "--password" not in (create_admin_mod.__doc__ or "")
    # Tiến trình con chạy UTF-8: trên Windows, stdout qua pipe mặc định là cp1252, in tiếng Việt sẽ lỗi.
    help_proc = subprocess.run(
        [sys.executable, "-m", "tools.create_admin", "--help"],
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
        check=True,
    )
    assert "--password" not in help_proc.stdout
    assert "--password" not in help_proc.stderr

    prompt_email = f"CLI.Getpass.{uuid4().hex[:8]}@HUS.EDU.VN"
    prompt_pw = "cli-getpass-mat-khau-dai"
    db_url = auth_repo.engine.url.render_as_string(hide_password=False)
    monkeypatch.setattr(create_admin_mod.getpass, "getpass", lambda _prompt="": prompt_pw)
    exit_prompt = create_admin_main(["--email", prompt_email, "--url", db_url])
    out_prompt = capsys.readouterr()
    assert exit_prompt == 0
    assert prompt_email.lower() in out_prompt.out
    assert prompt_pw not in out_prompt.out
    assert prompt_pw not in out_prompt.err

    admin_email = f"CLI.Admin.{uuid4().hex[:8]}@HUS.EDU.VN"
    admin_password = "cli-admin-mat-khau-du-dai"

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
    for em, pw in ((prompt_email.lower(), prompt_pw), (admin_email.lower(), admin_password)):
        r_login = client.post("/v2/auth/login", json={"email": em, "password": pw})
        assert r_login.status_code == 200
        assert r_login.json()["user"]["role"] == "admin"

        r_admin = client.get("/v2/_test/admin-only")
        assert r_admin.status_code == 200
        assert r_admin.json()["admin_id"] == r_login.json()["user"]["user_id"]


def _new_client(app, ip: str = "198.51.100.1") -> TestClient:
    return TestClient(
        app,
        base_url="https://testserver",
        client=(ip, 50000),
        raise_server_exceptions=False,
    )


def test_register_cookie_attributes_email_taken_and_validation(auth_app, auth_repo):
    client = _new_client(auth_app, "198.51.100.10")
    raw_email = f"  SV.{uuid4().hex[:8]}@HUS.EDU.VN  "
    expected_email = raw_email.strip().lower()
    password = "mat-khau-dang-ky-du-dai"

    r = client.post("/v2/auth/register", json={"email": raw_email, "password": password})
    assert r.status_code == 201, r.text
    body = r.json()
    user = body["user"]
    assert user["email"] == expected_email
    assert user["role"] == "student"
    assert UUID(user["user_id"])
    assert user["created_at"].endswith("+07:00")
    assert "id" not in user
    assert "password_hash" not in r.text
    assert password not in r.text

    set_cookie = r.headers.get("set-cookie", "")
    assert f"{SESSION_COOKIE_NAME}=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Secure" in set_cookie
    assert "SameSite=lax" in set_cookie.replace("SameSite=Lax", "SameSite=lax")
    assert "Path=/" in set_cookie
    assert "Max-Age=604800" in set_cookie

    raw_cookie = client.cookies.get(SESSION_COOKIE_NAME)
    assert raw_cookie is not None
    with auth_repo.engine.connect() as conn:
        stored_hash = conn.execute(
            text("SELECT s.token_hash FROM sessions s JOIN users u ON u.id = s.user_id WHERE u.email = :e"),
            {"e": expected_email},
        ).scalar()
    assert stored_hash == hash_token(raw_cookie)
    assert stored_hash != raw_cookie

    # Đăng ký lại cùng email (chữ thường hay hoa) -> 409 email_taken
    client2 = _new_client(auth_app, "198.51.100.11")
    r_dup = client2.post("/v2/auth/register", json={"email": expected_email, "password": password})
    assert r_dup.status_code == 409
    assert r_dup.json()["error"]["code"] == "email_taken"
    assert r_dup.json()["error"]["details"] == {}

    # Validation 422 cho email, password và extra="forbid"
    bad_cases = [
        ({"email": "sai-dinh-dang", "password": password}, "email"),
        ({"email": f"ok.{uuid4().hex[:6]}@hus.edu.vn", "password": "ngan"}, "password"),
        ({"email": f"ok.{uuid4().hex[:6]}@hus.edu.vn", "password": "x" * 129}, "password"),
        ({"email": f"ok.{uuid4().hex[:6]}@hus.edu.vn", "password": password, "role": "admin"}, "role"),
    ]
    for payload, expected_field in bad_cases:
        r_422 = client2.post("/v2/auth/register", json=payload)
        assert r_422.status_code == 422, payload
        err = r_422.json()["error"]
        assert err["code"] == "validation_error"
        assert set(err["details"]["fields"]) == {expected_field}


def test_login_invalid_credentials_same_message_and_logout_idempotent(auth_app):
    reg_client = _new_client(auth_app, "198.51.100.20")
    email = f"login.{uuid4().hex[:8]}@hus.edu.vn"
    password = "mat-khau-chuan-123"
    assert reg_client.post("/v2/auth/register", json={"email": email, "password": password}).status_code == 201

    login_client = _new_client(auth_app, "198.51.100.21")
    r_wrong_pass = login_client.post("/v2/auth/login", json={"email": email, "password": "sai-mat-khau-123"})
    r_no_user = login_client.post(
        "/v2/auth/login",
        json={"email": f"missing.{uuid4().hex[:8]}@hus.edu.vn", "password": "sai-mat-khau-123"},
    )
    assert r_wrong_pass.status_code == 401
    assert r_no_user.status_code == 401
    err_wrong = r_wrong_pass.json()["error"]
    err_missing = r_no_user.json()["error"]
    assert err_wrong["code"] == "invalid_credentials"
    assert err_missing["code"] == "invalid_credentials"
    assert err_wrong["message"] == err_missing["message"]
    assert err_wrong["details"] == {} and err_missing["details"] == {}

    # Đăng nhập thành công với email viết hoa/khoảng trắng
    r_ok = login_client.post("/v2/auth/login", json={"email": f"  {email.upper()}  ", "password": password})
    assert r_ok.status_code == 200
    assert r_ok.json()["user"]["email"] == email
    old_cookie = login_client.cookies.get(SESSION_COOKIE_NAME)
    assert old_cookie is not None
    assert login_client.get("/v2/me").status_code == 200

    # Logout xóa phiên và cookie; gọi lại vẫn 204; token cũ không dùng lại được
    r_out = login_client.post("/v2/auth/logout", json={})
    assert r_out.status_code == 204
    assert r_out.text == ""
    assert login_client.post("/v2/auth/logout", json={}).status_code == 204
    assert login_client.get("/v2/me").status_code == 401

    replay_client = _new_client(auth_app, "198.51.100.22")
    replay_client.cookies.set(SESSION_COOKIE_NAME, old_cookie)
    assert replay_client.get("/v2/me").status_code == 401


def test_me_profile_null_and_populated_and_password_change_invalidates_other_sessions(auth_app, auth_repo):
    c1 = _new_client(auth_app, "198.51.100.30")
    c2 = _new_client(auth_app, "198.51.100.31")
    email = f"me.{uuid4().hex[:8]}@hus.edu.vn"
    old_pw = "mat-khau-cu-123"
    new_pw = "mat-khau-moi-456"

    r_reg = c1.post("/v2/auth/register", json={"email": email, "password": old_pw})
    assert r_reg.status_code == 201

    # Chưa chọn khung -> profile là null trong JSON
    r_me_empty = c1.get("/v2/me")
    assert r_me_empty.status_code == 200
    assert r_me_empty.json()["profile"] is None
    assert ('"profile":null' in r_me_empty.text) or ('"profile": null' in r_me_empty.text)

    # Lưu hồ sơ không cohort_year -> trường cohort_year vắng mặt trong JSON (§6.4)
    accounts = AccountStore(auth_repo.engine)
    user_row = accounts.user_by_email(email)
    user_store = UserDataStore(auth_repo.engine)
    user_store.save_profile(user_row["id"], "HUS-7480113QTD-2022", cohort_year=None)
    r_me_no_cohort = c1.get("/v2/me")
    assert r_me_no_cohort.status_code == 200
    prof_json = r_me_no_cohort.json()["profile"]
    assert prof_json["curriculum_code"] == "HUS-7480113QTD-2022"
    assert "cohort_year" not in prof_json
    assert prof_json["updated_at"].endswith("+07:00")

    user_store.save_profile(user_row["id"], "HUS-7480113QTD-2022", cohort_year=2024)
    assert c1.get("/v2/me").json()["profile"]["cohort_year"] == 2024

    # Tạo phiên thứ 2 (c2) rồi đổi mật khẩu trên c1
    assert c2.post("/v2/auth/login", json={"email": email, "password": old_pw}).status_code == 200
    assert c2.get("/v2/me").status_code == 200

    # Sai current_password -> 401 invalid_credentials, phiên c2 vẫn sống
    r_bad_pw = c1.post("/v2/me/password", json={"current_password": "sai-mat-khau-cu", "new_password": new_pw})
    assert r_bad_pw.status_code == 401
    assert r_bad_pw.json()["error"]["code"] == "invalid_credentials"
    assert c2.get("/v2/me").status_code == 200

    # Đổi mật khẩu thành công -> c1 còn sống, c2 mất phiên, đăng nhập mật khẩu mới được
    r_ok_pw = c1.post("/v2/me/password", json={"current_password": old_pw, "new_password": new_pw})
    assert r_ok_pw.status_code == 204
    assert c1.get("/v2/me").status_code == 200
    r_c2_after = c2.get("/v2/me")
    assert r_c2_after.status_code == 401
    assert r_c2_after.json()["error"]["code"] == "unauthenticated"

    c3 = _new_client(auth_app, "198.51.100.32")
    assert c3.post("/v2/auth/login", json={"email": email, "password": old_pw}).status_code == 401
    assert c3.post("/v2/auth/login", json={"email": email, "password": new_pw}).status_code == 200


def test_delete_me_cascades_all_user_data_and_protects_last_admin(auth_app, auth_repo):
    client = _new_client(auth_app, "198.51.100.40")
    email = f"del.{uuid4().hex[:8]}@hus.edu.vn"
    password = "mat-khau-xoa-123"
    assert client.post("/v2/auth/register", json={"email": email, "password": password}).status_code == 201

    accounts = AccountStore(auth_repo.engine)
    user = accounts.user_by_email(email)
    uid = user["id"]
    user_store = UserDataStore(auth_repo.engine)
    user_store.save_profile(uid, "HUS-7480113QTD-2022", cohort_year=2024)
    user_store.save_transcript(uid, 1, [{"course_code": "PHI1006", "semester": 1, "score": 8.0}])
    user_store.save_plan(uid, 2, ["MAT2400", "MAT2501"])
    with user_store.transaction() as conn:
        user_store.save_plan(uid, 2, ["MAT2400"], expected_version=1, conn=conn)
        user_store.add_undo_snapshot(
            uid, 2, hash_token("u-del-test"), 1, 2, ["MAT2501"], datetime.now(UTC) + timedelta(seconds=300), conn=conn
        )

    # Ghi thêm login_attempts cho chính email bị xóa và một email khác để kiểm tra DELETE /v2/me dọn đúng phạm vi
    other_email = f"keep.{uuid4().hex[:8]}@hus.edu.vn"
    assert (
        _new_client(auth_app, "198.51.100.49")
        .post("/v2/auth/login", json={"email": email, "password": "sai-mat-khau-truoc-xoa"})
        .status_code
        == 401
    )
    assert (
        _new_client(auth_app, "198.51.100.48")
        .post("/v2/auth/login", json={"email": other_email, "password": "sai-mat-khau-giu-lai"})
        .status_code
        == 401
    )
    with auth_repo.engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM login_attempts WHERE email = :e"), {"e": email}).scalar() >= 1
        other_before = conn.execute(
            text("SELECT COUNT(*) FROM login_attempts WHERE email = :e"),
            {"e": other_email},
        ).scalar()
        assert other_before >= 1

    # Sai mật khẩu -> 401 invalid_credentials, không xóa tài khoản
    r_bad = client.request("DELETE", "/v2/me", json={"password": "sai-mat-khau-123"})
    assert r_bad.status_code == 401
    assert r_bad.json()["error"]["code"] == "invalid_credentials"
    assert accounts.user_by_id(uid) is not None

    # Đúng mật khẩu -> 204, xóa sạch dữ liệu, login_attempts của email này và cookie; email khác vẫn còn
    r_del = client.request("DELETE", "/v2/me", json={"password": password})
    assert r_del.status_code == 204
    assert client.get("/v2/me").status_code == 401
    with auth_repo.engine.connect() as conn:
        for table_sql in [
            "SELECT COUNT(*) FROM users WHERE id = :u",
            "SELECT COUNT(*) FROM sessions WHERE user_id = :u",
            "SELECT COUNT(*) FROM student_profiles WHERE user_id = :u",
            "SELECT COUNT(*) FROM transcript_results WHERE user_id = :u",
            "SELECT COUNT(*) FROM study_plans WHERE user_id = :u",
        ]:
            assert conn.execute(text(table_sql), {"u": uid}).scalar() == 0
        assert conn.execute(text("SELECT COUNT(*) FROM login_attempts WHERE email = :e"), {"e": email}).scalar() == 0
        assert (
            conn.execute(text("SELECT COUNT(*) FROM login_attempts WHERE email = :e"), {"e": other_email}).scalar()
            == other_before
        )

    # Admin cuối cùng tự xóa -> 409 last_admin
    with auth_repo.engine.begin() as conn:
        conn.execute(text("DELETE FROM users WHERE role = 'admin'"))
    sole_admin_pw = "admin-duy-nhat-123"
    sole_admin_email = f"soleadmin.{uuid4().hex[:8]}@hus.edu.vn"
    accounts.create_user(sole_admin_email, hash_password(sole_admin_pw), role="admin")

    admin_client = _new_client(auth_app, "198.51.100.41")
    assert admin_client.post("/v2/auth/login", json={"email": sole_admin_email, "password": sole_admin_pw}).status_code == 200
    r_last = admin_client.request("DELETE", "/v2/me", json={"password": sole_admin_pw})
    assert r_last.status_code == 409
    assert r_last.json()["error"]["code"] == "last_admin"


def test_login_rate_limit_429_and_privacy_no_secret_in_logs_or_responses(auth_app, caplog):
    caplog.set_level(logging.DEBUG)
    reg_client = _new_client(auth_app, "198.51.100.50")
    email = f"priv.{uuid4().hex[:8]}@hus.edu.vn"
    secret_pw = "MatKhauBiMatTuyetDoi_123"
    new_secret_pw = "MatKhauMoiBiMat_456"

    r_reg = reg_client.post("/v2/auth/register", json={"email": email, "password": secret_pw})
    assert r_reg.status_code == 201
    reg_cookie = reg_client.cookies.get(SESSION_COOKIE_NAME)
    assert reg_cookie is not None

    # 5 lần đăng nhập sai từ 5 IP khác nhau -> lần thứ 6 dù gõ đúng vẫn 429 too_many_attempts
    for idx in range(5):
        c_fail = _new_client(auth_app, f"198.51.101.{10 + idx}")
        r_fail = c_fail.post("/v2/auth/login", json={"email": email, "password": "sai-mat-khau-123"})
        assert r_fail.status_code == 401

    c_blocked = _new_client(auth_app, "198.51.101.99")
    r_429 = c_blocked.post("/v2/auth/login", json={"email": email, "password": secret_pw})
    assert r_429.status_code == 429
    err_429 = r_429.json()["error"]
    assert err_429["code"] == "too_many_attempts"
    assert isinstance(err_429["details"].get("retry_after_seconds"), int)
    assert 1 <= err_429["details"]["retry_after_seconds"] <= 900

    # Đổi mật khẩu và xóa tài khoản trên một tài khoản chưa bị khóa để kiểm tra toàn bộ log không rò rỉ bí mật
    clean_client = _new_client(auth_app, "198.51.100.51")
    clean_email = f"priv2.{uuid4().hex[:8]}@hus.edu.vn"
    assert clean_client.post("/v2/auth/register", json={"email": clean_email, "password": secret_pw}).status_code == 201
    clean_cookie = clean_client.cookies.get(SESSION_COOKIE_NAME)
    assert clean_cookie is not None

    assert clean_client.post(
        "/v2/me/password",
        json={"current_password": secret_pw, "new_password": new_secret_pw},
    ).status_code == 204
    assert clean_client.request("DELETE", "/v2/me", json={"password": new_secret_pw}).status_code == 204

    # Kích hoạt thêm lỗi 401/403/422/500 kèm Bearer Authorization + cookie + password trong body để xác minh log an toàn
    @auth_app.post("/v2/_test/crash")
    def _crash_probe(payload: dict):
        raise RuntimeError("synthetic boom without leaking request payload")

    bearer_secret = "SecretBearerTokenValue_999"
    clean_client.post(
        "/v2/_test/crash",
        json={"password": secret_pw, "results": [{"course_code": "MAT2400", "semester": 1, "score": 8.0}]},
        headers={"Authorization": f"Bearer {bearer_secret}", "Cookie": f"{SESSION_COOKIE_NAME}={reg_cookie}"},
    )
    clean_client.post(
        "/v2/me/password",
        json={"current_password": secret_pw, "new_password": "ngan"},
        headers={"Authorization": f"Bearer {bearer_secret}"},
    )

    logs_text = caplog.text
    assert secret_pw not in logs_text
    assert new_secret_pw not in logs_text
    assert reg_cookie not in logs_text
    assert clean_cookie not in logs_text
    assert bearer_secret not in logs_text
    assert "MAT2400" not in logs_text
    assert email not in logs_text
    assert clean_email not in logs_text
    assert mask_email(email) in logs_text
    assert mask_email(clean_email) in logs_text


def test_login_rate_limit_by_ip_and_csrf_on_auth_endpoints(auth_app):
    # Chặn theo IP qua HTTP dù đổi email khác nhau mỗi lần
    shared_ip_client = _new_client(auth_app, "198.51.102.77")
    valid_email = f"ipok.{uuid4().hex[:8]}@hus.edu.vn"
    valid_pw = "mat-khau-ip-dung-123"
    assert _new_client(auth_app, "198.51.102.78").post(
        "/v2/auth/register", json={"email": valid_email, "password": valid_pw}
    ).status_code == 201

    for idx in range(5):
        r_fail = shared_ip_client.post(
            "/v2/auth/login",
            json={"email": f"wrong{idx}.{uuid4().hex[:6]}@hus.edu.vn", "password": "sai-mat-khau-123"},
        )
        assert r_fail.status_code == 401

    r_blocked_ip = shared_ip_client.post("/v2/auth/login", json={"email": valid_email, "password": valid_pw})
    assert r_blocked_ip.status_code == 429
    assert r_blocked_ip.json()["error"]["code"] == "too_many_attempts"

    # Kiểm tra CSRF trên các endpoint /v2/auth/* và /v2/me*
    csrf_client = _new_client(auth_app, "198.51.102.79")
    assert csrf_client.post("/v2/auth/login", json={"email": valid_email, "password": valid_pw}).status_code == 200
    assert csrf_client.post(
        "/v2/me/password",
        data={"current_password": valid_pw, "new_password": "new-pass-1234"},
    ).status_code == 403
    assert csrf_client.post(
        "/v2/auth/logout", json={}, headers={"Origin": "https://attacker.example"}
    ).status_code == 403
    assert csrf_client.request(
        "DELETE", "/v2/me", json={"password": valid_pw}, headers={"Origin": "https://attacker.example"}
    ).status_code == 403


def test_cookie_secure_startup_warning_outside_dev(monkeypatch: pytest.MonkeyPatch, caplog):
    caplog.set_level(logging.WARNING)

    # Mặc định COOKIE_SECURE bật -> không cảnh báo
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    with TestClient(create_app()):
        pass
    assert "COOKIE_SECURE" not in caplog.text

    # COOKIE_SECURE=0 với APP_ENV=dev -> không cảnh báo
    caplog.clear()
    monkeypatch.setenv("COOKIE_SECURE", "0")
    monkeypatch.setenv("APP_ENV", "dev")
    with TestClient(create_app()):
        pass
    assert "COOKIE_SECURE" not in caplog.text

    # COOKIE_SECURE=0 ngoài môi trường dev (unset hoặc production) -> phải ghi WARNING
    for env_val in (None, "production"):
        caplog.clear()
        if env_val is None:
            monkeypatch.delenv("APP_ENV", raising=False)
        else:
            monkeypatch.setenv("APP_ENV", env_val)
        with TestClient(create_app()):
            pass
        assert "COOKIE_SECURE" in caplog.text


def test_client_ip_ignores_x_forwarded_for_and_x_real_ip(auth_app, auth_repo):
    real_ip = "198.51.103.50"
    email = f"xff.{uuid4().hex[:8]}@hus.edu.vn"
    pw = "mat-khau-xff-123"
    assert _new_client(auth_app, "198.51.103.51").post(
        "/v2/auth/register", json={"email": email, "password": pw}
    ).status_code == 201

    c = _new_client(auth_app, real_ip)
    for idx in range(5):
        r = c.post(
            "/v2/auth/login",
            json={"email": f"spoof{idx}.{uuid4().hex[:6]}@hus.edu.vn", "password": "sai-mat-khau-123"},
            headers={"X-Forwarded-For": f"203.0.113.{10 + idx}", "X-Real-IP": f"203.0.113.{20 + idx}"},
        )
        assert r.status_code == 401

    # Dù giả mạo IP khác trong X-Forwarded-For / X-Real-IP, IP thật vẫn bị khóa theo request.client.host
    r_blocked = c.post(
        "/v2/auth/login",
        json={"email": email, "password": pw},
        headers={"X-Forwarded-For": "203.0.113.99", "X-Real-IP": "203.0.113.100"},
    )
    assert r_blocked.status_code == 429
    assert r_blocked.json()["error"]["code"] == "too_many_attempts"

    with auth_repo.engine.connect() as conn:
        rows = conn.execute(
            text("SELECT COUNT(*) FROM login_attempts WHERE ip_hash = :ip"),
            {"ip": hash_ip(real_ip)},
        ).scalar()
        spoofed = conn.execute(
            text("SELECT COUNT(*) FROM login_attempts WHERE ip_hash = :ip"),
            {"ip": hash_ip("203.0.113.10")},
        ).scalar()
    assert rows == 5
    assert spoofed == 0


def test_me_password_and_delete_rate_limit_429_does_not_lock_other_users(auth_app):
    # Cố tình dùng chung 1 địa chỉ IP NAT cho nhiều user để đảm bảo giới hạn theo tài khoản không khóa nhầm người khác
    shared_nat_ip = "198.51.104.10"
    pw = "mat-khau-chung-123"
    new_pw = "mat-khau-moi-456"

    c_a = _new_client(auth_app, shared_nat_ip)
    c_b = _new_client(auth_app, shared_nat_ip)
    c_c = _new_client(auth_app, shared_nat_ip)
    c_d = _new_client(auth_app, shared_nat_ip)

    email_a = f"rla.{uuid4().hex[:8]}@hus.edu.vn"
    email_b = f"rlb.{uuid4().hex[:8]}@hus.edu.vn"
    email_c = f"rlc.{uuid4().hex[:8]}@hus.edu.vn"
    email_d = f"rld.{uuid4().hex[:8]}@hus.edu.vn"

    for c, em in ((c_a, email_a), (c_b, email_b), (c_c, email_c), (c_d, email_d)):
        assert c.post("/v2/auth/register", json={"email": em, "password": pw}).status_code == 201

    # User A sai mật khẩu 5 lần ở POST /v2/me/password -> lần thứ 6 (kể cả đúng) trả 429 cho cả /password và DELETE /v2/me
    for _ in range(5):
        r_bad = c_a.post("/v2/me/password", json={"current_password": "sai-mat-khau-cu", "new_password": new_pw})
        assert r_bad.status_code == 401
        assert r_bad.json()["error"]["code"] == "invalid_credentials"

    r_pw_429 = c_a.post("/v2/me/password", json={"current_password": pw, "new_password": new_pw})
    assert r_pw_429.status_code == 429
    assert r_pw_429.json()["error"]["code"] == "too_many_attempts"
    assert 1 <= r_pw_429.json()["error"]["details"]["retry_after_seconds"] <= 900

    r_del_blocked = c_a.request("DELETE", "/v2/me", json={"password": pw})
    assert r_del_blocked.status_code == 429
    assert r_del_blocked.json()["error"]["code"] == "too_many_attempts"

    # Người dùng khác trên cùng IP NAT KHÔNG bị khóa nhầm (đổi mật khẩu, xóa tài khoản và login đều bình thường)
    assert c_b.post("/v2/me/password", json={"current_password": pw, "new_password": new_pw}).status_code == 204
    assert _new_client(auth_app, shared_nat_ip).post(
        "/v2/auth/login", json={"email": email_b, "password": new_pw}
    ).status_code == 200
    assert c_c.request("DELETE", "/v2/me", json={"password": pw}).status_code == 204

    # Ngược lại: sai 5 lần ở DELETE /v2/me cũng khóa DELETE /v2/me với 429 too_many_attempts
    for _ in range(5):
        assert c_d.request("DELETE", "/v2/me", json={"password": "sai-mat-khau-xoa"}).status_code == 401
    r_d_429 = c_d.request("DELETE", "/v2/me", json={"password": pw})
    assert r_d_429.status_code == 429
    assert r_d_429.json()["error"]["code"] == "too_many_attempts"
    assert 1 <= r_d_429.json()["error"]["details"]["retry_after_seconds"] <= 900

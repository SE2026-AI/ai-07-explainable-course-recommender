"""Kiểm thử kho dữ liệu tài khoản, phiên đăng nhập và giới hạn đăng nhập sai `src/data/accounts.py` (AUTH-1, #62)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from src.data.accounts import AccountStore, EmailTakenError, LastAdminError, normalize_email
from src.data.db.build import scratch_build
from src.data.user_data import UserDataStore


@pytest.fixture(scope="module")
def engine():
    with scratch_build(["data/seed"]) as eng:
        yield eng


@pytest.fixture()
def store(engine):
    return AccountStore(engine)


def _unique_email(prefix: str = "sv") -> str:
    return f"{prefix}.{uuid4().hex[:10]}@hus.edu.vn"


def test_create_and_lookup_user_normalizes_email(store):
    raw = f"  SV.{uuid4().hex[:8]}@HUS.EDU.VN  "
    user = store.create_user(raw, "hash-placeholder")
    expected_email = normalize_email(raw)
    assert user["email"] == expected_email
    assert user["role"] == "student"
    assert "password_hash" not in user

    assert store.user_by_email(raw.upper())["user_id"] == user["user_id"]
    assert store.user_by_public_id(user["user_id"])["id"] == user["id"]
    assert store.user_by_id(user["id"])["email"] == expected_email

    creds = store.credentials_by_email(f" {expected_email.upper()} ")
    assert creds is not None and creds["password_hash"] == "hash-placeholder"


def test_duplicate_email_after_normalization_raises_email_taken(store):
    email = _unique_email()
    store.create_user(email, "h1")
    with pytest.raises(EmailTakenError):
        store.create_user(f"  {email.upper()}  ", "h2")


def test_session_lifecycle_and_password_update(store):
    user = store.create_user(_unique_email(), "h-old")
    now = datetime.now(UTC)
    t_keep = f"keep-{uuid4().hex}"
    t_other = f"other-{uuid4().hex}"
    t_expired = f"exp-{uuid4().hex}"

    store.create_session(user["id"], t_keep, now + timedelta(days=7))
    store.create_session(user["id"], t_other, now + timedelta(days=7))
    store.create_session(user["id"], t_expired, now + timedelta(seconds=10))

    assert store.user_by_session_token(t_keep, now=now)["user_id"] == user["user_id"]
    assert store.user_by_session_token(t_expired, now=now + timedelta(seconds=11)) is None

    store.update_password(user["id"], "h-new", keep_token_hash=t_keep)
    assert store.credentials_by_id(user["id"])["password_hash"] == "h-new"
    assert store.user_by_session_token(t_keep, now=now) is not None
    assert store.user_by_session_token(t_other, now=now) is None

    assert store.delete_session(t_keep) is True
    assert store.user_by_session_token(t_keep, now=now) is None
    assert store.delete_session(t_keep) is False


def test_delete_user_cascades_and_blocks_last_admin(engine, store):
    user_store = UserDataStore(engine)
    admin1 = store.create_user(_unique_email("admin"), "h-a1", role="admin")
    # Tạo thêm sinh viên có đầy đủ dữ liệu v2 để kiểm tra xóa sạch theo CASCADE
    student = store.create_user(_unique_email("sv"), "h-sv")
    store.create_session(student["id"], f"s-{uuid4().hex}", datetime.now(UTC) + timedelta(days=7))
    user_store.save_profile(student["id"], "HUS-7480113QTD-2022", cohort_year=2024)
    user_store.save_transcript(student["id"], 1, [{"course_code": "PHI1006", "semester": 1, "score": 8.0}])
    user_store.save_plan(student["id"], 2, ["MAT2400"])

    other_email = _unique_email("keep")
    store.record_login_attempt(student["email"], "iphash-sv", succeeded=False)
    store.record_login_attempt(other_email, "iphash-other", succeeded=False)

    assert store.delete_user(student["id"]) is True
    assert store.user_by_id(student["id"]) is None
    assert user_store.profile(student["id"]) is None
    assert user_store.plans(student["id"]) == []
    with engine.connect() as c:
        assert c.execute(
            text("SELECT COUNT(*) FROM login_attempts WHERE email = :e"),
            {"e": student["email"]},
        ).scalar() == 0
        assert c.execute(
            text("SELECT COUNT(*) FROM login_attempts WHERE email = :e"),
            {"e": other_email},
        ).scalar() == 1

    # Nếu chỉ còn đúng 1 admin trong DB thì không được tự xóa
    with engine.begin() as c:
        c.execute(text("DELETE FROM users WHERE role = 'admin' AND id <> :id"), {"id": admin1["id"]})
    with pytest.raises(LastAdminError):
        store.delete_user(admin1["id"])

    # Khi có 2 admin thì xóa được 1 admin
    admin2 = store.create_user(_unique_email("admin2"), "h-a2", role="admin")
    assert store.delete_user(admin2["id"]) is True
    with pytest.raises(LastAdminError):
        store.delete_user(admin1["id"])


def test_login_rate_limit_by_email_ip_and_retention_cleanup(engine, store):
    t0 = datetime.now(UTC)
    email_a = _unique_email("ratea")
    email_b = _unique_email("rateb")
    ip_1 = f"ip1-{uuid4().hex}"
    ip_2 = f"ip2-{uuid4().hex}"

    # 1 bản ghi cũ hơn 1 ngày phải bị dọn khi ghi lần mới
    store.record_login_attempt(email_a, ip_1, succeeded=False, now=t0 - timedelta(days=1, minutes=5))
    store.record_login_attempt(email_a, ip_1, succeeded=True, now=t0)
    with engine.connect() as c:
        old_count = c.execute(
            text("SELECT COUNT(*) FROM login_attempts WHERE email = :e AND succeeded IS FALSE"),
            {"e": email_a},
        ).scalar()
    assert old_count == 0

    # Thử sai 5 lần trong 15 phút (theo email với các IP khác nhau)
    for idx in range(5):
        assert store.rate_limit_status(email_a, f"other-{idx}-{uuid4().hex}", now=t0) is None
        store.record_login_attempt(email_a, f"other-{idx}-{uuid4().hex}", succeeded=False, now=t0 + timedelta(seconds=idx * 10))

    retry_email = store.rate_limit_status(email_a, f"fresh-{uuid4().hex}", now=t0 + timedelta(seconds=50))
    assert retry_email is not None and 840 <= retry_email <= 900

    # Hết 15 phút kể từ lần đầu thì không còn đủ 5 lần sai trong cửa sổ
    assert store.rate_limit_status(email_a, f"fresh-{uuid4().hex}", now=t0 + timedelta(minutes=15)) is None

    # Khóa theo IP dù đổi email khác
    for idx in range(5):
        store.record_login_attempt(f"diff-{idx}-{uuid4().hex}@hus.edu.vn", ip_2, succeeded=False, now=t0)
    retry_ip = store.rate_limit_status(email_b, ip_2, now=t0 + timedelta(seconds=5))
    assert retry_ip is not None and retry_ip >= 890


def test_purge_expired_sessions_runs_on_create_session_and_respects_boundary(engine, store):
    t0 = datetime.now(UTC)
    t_purge = t0 + timedelta(seconds=20)
    user_old = store.create_user(_unique_email("sessold"), "h1")
    user_active = store.create_user(_unique_email("sessact"), "h2")

    tok_past = f"past-{uuid4().hex}"
    tok_boundary = f"eq-{uuid4().hex}"
    tok_future = f"fut-{uuid4().hex}"
    tok_new = f"new-{uuid4().hex}"

    # Tạo 3 phiên hợp lệ lúc t0 (khớp ràng buộc ck_sessions_expiry: expires_at > created_at)
    store.create_session(user_old["id"], tok_past, t0 + timedelta(seconds=10), now=t0)
    store.create_session(user_old["id"], tok_boundary, t_purge, now=t0)
    store.create_session(user_active["id"], tok_future, t0 + timedelta(days=7), now=t0)

    # Gọi create_session tại mốc t_purge phải dọn cả phiên hết hạn và đúng biên (expires_at <= t_purge)
    store.create_session(user_active["id"], tok_new, t_purge + timedelta(days=7), now=t_purge)
    with engine.connect() as c:
        remaining = {
            r[0]
            for r in c.execute(
                text("SELECT token_hash FROM sessions WHERE token_hash IN (:a, :b, :c, :d)"),
                {"a": tok_past, "b": tok_boundary, "c": tok_future, "d": tok_new},
            ).all()
        }
    assert remaining == {tok_future, tok_new}

    # Khi qua hạn (+8 ngày), gọi trực tiếp purge_expired_sessions sẽ dọn cả tok_future và tok_new
    purged = store.purge_expired_sessions(now=t0 + timedelta(days=8))
    assert purged >= 2
    assert store.user_by_session_token(tok_future, now=t0) is None
    assert store.user_by_session_token(tok_new, now=t0) is None

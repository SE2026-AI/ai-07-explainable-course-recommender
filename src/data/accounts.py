"""Đọc và ghi tài khoản, phiên đăng nhập và giới hạn thử đăng nhập của v2 (AUTH-1, #62).

Cùng tầng với `repository.py` và `user_data.py`: toàn bộ SQL nằm ở đây; tầng API không viết SQL trực tiếp.
Mọi thao tác email đều chuẩn hóa (`strip().lower()`) trước khi truy vấn hoặc ghi xuống cơ sở dữ liệu để
khớp ràng buộc `ck_users_email_normalized` trong `src/data/db/schema.py`.
"""
from __future__ import annotations

import math
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

MAX_LOGIN_FAILURES = 5
LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_ATTEMPT_RETENTION = timedelta(days=1)


class EmailTakenError(Exception):
    """Email đã tồn tại trong bảng `users` (hợp đồng v2 mục 4, `email_taken`)."""


class LastAdminError(Exception):
    """Admin cuối cùng không thể tự xóa tài khoản (hợp đồng v2 mục 4 và 6.5, `last_admin`)."""


def normalize_email(email: str) -> str:
    """Chuẩn hóa email theo hợp đồng v2 mục 2.1: bỏ khoảng trắng hai đầu và đổi về chữ thường."""
    return email.strip().lower()


def _public_user(row: Any) -> dict[str, Any]:
    """Chuyển dòng `users` sang dict an toàn cho tầng API (không chứa `password_hash`)."""
    return {
        "id": int(row.id),
        "user_id": str(row.public_id),
        "email": str(row.email),
        "role": str(row.role),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _is_unique_violation(exc: IntegrityError) -> bool:
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return sqlstate == "23505" or "uq_users_email" in str(exc)


class AccountStore:
    """Kho dữ liệu tài khoản và phiên đăng nhập dùng SQLAlchemy Core + PostgreSQL."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine

    @contextmanager
    def transaction(self):
        """Một transaction cho nhiều thao tác: commit khi thoát khối, rollback khi có lỗi."""
        with self.engine.begin() as conn:
            yield conn

    @contextmanager
    def _use(self, conn: Any):
        if conn is not None:
            yield conn
        else:
            with self.engine.begin() as own:
                yield own

    # ---------------- Tài khoản ----------------
    def create_user(
        self,
        email: str,
        password_hash: str,
        role: str = "student",
        conn: Any = None,
    ) -> dict[str, Any]:
        """Tạo tài khoản mới với email đã chuẩn hóa. Trùng email -> `EmailTakenError`."""
        clean_email = normalize_email(email)
        try:
            with self._use(conn) as c:
                row = c.execute(
                    text(
                        """INSERT INTO users (email, password_hash, role)
                           VALUES (:e, :p, :r)
                           RETURNING id, public_id, email, role, created_at, updated_at"""
                    ),
                    {"e": clean_email, "p": password_hash, "r": role},
                ).first()
        except IntegrityError as exc:
            if _is_unique_violation(exc):
                raise EmailTakenError(clean_email) from exc
            raise
        return _public_user(row)

    def user_by_id(self, user_id: int, conn: Any = None) -> dict[str, Any] | None:
        """Lấy thông tin công khai tài khoản theo khóa nội bộ `users.id`."""
        with self._use(conn) as c:
            row = c.execute(
                text("SELECT id, public_id, email, role, created_at, updated_at FROM users WHERE id = :u"),
                {"u": user_id},
            ).first()
        return None if row is None else _public_user(row)

    def user_by_public_id(self, public_id: str, conn: Any = None) -> dict[str, Any] | None:
        """Lấy thông tin công khai tài khoản theo UUID `public_id`."""
        with self._use(conn) as c:
            row = c.execute(
                text("SELECT id, public_id, email, role, created_at, updated_at FROM users WHERE public_id = :pid"),
                {"pid": str(public_id)},
            ).first()
        return None if row is None else _public_user(row)

    def user_by_email(self, email: str, conn: Any = None) -> dict[str, Any] | None:
        """Lấy thông tin công khai tài khoản theo email đã chuẩn hóa."""
        clean_email = normalize_email(email)
        with self._use(conn) as c:
            row = c.execute(
                text("SELECT id, public_id, email, role, created_at, updated_at FROM users WHERE email = :e"),
                {"e": clean_email},
            ).first()
        return None if row is None else _public_user(row)

    def credentials_by_email(self, email: str, conn: Any = None) -> dict[str, Any] | None:
        """Lấy tài khoản kèm `password_hash` theo email để kiểm tra đăng nhập."""
        clean_email = normalize_email(email)
        with self._use(conn) as c:
            row = c.execute(
                text(
                    """SELECT id, public_id, email, role, password_hash, created_at, updated_at
                       FROM users WHERE email = :e"""
                ),
                {"e": clean_email},
            ).first()
        return None if row is None else {**_public_user(row), "password_hash": str(row.password_hash)}

    def credentials_by_id(self, user_id: int, conn: Any = None) -> dict[str, Any] | None:
        """Lấy tài khoản kèm `password_hash` theo `users.id` để xác thực đổi/xóa tài khoản."""
        with self._use(conn) as c:
            row = c.execute(
                text(
                    """SELECT id, public_id, email, role, password_hash, created_at, updated_at
                       FROM users WHERE id = :u"""
                ),
                {"u": user_id},
            ).first()
        return None if row is None else {**_public_user(row), "password_hash": str(row.password_hash)}

    def update_password(
        self,
        user_id: int,
        password_hash: str,
        keep_token_hash: str | None = None,
        conn: Any = None,
    ) -> None:
        """Cập nhật mật khẩu và xóa các phiên liên quan (`keep_token_hash` giữ lại nếu có)."""
        with self._use(conn) as c:
            c.execute(
                text("UPDATE users SET password_hash = :p, updated_at = CURRENT_TIMESTAMP WHERE id = :u"),
                {"u": user_id, "p": password_hash},
            )
            if keep_token_hash is not None:
                self.delete_other_sessions(user_id, keep_token_hash, conn=c)
            else:
                self.delete_all_sessions(user_id, conn=c)

    def delete_user(self, user_id: int, conn: Any = None) -> bool:
        """Xóa tài khoản (CASCADE xóa phiên, hồ sơ, bảng điểm, kế hoạch) và dọn `login_attempts` của email đó.

        Khóa các dòng admin trước khi đếm để chặn điều kiện tranh chấp khi hai admin cùng tự xóa.
        Admin cuối cùng -> `LastAdminError`.
        """
        with self._use(conn) as c:
            admin_ids = [
                int(r.id)
                for r in c.execute(text("SELECT id FROM users WHERE role = 'admin' ORDER BY id FOR UPDATE")).all()
            ]
            row = c.execute(
                text("SELECT id, email, role FROM users WHERE id = :u FOR UPDATE"),
                {"u": user_id},
            ).first()
            if row is None:
                return False
            if row.role == "admin" and len(admin_ids) <= 1:
                raise LastAdminError("Không thể xóa tài khoản quản trị viên cuối cùng.")
            clean_email = normalize_email(str(row.email))
            c.execute(text("DELETE FROM login_attempts WHERE email = :e"), {"e": clean_email})
            deleted = c.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id}).rowcount
            return bool(deleted)

    # ---------------- Phiên đăng nhập ----------------
    def create_session(
        self,
        user_id: int,
        token_hash: str,
        expires_at: datetime,
        now: datetime | None = None,
        conn: Any = None,
    ) -> dict[str, Any]:
        """Lưu SHA-256 của cookie phiên vào bảng `sessions` (hợp đồng v2 mục 2.2) và dọn phiên hết hạn."""
        with self._use(conn) as c:
            row = c.execute(
                text(
                    """INSERT INTO sessions (user_id, token_hash, expires_at)
                       VALUES (:u, :t, :exp)
                       RETURNING id, user_id, token_hash, created_at, expires_at"""
                ),
                {"u": user_id, "t": token_hash, "exp": expires_at},
            ).first()
            self.purge_expired_sessions(now=now, conn=c)
        return {
            "session_id": int(row.id),
            "user_id": int(row.user_id),
            "token_hash": str(row.token_hash),
            "created_at": row.created_at,
            "expires_at": row.expires_at,
        }

    def user_by_session_token(
        self,
        token_hash: str,
        now: datetime | None = None,
        conn: Any = None,
    ) -> dict[str, Any] | None:
        """Tra người dùng đang có phiên hợp lệ (chưa hết hạn) từ `token_hash`."""
        with self._use(conn) as c:
            row = c.execute(
                text(
                    """SELECT u.id, u.public_id, u.email, u.role, u.created_at, u.updated_at
                       FROM sessions s
                       JOIN users u ON u.id = s.user_id
                       WHERE s.token_hash = :t
                         AND s.expires_at > COALESCE(CAST(:now AS TIMESTAMPTZ), CURRENT_TIMESTAMP)"""
                ),
                {"t": token_hash, "now": now},
            ).first()
        return None if row is None else _public_user(row)

    def delete_session(self, token_hash: str, conn: Any = None) -> bool:
        """Xóa một phiên đăng nhập theo `token_hash`."""
        with self._use(conn) as c:
            return bool(c.execute(text("DELETE FROM sessions WHERE token_hash = :t"), {"t": token_hash}).rowcount)

    def delete_other_sessions(self, user_id: int, keep_token_hash: str, conn: Any = None) -> int:
        """Xóa mọi phiên khác của người dùng nhưng giữ lại phiên hiện tại (mục 6.6)."""
        with self._use(conn) as c:
            return int(
                c.execute(
                    text("DELETE FROM sessions WHERE user_id = :u AND token_hash <> :t"),
                    {"u": user_id, "t": keep_token_hash},
                ).rowcount
                or 0
            )

    def delete_all_sessions(self, user_id: int, conn: Any = None) -> int:
        """Xóa toàn bộ phiên của một tài khoản."""
        with self._use(conn) as c:
            return int(
                c.execute(text("DELETE FROM sessions WHERE user_id = :u"), {"u": user_id}).rowcount or 0
            )

    def purge_expired_sessions(self, now: datetime | None = None, conn: Any = None) -> int:
        """Xóa các phiên đăng nhập đã hết hạn (`expires_at <= now`) khỏi bảng `sessions`."""
        with self._use(conn) as c:
            return int(
                c.execute(
                    text(
                        """DELETE FROM sessions
                           WHERE expires_at <= COALESCE(CAST(:now AS TIMESTAMPTZ), CURRENT_TIMESTAMP)"""
                    ),
                    {"now": now},
                ).rowcount
                or 0
            )

    # ---------------- Giới hạn đăng nhập sai ----------------
    def rate_limit_status(
        self,
        email: str,
        ip_hash: str | None,
        now: datetime | None = None,
        conn: Any = None,
    ) -> int | None:
        """Kiểm tra ngưỡng 5 lần sai trong 15 phút theo email hoặc IP băm (hợp đồng v2 mục 2.3).

        Trả về số giây cần đợi (`retry_after_seconds >= 1`) nếu bị khóa, `None` nếu được phép thử.
        """
        clean_email = normalize_email(email)
        with self._use(conn) as c:
            ref_now = now
            if ref_now is None:
                ref_now = c.execute(text("SELECT CURRENT_TIMESTAMP")).scalar()
                if ref_now.tzinfo is None:
                    ref_now = ref_now.replace(tzinfo=UTC)
            cutoff = ref_now - LOGIN_WINDOW

            buckets = [
                c.execute(
                    text(
                        """SELECT created_at FROM login_attempts
                           WHERE email = :e AND succeeded IS FALSE AND created_at > :cutoff
                           ORDER BY created_at DESC LIMIT :limit"""
                    ),
                    {"e": clean_email, "cutoff": cutoff, "limit": MAX_LOGIN_FAILURES},
                ).all()
            ]
            if ip_hash is not None:
                buckets.append(
                    c.execute(
                        text(
                            """SELECT created_at FROM login_attempts
                               WHERE ip_hash = :ip AND succeeded IS FALSE AND created_at > :cutoff
                               ORDER BY created_at DESC LIMIT :limit"""
                        ),
                        {"ip": ip_hash, "cutoff": cutoff, "limit": MAX_LOGIN_FAILURES},
                    ).all()
                )

        max_retry: int | None = None
        for rows in buckets:
            if len(rows) >= MAX_LOGIN_FAILURES:
                oldest_blocking = rows[MAX_LOGIN_FAILURES - 1].created_at
                unlock_at = oldest_blocking + LOGIN_WINDOW
                remaining = (unlock_at - ref_now).total_seconds()
                seconds = max(1, math.ceil(remaining))
                if max_retry is None or seconds > max_retry:
                    max_retry = seconds
        return max_retry

    def record_login_attempt(
        self,
        email: str,
        ip_hash: str | None,
        succeeded: bool,
        now: datetime | None = None,
        conn: Any = None,
    ) -> None:
        """Ghi một lần thử đăng nhập và dọn các lần thử cũ hơn 1 ngày."""
        clean_email = normalize_email(email)
        with self._use(conn) as c:
            ref_now = now
            if ref_now is None:
                ref_now = c.execute(text("SELECT CURRENT_TIMESTAMP")).scalar()
                if ref_now.tzinfo is None:
                    ref_now = ref_now.replace(tzinfo=UTC)
            c.execute(
                text(
                    """INSERT INTO login_attempts (email, ip_hash, succeeded, created_at)
                       VALUES (:e, :ip, :ok, :ts)"""
                ),
                {"e": clean_email, "ip": ip_hash, "ok": succeeded, "ts": ref_now},
            )
            self.purge_old_login_attempts(now=ref_now, conn=c)

    def purge_old_login_attempts(self, now: datetime | None = None, conn: Any = None) -> int:
        """Xóa các bản ghi `login_attempts` cũ hơn 1 ngày (hợp đồng v2 mục 2.3)."""
        with self._use(conn) as c:
            cutoff_expr = "COALESCE(CAST(:now AS TIMESTAMPTZ), CURRENT_TIMESTAMP) - INTERVAL '1 day'"
            return int(
                c.execute(
                    text(f"DELETE FROM login_attempts WHERE created_at < {cutoff_expr}"),
                    {"now": now},
                ).rowcount
                or 0
            )

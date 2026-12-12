"""Tạo tài khoản quản trị viên (`role='admin'`) đầu tiên cho v2 (AUTH-1, #62).

    python -m tools.create_admin --email admin@hus.edu.vn
    python -m tools.create_admin --email admin@hus.edu.vn --url postgresql+psycopg://...

Mật khẩu được nhập ẩn trực tiếp qua `getpass` để không lưu lại trong lịch sử dòng lệnh.
Hợp đồng v2 mục 2.1: không có endpoint nào tự cấp quyền admin; quản trị viên được tạo qua công cụ này.
Mật khẩu không bao giờ được in ra màn hình hay ghi vào log.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Sequence

from src.api.schemas.auth import validate_and_normalize_email
from src.api.services.auth import hash_password
from src.data.accounts import AccountStore, EmailTakenError
from src.data.db.build import get_engine


def main(argv: Sequence[str] | None = None) -> int:
    """Chạy CLI tạo tài khoản admin và trả về mã thoát."""
    parser = argparse.ArgumentParser(description="Tạo tài khoản quản trị viên (role=admin) cho AI-07 v2.")
    parser.add_argument("--email", help="Email của tài khoản quản trị viên")
    # Cờ nội bộ chỉ giữ lại cho bộ test tự động; ẩn khỏi --help để tránh khuyến khích truyền mật khẩu qua CLI.
    parser.add_argument("--password", help=argparse.SUPPRESS)
    parser.add_argument("--url", default=None, help="mặc định: biến môi trường DATABASE_URL")
    args = parser.parse_args(argv)

    raw_email = args.email if args.email is not None else input("Email admin: ")
    try:
        email = validate_and_normalize_email(raw_email)
    except ValueError as exc:
        print(f"Lỗi email không hợp lệ: {exc}", file=sys.stderr)
        return 1

    password = args.password if args.password is not None else getpass.getpass("Mật khẩu (8–128 ký tự): ")
    if not isinstance(password, str) or not (8 <= len(password) <= 128):
        print("Lỗi: mật khẩu phải có độ dài từ 8 đến 128 ký tự.", file=sys.stderr)
        return 1

    engine = get_engine(args.url)
    try:
        store = AccountStore(engine)
        user = store.create_user(email, hash_password(password), role="admin")
    except EmailTakenError:
        print(f"Lỗi: email '{email}' đã tồn tại trong hệ thống.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()

    print(f"Đã tạo tài khoản admin: {user['user_id']} ({user['email']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

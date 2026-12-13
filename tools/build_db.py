"""Tạo cơ sở dữ liệu từ CSV.

Máy phát triển và kiểm thử:

    python -m tools.build_db                         # DATABASE_URL (seed + synthetic), tạo lại bảng tham chiếu
    python -m tools.build_db --url postgresql+psycopg://user:pass@host:5432/db
    python -m tools.build_db --dirs data/seed        # chỉ dữ liệu tham chiếu
    python -m tools.build_db --drop-user-data        # xóa luôn tài khoản, bảng điểm, kế hoạch đang có

Production: chỉ nạp data/seed, không bao giờ đụng bảng người dùng (docs/architecture/data-model.md mục 8):

    python -m tools.build_db --production                      # lần đầu: migrate rồi nạp data/seed
    python -m tools.build_db --production --reload-reference   # thay dữ liệu tham chiếu đang có bằng data/seed

Nạp lại từ chối khi database có khung mà data/seed không có, hoặc trạng thái khung khác data/seed (admin đã thêm,
kích hoạt hay ngừng khung qua API, hợp đồng v2 mục 6.14–6.15): lệnh in danh sách đó và thoát mã 1. Xuất các khung
này vào data/curricula (`python -m tools.import_curricula --export <mã>`), chạy `tools.build_seed`, commit rồi nạp
lại; hoặc thêm `--discard-admin-changes` nếu chắc chắn bỏ chúng.
"""
import argparse
import csv
import os
import sys

from sqlalchemy import text

from src.data.db.build import build, get_engine, reference_loaded, reload_reference
from src.data.db.migrate import migrate

PRODUCTION_DIRS = ["data/seed"]


def reference_drift(engine, dirs):
    """Những gì nạp lại từ `dirs` sẽ làm mất: khung có trong database mà CSV không có, và khung có trạng thái khác
    CSV. Mỗi phần tử một dòng mô tả, kèm số tài khoản đang chọn khung đó; rỗng là nạp lại an toàn."""
    seed = {}
    for d in dirs:
        path = os.path.join(d, "curricula.csv")
        if os.path.exists(path):
            with open(path, encoding="utf-8-sig", newline="") as f:
                seed.update({r["code"]: r["status"] for r in csv.DictReader(f)})
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT cu.code, cu.status, (SELECT count(*) FROM student_profiles sp WHERE sp.curriculum_code = cu.code)
                   AS students
            FROM curricula cu ORDER BY cu.code""")).all()
    drift = []
    for code, status, students in rows:
        if code not in seed:
            drift.append(f"{code} ({status}, {students} tài khoản đang chọn): không có trong CSV, sẽ bị xóa")
        elif seed[code] != status:
            drift.append(f"{code} ({students} tài khoản đang chọn): đang {status}, sẽ thành {seed[code]}")
    return drift


def _production(url, reload, discard_admin_changes=False):
    for step in migrate(url):
        print(f"migrate: {step}")
    engine = get_engine(url)
    try:
        if reference_loaded(engine):
            if not reload:
                print("Database đã có dữ liệu tham chiếu, không nạp lại. Khung admin thêm qua API sẽ mất nếu nạp đè "
                      "từ data/seed; chỉ làm vậy khi chắc chắn, bằng --reload-reference.", file=sys.stderr)
                return {}, 1
            drift = reference_drift(engine, PRODUCTION_DIRS)
            if drift and not discard_admin_changes:
                print("Không nạp lại: database có thay đổi của admin mà data/seed không có.\n  " + "\n  ".join(drift)
                      + "\nXuất các khung này vào data/curricula (python -m tools.import_curricula --export <mã>), "
                        "chạy tools.build_seed, commit rồi nạp lại; hoặc thêm --discard-admin-changes nếu chắc chắn "
                        "bỏ chúng.", file=sys.stderr)
                return {}, 1
        return reload_reference(engine, PRODUCTION_DIRS), 0
    finally:
        engine.dispose()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=None, help="mặc định: biến môi trường DATABASE_URL")
    ap.add_argument("--dirs", nargs="+", default=["data/seed", "data/synthetic"])
    ap.add_argument("--drop-user-data", action="store_true",
                    help="máy phát triển: xóa cả bảng người dùng khi tạo lại")
    ap.add_argument("--production", action="store_true",
                    help="migrate rồi chỉ nạp data/seed, giữ nguyên bảng người dùng; bỏ qua --dirs")
    ap.add_argument("--reload-reference", action="store_true",
                    help="với --production: thay dữ liệu tham chiếu đang có bằng data/seed")
    ap.add_argument("--discard-admin-changes", action="store_true",
                    help="với --reload-reference: nạp lại dù mất khung admin đã thêm hoặc đổi trạng thái")
    a = ap.parse_args()
    if a.production:
        dem, code = _production(a.url, a.reload_reference, a.discard_admin_changes)
    else:
        engine, dem = build(a.url, a.dirs, drop_user_data=a.drop_user_data)
        engine.dispose()
        code = 0
    for k, v in dem.items():
        print(f"{k:28s}{v:>6}")
    sys.exit(code)


if __name__ == "__main__":
    main()

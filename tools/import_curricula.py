"""Nạp một gói CTĐT vào database đang chạy ở trạng thái draft, hoặc xuất một khung ra file gói (ADMIN-1, #78).

    python -m tools.import_curricula data/curricula/HUS/HUS-7460108-2026.json
    python -m tools.import_curricula goi.json --replace       # thay một khung draft đã có cùng mã
    python -m tools.import_curricula goi.json --activate      # nạp rồi kích hoạt luôn (gói đã được dò)
    python -m tools.import_curricula --export HUS-7460108-2026 data/curricula/HUS/HUS-7460108-2026.json
    python -m tools.import_curricula goi.json --url postgresql+psycopg://user:pass@host:5432/db

Gói theo định dạng hợp đồng v2 mục 6.14. Trường `status` của file gói trong repo (`data/curricula`) bị bỏ qua khi
nạp: khung nạp bằng lệnh này luôn vào `draft`. Gói sai thì in mọi lỗi kèm đường dẫn, không ghi gì, thoát mã 1.

`--export` ghi gói của một khung đang có trong database, kèm `status`, đúng định dạng file của `data/curricula`.
Dùng để đưa khung admin đã nhập trên production về repo (nguồn dữ liệu tham chiếu duy nhất): xuất, thêm mã vào
`index.json`, chạy `tools.build_seed`, commit. Sau đó `tools.build_db --production --reload-reference` không còn
làm mất khung đó.
"""
import argparse
import json
import sys
from pathlib import Path

from src.data.curriculum_store import CurriculumError, CurriculumInvalid, CurriculumStore
from src.data.db.build import get_engine


def _import(store, path, replace, activate):
    try:
        package = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CurriculumError(f"Không đọc được {path}: {exc}") from exc
    if isinstance(package, dict) and "status" in package:
        print(f"Bỏ qua status={package.pop('status')!r} của file gói: khung nạp vào ở trạng thái draft.")
    code = package.get("curriculum", {}).get("curriculum_code") if isinstance(package, dict) else None
    result = store.replace(code, package) if replace else store.add(package)
    print(f"Đã nạp {result['curriculum_code']} ({result['status']}).")
    if activate:
        result = store.activate(result["curriculum_code"])
        print(f"Đã kích hoạt {result['curriculum_code']} ({result['status']}).")


def _export(store, code, path):
    status = {c["curriculum_code"]: c["status"] for c in store.list_curricula()}
    if code not in status:
        raise CurriculumError(f"Không có khung {code}.")
    package = {"status": status[code], **store.package(code)}
    path.write_bytes((json.dumps(package, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(f"Đã xuất {code} ({status[code]}) ra {path}.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file", type=Path, help="file gói CTĐT (.json): đọc khi nạp, ghi khi --export")
    ap.add_argument("--url", default=None, help="mặc định: biến môi trường DATABASE_URL")
    ap.add_argument("--replace", action="store_true", help="thay một khung draft đã có cùng mã")
    ap.add_argument("--activate", action="store_true", help="kích hoạt ngay sau khi nạp (chỉ khi gói đã được dò)")
    ap.add_argument("--export", metavar="CURRICULUM_CODE", help="xuất khung này ra `file` thay vì nạp")
    a = ap.parse_args(argv)
    if a.export and (a.replace or a.activate):
        ap.error("--export không dùng cùng --replace hay --activate")

    engine = get_engine(a.url)
    try:
        store = CurriculumStore(engine)
        if a.export:
            _export(store, a.export, a.file)
        else:
            _import(store, a.file, a.replace, a.activate)
    except CurriculumInvalid as exc:
        print(f"Gói {a.file} sai, không ghi gì:", file=sys.stderr)
        for e in exc.errors:
            print(f"  {e['path']}: {e['message']}", file=sys.stderr)
        return 1
    except CurriculumError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())

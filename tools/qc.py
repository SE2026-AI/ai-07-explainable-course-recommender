"""QC bằng máy cho workflow trong AGENTS.md: so cây làm việc với origin/main rồi chạy kiểm tra phù hợp.

    python -m tools.qc                                  # quét khóa bí mật + lint, test, build của phần đã đổi
    python -m tools.qc --scope "src/web/*" "docs/ui/*"  # thêm: báo lỗi nếu sửa file ngoài phạm vi

Thoát mã 1 nếu có kiểm tra không đạt. `pytest` cần PostgreSQL (xem test/README.md).
"""
import argparse
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from pathlib import Path

# shortcut: chỉ bắt các dạng khóa phổ biến, đổi sang gitleaks nếu cần quét kỹ hoặc quét cả lịch sử git.
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_\w{30,}|github_pat_\w{30,}|sk-[\w-]{20,}|AKIA[0-9A-Z]{16}|AIza[\w-]{35}"
)
PYTHON_PARTS = ("src/", "test/", "tools/", "scripts/", "migrations/", "data/", "docs/api/", "docs/architecture/")
PYTHON_FILES = ("requirements.txt", "pyproject.toml", "pytest.ini", "alembic.ini")
WEB_PARTS = ("src/web/", "docs/api/", "docs/architecture/")     # test của web đọc cả hợp đồng API


def out_of_scope(files, scope):
    return [f for f in files if not any(fnmatch(f, pattern) for pattern in scope)]


def checks_for(files):
    """Các lệnh cần chạy, dạng (thư mục, lệnh), giống .github/workflows/test.yml."""
    checks = []
    if any(f in PYTHON_FILES or (f.startswith(PYTHON_PARTS) and not f.startswith("src/web/")) for f in files):
        checks += [(".", [sys.executable, "-m", "ruff", "check", "."]), (".", [sys.executable, "-m", "pytest", "-q"])]
    if any(f.startswith(WEB_PARTS) for f in files):
        npm = shutil.which("npm") or "npm"      # Windows cần đường dẫn đầy đủ tới npm.cmd
        checks += [("src/web", [npm, *args]) for args in (["test"], ["run", "lint"], ["run", "check:api"], ["run", "build"])]
    return checks


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, encoding="utf-8", errors="replace").stdout


def run(check):
    cwd, command = check
    return subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--scope", nargs="+", help="mẫu đường dẫn được phép sửa; * khớp cả thư mục con")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    base = git("merge-base", args.base, "HEAD").strip()
    untracked = [f for f in git("ls-files", "-z", "--others", "--exclude-standard").split("\0") if f]
    files = [f for f in git("diff", "-z", "--name-only", "--no-renames", base).split("\0") if f] + untracked
    if not files:
        print(f"Không có thay đổi so với {args.base}.")
        return 0

    results = []
    if args.scope:
        outside = out_of_scope(files, args.scope)
        results.append(("phạm vi", not outside))
        for f in outside:
            print(f"Ngoài phạm vi: {f}")

    added = [line for line in git("diff", "--no-ext-diff", base).splitlines() if line.startswith("+")]
    added += [line for f in untracked for line in Path(f).read_text(encoding="utf-8", errors="replace").splitlines()]
    leaks = sum(bool(SECRET.search(line)) for line in added)
    results.append(("khóa bí mật", not leaks))
    if leaks:
        print(f"{leaks} dòng thêm mới giống khóa bí mật (không in ra).")

    checks = checks_for(files)
    with ThreadPoolExecutor() as pool:          # các kiểm tra không phụ thuộc nhau nên chạy cùng lúc
        runs = list(pool.map(run, checks))
    for (_, command), done in zip(checks, runs, strict=True):
        name = " ".join([Path(command[0]).stem, *command[1:]])
        print(f"\n== {name}\n{done.stdout}")
        results.append((name, done.returncode == 0))

    print("\n== Kết quả QC")
    for name, ok in results:
        print(f"{'ĐẠT      ' if ok else 'KHÔNG ĐẠT'} {name}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())

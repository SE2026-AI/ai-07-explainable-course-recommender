"""Load test `/v2` có đăng nhập (SEC-1, #92), thay `load_test_vt097.py` đã gỡ cùng VT-097 v1.

50 người dùng chạy đồng thời, mỗi người: đăng nhập → tiến trình (§6.9) → gợi ý (§6.10) → lưu kế hoạch kỳ kế tiếp
(§6.11) bằng chính các môn vừa được gợi ý. Trước khi đo, mỗi người đã có tài khoản, hồ sơ và một trong 4 bảng điểm
mẫu của `test/fixtures/transcripts/`; phần chuẩn bị này không tính giờ.

Chạy (cần PostgreSQL như khi chạy pytest):

    PYTHONPATH=. python test/load_test_v2.py
    PYTHONPATH=. python test/load_test_v2.py --users 50 --threshold 1.0 --workers 1
    PYTHONPATH=. python test/load_test_v2.py --ramp 10      # 50 người bắt đầu rải đều trong 10 giây

Mặc định script dựng một database tạm từ `data/seed`, chạy `uvicorn src.api.main:app` (như image) ở một cổng trống
rồi xóa database khi xong. `--base-url` đo một máy chủ đang chạy thay vào đó: script sẽ tạo tài khoản thật trên
máy chủ ấy, nên chỉ dùng với staging.

Mặc định (`--ramp 0`) cả 50 người bấm đăng nhập trong cùng một thời điểm: kịch bản xấu nhất, mọi request dồn vào
một lúc. `--ramp N` cho người thứ i bắt đầu sau i·N/số người giây; các phiên vẫn chạy chồng lên nhau.

Không phải test của pytest (tên file không bắt đầu bằng `test_`). In p50, p95, max của từng bước và của cả luồng;
mã thoát 1 khi có request lỗi hoặc p95 của một bước vượt `--threshold` giây.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "load-test-mat-khau-du-dai"
STEPS = ("login", "progress", "recommendations", "save_plan")


def percentile(values: list[float], pct: float) -> float:
    """Phân vị theo phương pháp nearest-rank."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(pct / 100 * len(ordered)) - 1))]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def local_server(workers: int):
    """Database tạm từ `data/seed` cộng một tiến trình uvicorn trỏ vào nó; dọn cả hai khi xong."""
    from src.data.db.build import scratch_build

    with scratch_build(["data/seed"]) as engine:
        port = _free_port()
        env = {
            **os.environ,
            "DATABASE_URL": engine.url.render_as_string(hide_password=False),
            "IP_HASH_KEY": secrets.token_urlsafe(48),
            "COOKIE_SECURE": "0",
            "APP_ENV": "dev",
            "PYTHONUTF8": "1",
        }
        cmd = [sys.executable, "-m", "uvicorn", "src.api.main:app", "--host", "127.0.0.1", "--port", str(port),
               "--workers", str(workers), "--log-level", "warning"]
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env)
        base_url = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + 60
            while True:
                try:
                    if httpx.get(f"{base_url}/v1/health", timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("uvicorn không khởi động được")
                time.sleep(0.5)
            yield base_url
        finally:
            proc.terminate()
            proc.wait(timeout=30)


def _check(response: httpx.Response, expected: int, step: str) -> None:
    if response.status_code != expected:
        raise RuntimeError(f"{step}: HTTP {response.status_code} {response.text[:200]}")


def prepare_user(base_url: str, index: int, transcripts: list[dict]) -> str:
    """Tạo tài khoản, chọn khung, lưu bảng điểm mẫu, rồi đăng xuất. Trả về email."""
    fixture = transcripts[index % len(transcripts)]
    email = f"load.{index}.{uuid4().hex[:8]}@hus.edu.vn"
    with httpx.Client(base_url=base_url, timeout=60) as client:
        _check(client.post("/v2/auth/register", json={"email": email, "password": PASSWORD}), 201, "register")
        _check(client.put("/v2/me/profile", json={"curriculum_code": fixture["curriculum_code"]}), 200, "profile")
        body = {key: fixture["request"][key] for key in ("semesters_completed", "results")}
        _check(client.put("/v2/me/transcript", json=body), 200, "transcript")
        _check(client.post("/v2/auth/logout", json={}), 204, "logout")
    return email


def run_user(base_url: str, email: str, barrier: threading.Barrier, delay: float) -> dict[str, float]:
    """Một người dùng đi trọn luồng sau `delay` giây; trả thời gian (giây) của từng bước và của cả luồng."""
    timings: dict[str, float] = {}
    with httpx.Client(base_url=base_url, timeout=60) as client:
        barrier.wait()
        time.sleep(delay)
        started = time.perf_counter()

        t0 = time.perf_counter()
        _check(client.post("/v2/auth/login", json={"email": email, "password": PASSWORD}), 200, "login")
        timings["login"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        progress = client.get("/v2/me/progress")
        _check(progress, 200, "progress")
        timings["progress"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        recs = client.post("/v2/me/recommendations", json={})
        _check(recs, 200, "recommendations")
        timings["recommendations"] = time.perf_counter() - t0

        semester = int(progress.json()["target_semester"])
        codes = [item["course_code"] for item in recs.json()["items"]]
        t0 = time.perf_counter()
        _check(client.put(f"/v2/me/plans/{semester}", json={"course_codes": codes}), 200, "save_plan")
        timings["save_plan"] = time.perf_counter() - t0

        timings["flow"] = time.perf_counter() - started
    return timings


def run(base_url: str, users: int, ramp: float = 0.0) -> tuple[list[dict[str, float]], list[str]]:
    transcripts = [json.loads(path.read_text(encoding="utf-8"))
                   for path in sorted((ROOT / "test" / "fixtures" / "transcripts").glob("*.json"))]
    emails = [prepare_user(base_url, i, transcripts) for i in range(users)]

    barrier = threading.Barrier(users)
    results: list[dict[str, float]] = []
    errors: list[str] = []
    lock = threading.Lock()

    def worker(email: str, delay: float) -> None:
        try:
            timing = run_user(base_url, email, barrier, delay)
            with lock:
                results.append(timing)
        except Exception as exc:  # noqa: BLE001 - ghi lại mọi lỗi để báo cáo
            with lock:
                errors.append(str(exc))

    threads = [threading.Thread(target=worker, args=(email, i * ramp / users)) for i, email in enumerate(emails)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results, errors


def report(results: list[dict[str, float]], errors: list[str], users: int, threshold: float, ramp: float = 0.0) -> bool:
    start = "cùng lúc" if ramp <= 0 else f"rải đều trong {ramp:g} s"
    print(f"\nNgười dùng đồng thời: {users} (bắt đầu {start}); xong trọn luồng: {len(results)}; lỗi: {len(errors)}")
    print(f"{'Bước':<16}{'p50 (s)':>10}{'p95 (s)':>10}{'max (s)':>10}")
    ok = not errors
    for step in (*STEPS, "flow"):
        values = [timing[step] for timing in results]
        p95 = percentile(values, 95)
        print(f"{step:<16}{percentile(values, 50):>10.3f}{p95:>10.3f}{max(values, default=0):>10.3f}")
        if step != "flow" and p95 > threshold:
            ok = False
    for message in errors[:5]:
        print(f"Lỗi: {message}")
    print(f"\nNgưỡng p95 mỗi request: {threshold:.2f} s -> {'ĐẠT' if ok else 'KHÔNG ĐẠT'}")
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--users", type=int, default=50)
    parser.add_argument("--threshold", type=float, default=1.0, help="ngưỡng p95 của mỗi request, giây")
    parser.add_argument("--workers", type=int, default=1, help="số tiến trình uvicorn khi tự dựng máy chủ")
    parser.add_argument("--base-url", help="đo một máy chủ đang chạy thay vì tự dựng (chỉ dùng với staging)")
    parser.add_argument("--ramp", type=float, default=0.0, help="rải thời điểm bắt đầu trong ngần ấy giây; 0: cùng lúc")
    args = parser.parse_args(argv)
    # Bảng kết quả có tiếng Việt: Windows ghi ra pipe bằng cp1252 nếu không ép UTF-8.
    sys.stdout.reconfigure(encoding="utf-8")

    with ExitStack() as stack:
        base_url = args.base_url or stack.enter_context(local_server(args.workers))
        results, errors = run(base_url, args.users, args.ramp)
    return 0 if report(results, errors, args.users, args.threshold, args.ramp) else 1


if __name__ == "__main__":
    sys.exit(main())

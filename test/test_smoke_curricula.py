"""Smoke test mọi khung `active` (DATA-9, #78): tiến trình (§6.10 v1) và gợi ý (§6.11 v1) chạy được trên mọi khung.

Mỗi khung thử hai bảng điểm: rỗng, và đạt hết các môn có `recommended_semester = 1`. Khung mới nhập (DATA-8) mà
thiếu dữ liệu để xếp hạng (khối, tiên quyết, chủ đề…) thì test đỏ ngay trong PR nhập khung.
"""
import csv
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.deps import get_repo

ROOT = Path(__file__).resolve().parents[1]


def _active_curricula():
    with (ROOT / "data" / "seed" / "curricula.csv").open(encoding="utf-8-sig", newline="") as f:
        return [(r["university_code"], r["code"]) for r in csv.DictReader(f) if r["status"] == "active"]


ACTIVE = _active_curricula()


@pytest.fixture(scope="module")
def client(repo):
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _transcripts(repo, curriculum_code):
    courses = repo.curriculum_courses(curriculum_code)
    first = sorted(courses.loc[courses["recommended_semester"] == 1, "course_code"])
    return {
        "rỗng": {"semesters_completed": 0, "results": []},
        "đạt hết kỳ 1": {"semesters_completed": 1,
                         "results": [{"course_code": c, "semester": 1, "score": 8.0} for c in first]},
    }


def test_danh_sach_khung_active_khop_database(repo):
    curricula = repo.curricula()
    in_db = curricula.loc[curricula["status"] == "active", ["university_code", "curriculum_code"]]
    assert ACTIVE and sorted(map(tuple, in_db.values.tolist())) == sorted(ACTIVE)


@pytest.mark.parametrize(("uni", "code"), ACTIVE, ids=[c for _, c in ACTIVE])
def test_tien_trinh_va_goi_y_chay_tren_moi_khung(client, repo, uni, code):
    base = f"/v1/universities/{uni}/curricula/{code}"
    transcripts = _transcripts(repo, code)
    assert transcripts["đạt hết kỳ 1"]["results"], f"{code}: không có môn nào ở kỳ 1"
    for name, body in transcripts.items():
        progress = client.post(f"{base}/transcript", json=body)
        assert progress.status_code == 200, f"{code}, bảng điểm {name}: {progress.text}"
        assert progress.json()["curriculum_code"] == code

        rec = client.post(f"{base}/recommendations", json=body)
        assert rec.status_code == 200, f"{code}, bảng điểm {name}: {rec.text}"
        items = rec.json()["items"]
        assert items, f"{code}, bảng điểm {name}: không gợi ý môn nào"
        # Môn không có lý do (điểm 0) chỉ dùng để lấp chỗ tín chỉ còn trống (hợp đồng mục 4.4, ranking.md mục
        # 5.4). Khung thiếu dữ liệu xếp hạng thì phần có lý do không tự đủ mức sàn của khoảng tín chỉ.
        explained = sum(item["credits"] for item in items if item["reasons"])
        blank = [item["course_code"] for item in items if not item["reasons"]]
        assert explained >= rec.json()["credit_window"]["min_credits"], \
            f"{code}, bảng điểm {name}: môn có lý do chỉ được {explained} tín chỉ, môn không có lý do: {blank}"

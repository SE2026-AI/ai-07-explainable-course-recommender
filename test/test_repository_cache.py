"""Cache dữ liệu tham chiếu trong `Repository` (FIX-5, #78).

Đếm số câu SQL bằng sự kiện `before_cursor_execute` của SQLAlchemy. Lúc viết, một lượt gợi ý theo bảng điểm tự
nhập (§6.11 v1) trên khung QTD chạy 44 câu trước FIX-5 (22 lần đọc, mỗi lần `pd.read_sql` thêm một câu hỏi
pg_catalog), 22 câu khi tắt cache, 11 câu ở lượt đầu khi bật cache và 0 câu từ lượt thứ hai.
"""
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from src.api.app import create_app
from src.api.deps import get_repo
from src.data import repository as repository_module
from src.data.repository import CACHE_SECONDS_ENV, DEFAULT_CACHE_SECONDS, Repository

QTD = "HUS-7480113QTD-2022"
BASE = f"/v1/universities/HUS/curricula/{QTD}"
BODY = {"semesters_completed": 2, "results": [
    {"course_code": "MAT2400", "semester": 1, "score": 7.5},
    {"course_code": "FLF1107", "semester": 1, "exempted": True},
    {"course_code": "MAT2505", "semester": 2, "score": 3.0}]}


@contextmanager
def count_sql(engine):
    count = [0]

    def on_execute(*_args):
        count[0] += 1

    event.listen(engine, "before_cursor_execute", on_execute)
    try:
        yield count
    finally:
        event.remove(engine, "before_cursor_execute", on_execute)


@contextmanager
def client_for(repo):
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def _post(client, engine, path):
    with count_sql(engine) as count:
        response = client.post(BASE + path, json=BODY)
    assert response.status_code == 200, response.text
    return response.json(), count[0]


def test_cache_giam_so_cau_sql_va_giu_nguyen_ket_qua(repo):
    engine = repo.engine
    with client_for(Repository(engine=engine, cache_seconds=0)) as client:
        expected, no_cache = _post(client, engine, "/recommendations")
        expected_progress, no_cache_progress = _post(client, engine, "/transcript")
    cached_repo = Repository(engine=engine, cache_seconds=60)
    with client_for(cached_repo) as client:
        first, cold = _post(client, engine, "/recommendations")
        second, warm = _post(client, engine, "/recommendations")
        progress, warm_progress = _post(client, engine, "/transcript")
    print(f"\nSố câu SQL một lượt gợi ý: tắt cache {no_cache}, lượt đầu {cold}, lượt sau {warm}; "
          f"tiến trình: tắt cache {no_cache_progress}, lượt sau {warm_progress}")
    assert first == second == expected
    assert progress == expected_progress
    assert cold < no_cache
    assert warm == 0 and warm_progress == 0     # bảng điểm tự nhập: mọi thứ còn lại là dữ liệu tham chiếu


def test_moi_lan_tra_ve_mot_ban_sao(repo):
    cached = Repository(engine=repo.engine, cache_seconds=60)
    courses = cached.curriculum_courses(QTD)
    original = courses.iloc[0]["prerequisite_groups"]
    first_code = courses.iloc[0]["course_code"]
    courses.loc[courses.index[0], "course_code"] = "SỬA"
    courses.iloc[0]["skills"].append("SỬA")
    nodes, _ = cached.prerequisite_graph(QTD)
    nodes.drop(nodes.index, inplace=True)
    term = cached.term("HUS", cached.setting("target_term_code"))
    term["term_no"] = 99

    again = cached.curriculum_courses(QTD)
    assert again.iloc[0]["course_code"] == first_code
    assert "SỬA" not in again.iloc[0]["skills"]
    assert again.iloc[0]["prerequisite_groups"] == original
    assert not cached.prerequisite_graph(QTD)[0].empty
    assert cached.term("HUS", cached.setting("target_term_code"))["term_no"] != 99


def test_het_han_va_clear_cache(repo, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(repository_module.time, "monotonic", lambda: clock[0])
    cached = Repository(engine=repo.engine, cache_seconds=30)
    with count_sql(repo.engine) as count:
        cached.blocks(QTD)
        cached.blocks(QTD)
        assert count[0] == 1
        cached.blocks("HUS-7460108-2022")       # tham số khác: một mục cache khác
        assert count[0] == 2
        clock[0] += 29
        cached.blocks(QTD)
        assert count[0] == 2
        clock[0] += 2                           # quá 30 giây: đọc lại
        cached.blocks(QTD)
        assert count[0] == 3
        cached.clear_cache()
        cached.blocks(QTD)
        assert count[0] == 4


def test_goi_bang_ten_tham_so(repo):
    cached = Repository(engine=repo.engine, cache_seconds=60)
    with count_sql(repo.engine) as count:
        first = cached.blocks(curriculum_code=QTD)
        again = cached.blocks(curriculum_code=QTD)
        assert count[0] == 1
    assert first.equals(again) and first.equals(repo.blocks(QTD))


def test_loi_khong_duoc_cache(repo):
    cached = Repository(engine=repo.engine, cache_seconds=60)
    with count_sql(repo.engine) as count:
        for _ in range(2):
            with pytest.raises(KeyError):
                cached.grade_conversions("KHONG-CO")
        assert count[0] == 2


def test_du_lieu_sinh_vien_khong_cache(repo_all):
    cached = Repository(engine=repo_all.engine, cache_seconds=60)
    student = repo_all.students().iloc[0]
    cached.student(student["university_code"], student["student_code"])
    with count_sql(repo_all.engine) as count:
        cached.student(student["university_code"], student["student_code"])
    assert count[0] > 0


def test_tat_cache(repo):
    off = Repository(engine=repo.engine, cache_seconds=0)
    with count_sql(repo.engine) as count:
        off.topics()
        off.topics()
    assert count[0] == 2


@pytest.mark.parametrize(("raw", "expected"), [(None, DEFAULT_CACHE_SECONDS), ("", DEFAULT_CACHE_SECONDS),
                                               ("0", 0.0), ("5.5", 5.5)])
def test_cau_hinh_tu_bien_moi_truong(repo, monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv(CACHE_SECONDS_ENV, raising=False)
    else:
        monkeypatch.setenv(CACHE_SECONDS_ENV, raw)
    assert Repository(engine=repo.engine).cache_seconds == expected


@pytest.mark.parametrize("raw", ["-1", "abc"])
def test_cau_hinh_sai(repo, monkeypatch, raw):
    monkeypatch.setenv(CACHE_SECONDS_ENV, raw)
    with pytest.raises(ValueError):
        Repository(engine=repo.engine)

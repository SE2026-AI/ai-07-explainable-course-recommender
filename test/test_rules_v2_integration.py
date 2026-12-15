"""Test tích hợp luật học vụ qua API v2 (#93): luật của `src/rules/` đi qua HTTP thật, database thật.

- Kế hoạch (§6.11–6.12, RULES-9 `saved_plan.py`): kỳ nào sửa được, giới hạn số môn, bỏ 1–10 môn, hoàn tác trong
  300 giây và thứ tự lý do `none` → `consumed` → `expired` → `plan_changed`.
- Bảng điểm (§6.8, RULES-4 `transcript.py`): `PUT /v2/me/transcript` báo lỗi ở đúng đường dẫn trường như §6.10 v1,
  và lưu sai thì không ghi gì.
- Hồ sơ (§6.7): đổi khung khi bảng điểm còn kết quả → `409 transcript_not_empty`.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.deps import get_plan_undo_service, get_repo
from src.api.services.plan_undo import PlanUndoV2Service
from src.data.db.build import scratch_build
from src.data.repository import Repository
from src.data.user_data import UserDataStore

CURRICULUM = "HUS-7480113QTD-2022"
OTHER_CURRICULUM = "HUS-7460108-2022"
V1 = f"/v1/universities/HUS/curricula/{CURRICULUM}"
TRANSCRIPT = {
    "semesters_completed": 2,
    "results": [
        {"course_code": "PHI1006", "semester": 1, "score": 7.5},
        {"course_code": "MAT2400", "semester": 1, "score": 8.0},
        {"course_code": "MAT2505", "semester": 2, "score": 3.0},
    ],
}


class _Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture(scope="module")
def rules_repo():
    with scratch_build(["data/seed"]) as engine:
        yield Repository(engine=engine)


@pytest.fixture()
def clock() -> _Clock:
    return _Clock()


@pytest.fixture()
def client(rules_repo, clock) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: rules_repo
    app.dependency_overrides[get_plan_undo_service] = lambda: PlanUndoV2Service(
        repo=rules_repo, user_store=UserDataStore(rules_repo.engine), clock_fn=clock,
    )
    c = TestClient(app, base_url="https://testserver", client=(f"198.51.100.{uuid4().int % 200 + 1}", 50000),
                   raise_server_exceptions=False)
    email = f"rules.{uuid4().hex[:8]}@hus.edu.vn"
    assert c.post("/v2/auth/register", json={"email": email, "password": "mat-khau-du-dai"}).status_code == 201
    assert c.put("/v2/me/profile", json={"curriculum_code": CURRICULUM}).status_code == 200
    return c


@pytest.fixture(scope="module")
def free_codes(rules_repo) -> list[str]:
    """Mã học phần của khung chưa có trong `TRANSCRIPT`, đủ để lập kế hoạch 30 môn."""
    taken = {r["course_code"] for r in TRANSCRIPT["results"]}
    codes = [c for c in rules_repo.curriculum_courses(CURRICULUM)["course_code"] if c not in taken]
    assert len(codes) >= 31
    return codes


def _error(response, status: int) -> dict:
    assert response.status_code == status, response.text
    return response.json()["error"]


def _save_transcript(client: TestClient, semesters_completed: int = 2) -> None:
    body = {**TRANSCRIPT, "semesters_completed": semesters_completed}
    if semesters_completed < 2:
        body["results"] = [r for r in TRANSCRIPT["results"] if r["semester"] <= semesters_completed]
    assert client.put("/v2/me/transcript", json=body).status_code == 200


# ---------------------------------------------------------------- Kế hoạch: kỳ nào sửa được (§6.11, §6.12 quy định 6)

def test_only_the_next_semester_is_editable(client, free_codes):
    _save_transcript(client, semesters_completed=1)
    assert client.put("/v2/me/plans/2", json={"course_codes": free_codes[:2]}).status_code == 200
    _save_transcript(client, semesters_completed=2)  # kỳ 2 thành kỳ đã qua, kỳ kế tiếp là 3

    plan_2 = client.get("/v2/me/plans/2").json()
    assert plan_2["editable"] is False
    err = _error(client.put("/v2/me/plans/2", json={"course_codes": free_codes[:1]}), 409)
    assert err["code"] == "plan_read_only"
    assert err["details"] == {"semester": 2, "next_semester": 3}

    assert client.put("/v2/me/plans/3", json={"course_codes": free_codes[:2]}).status_code == 200
    assert client.get("/v2/me/plans").json()["plans"][-1]["editable"] is True

    err = _error(client.put("/v2/me/plans/4", json={"course_codes": []}), 422)
    assert list(err["details"]["fields"]) == ["semester"]

    for semester in (2, 4):  # kỳ đã qua và kỳ sau kỳ kế tiếp đều không sửa được khi bỏ môn, hoàn tác
        assert _error(client.post(f"/v2/me/plans/{semester}/remove", json={"course_codes": [free_codes[0]]}),
                      409)["code"] == "plan_read_only"
        assert _error(client.post(f"/v2/me/plans/{semester}/undo", json={}), 409)["code"] == "plan_read_only"

    for semester in (0, 13):
        for method, path, body in (("GET", "", None), ("PUT", "", {"course_codes": []}),
                                   ("POST", "/remove", {"course_codes": [free_codes[0]]}), ("POST", "/undo", {})):
            err = _error(client.request(method, f"/v2/me/plans/{semester}{path}", json=body), 422)
            assert list(err["details"]["fields"]) == ["semester"], f"{method} {semester}{path}"


# ---------------------------------------------------------------- Kế hoạch: danh sách môn (§6.11)

def test_plan_course_codes_limits_duplicates_and_codes_outside_the_curriculum(client, free_codes):
    _save_transcript(client)
    assert client.put("/v2/me/plans/3", json={"course_codes": free_codes[:30]}).status_code == 200
    assert list(_error(client.put("/v2/me/plans/3", json={"course_codes": free_codes[:31]}), 422)
                ["details"]["fields"]) == ["course_codes"]

    dup = [free_codes[0], free_codes[1], free_codes[0]]
    assert list(_error(client.put("/v2/me/plans/3", json={"course_codes": dup}), 422)
                ["details"]["fields"]) == ["course_codes[2]"]

    outside = [free_codes[0], "KHONG-CO-1"]
    assert list(_error(client.put("/v2/me/plans/3", json={"course_codes": outside}), 422)
                ["details"]["fields"]) == ["course_codes[1]"]

    # Lỗi không lưu gì: kế hoạch vẫn là bản 30 môn ở trên.
    assert client.get("/v2/me/plans/3").json()["course_codes"] == free_codes[:30]


# ---------------------------------------------------------------- Bỏ môn và hoàn tác (§6.12)

def test_remove_accepts_1_to_10_codes_present_in_the_plan(client, free_codes):
    _save_transcript(client)
    assert client.put("/v2/me/plans/3", json={"course_codes": free_codes[:12]}).status_code == 200

    for codes, field in (([], "course_codes"), (free_codes[:11], "course_codes"),
                         ([free_codes[0], free_codes[20]], "course_codes[1]")):
        err = _error(client.post("/v2/me/plans/3/remove", json={"course_codes": codes}), 422)
        assert field in err["details"]["fields"], err

    one = client.post("/v2/me/plans/3/remove", json={"course_codes": [free_codes[0]]})
    assert one.status_code == 200, one.text
    assert one.json()["plan"]["course_codes"] == free_codes[1:12]

    ten = client.post("/v2/me/plans/3/remove", json={"course_codes": free_codes[1:11]})
    assert ten.status_code == 200, ten.text
    assert ten.json()["plan"]["course_codes"] == [free_codes[11]]
    assert ten.json()["plan"]["version"] == 3


def test_undo_within_300_seconds_restores_the_previous_version(client, clock, free_codes):
    _save_transcript(client)
    assert client.put("/v2/me/plans/3", json={"course_codes": free_codes[:4]}).status_code == 200
    removed = client.post("/v2/me/plans/3/remove", json={"course_codes": free_codes[1:3]}).json()

    clock.now += timedelta(seconds=299.9)
    undone = client.post("/v2/me/plans/3/undo", json={"undo_token": removed["undo"]["undo_token"]})
    assert undone.status_code == 200, undone.text
    assert undone.json()["restored_codes"] == free_codes[1:3]
    assert undone.json()["plan"]["course_codes"] == free_codes[:4]
    assert undone.json()["plan"]["version"] == 3


@pytest.mark.parametrize(
    ("consume", "expire", "change", "expected"),
    [
        (True, True, True, "consumed"),     # đã hoàn tác được xét trước hết hạn và kế hoạch đổi
        (False, True, True, "expired"),     # hết hạn được xét trước kế hoạch đổi
        (False, False, True, "plan_changed"),
    ],
)
def test_undo_reasons_follow_the_contract_order(client, clock, free_codes, consume, expire, change, expected):
    _save_transcript(client)
    assert client.put("/v2/me/plans/3", json={"course_codes": free_codes[:3]}).status_code == 200
    token = client.post("/v2/me/plans/3/remove", json={"course_codes": [free_codes[0]]}).json()["undo"]["undo_token"]
    if consume:
        assert client.post("/v2/me/plans/3/undo", json={"undo_token": token}).status_code == 200
    if change:
        assert client.put("/v2/me/plans/3", json={"course_codes": free_codes[5:7]}).status_code == 200
    if expire:
        clock.now += timedelta(seconds=300)
    err = _error(client.post("/v2/me/plans/3/undo", json={"undo_token": token}), 409)
    assert err == {"code": "undo_unavailable", "message": err["message"], "details": {"reason": expected}}


def test_undo_without_any_removal_or_with_unknown_token_is_none(client, free_codes):
    _save_transcript(client)
    assert client.put("/v2/me/plans/3", json={"course_codes": free_codes[:3]}).status_code == 200
    for body in ({}, {"undo_token": "u-" + "0" * 24}):
        assert _error(client.post("/v2/me/plans/3/undo", json=body), 409)["details"] == {"reason": "none"}


# ---------------------------------------------------------------- Bảng điểm: cùng lỗi như §6.10 v1 (§6.8)

BAD_TRANSCRIPTS = [
    {"semesters_completed": 0, "results": [{"course_code": "PHI1006", "semester": 1, "score": 7.0}]},
    {"semesters_completed": 1, "results": [{"course_code": "KHONG-CO", "semester": 1, "score": 7.0}]},
    {"semesters_completed": 1, "results": [{"course_code": "PHI1006", "semester": 2, "score": 7.0}]},
    {"semesters_completed": 1, "results": [{"course_code": "PHI1006", "semester": 1, "score": 10.5}]},
    {"semesters_completed": 1, "results": [{"course_code": "PHI1006", "semester": 1, "score": 7.0, "exempted": True}]},
    {"semesters_completed": 1, "results": [{"course_code": "PHI1006", "semester": 1}]},
    {"semesters_completed": 2, "results": [{"course_code": "PHI1006", "semester": 1, "score": 7.0},
                                           {"course_code": "MAT2400", "semester": 2, "score": 6.0},
                                           {"course_code": "PHI1006", "semester": 2, "score": 8.0}]},
    {"semesters_completed": 13, "results": []},
]


@pytest.mark.parametrize("body", BAD_TRANSCRIPTS, ids=range(len(BAD_TRANSCRIPTS)))
def test_saved_transcript_errors_match_v1_field_paths_and_save_nothing(client, body):
    _save_transcript(client)
    before = client.get("/v2/me/transcript").json()

    v2 = _error(client.put("/v2/me/transcript", json=body), 422)
    v1 = _error(client.post(f"{V1}/transcript", json=body), 422)
    assert v2["code"] == v1["code"] == "validation_error"
    assert v2["details"] == v1["details"]
    assert client.get("/v2/me/transcript").json() == before


# ---------------------------------------------------------------- Hồ sơ: đổi khung (§6.7)

def test_switching_curriculum_requires_an_empty_transcript(client, free_codes):
    _save_transcript(client)
    assert client.put("/v2/me/plans/3", json={"course_codes": free_codes[:2]}).status_code == 200

    err = _error(client.put("/v2/me/profile", json={"curriculum_code": OTHER_CURRICULUM}), 409)
    assert err["code"] == "transcript_not_empty"
    assert err["details"] == {"results": len(TRANSCRIPT["results"])}
    assert client.get("/v2/me").json()["profile"]["curriculum_code"] == CURRICULUM

    assert client.put("/v2/me/transcript", json={"semesters_completed": 2, "results": []}).status_code == 200
    switched = client.put("/v2/me/profile", json={"curriculum_code": OTHER_CURRICULUM})
    assert switched.status_code == 200, switched.text
    assert switched.json()["semesters_completed"] == 2
    assert client.get("/v2/me/plans").json() == {"plans": []}

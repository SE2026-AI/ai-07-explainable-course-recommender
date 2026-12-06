"""Kiểm thử bất biến mục 7 (hợp đồng v2): `check` của v2 khớp từng trường với `/v1/.../plan-check` (§6.12).

Đối chiếu trực tiếp phản hồi của `PlanUndoV2Service` (đọc dữ liệu lưu qua `UserDataStore`) với endpoint
`POST /v1/universities/{uni}/curricula/{curriculum_code}/plan-check` trên 4 bảng điểm mẫu trong
`test/fixtures/transcripts/` và các ca biên: `min/max = null`, `min/max` tường minh, `HUS1012`,
`sap-tot-nghiep` 7 tín chỉ và kế hoạch `< 10` tín chỉ khi `min_credits = null`.
"""
from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.deps import get_repo
from src.api.serialization import drop_inapplicable_nulls, to_jsonable
from src.api.services.auth import hash_password
from src.api.services.plan_undo import PlanUndoV2Service
from src.data.accounts import AccountStore
from src.data.db.build import scratch_build
from src.data.repository import Repository
from src.data.user_data import UserDataStore

FIXTURES = sorted(Path("test/fixtures/transcripts").glob("*.json"))


@pytest.fixture(scope="module")
def parity_repo():
    with scratch_build(["data/seed"]) as engine:
        yield Repository(engine=engine)


@pytest.fixture(scope="module")
def parity_client(parity_repo):
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: parity_repo
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def _load_fixture(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _save_and_check_v2(
    repo: Repository,
    fixture: dict,
    course_codes: list[str],
    *,
    min_credits: int | None,
    max_credits: int | None,
):
    accounts = AccountStore(repo.engine)
    store = UserDataStore(repo.engine)
    svc = PlanUndoV2Service(repo, user_store=store)

    req = fixture["request"]
    user = accounts.create_user(f"parity.{uuid4().hex[:10]}@hus.edu.vn", hash_password("mat-khau-du-dai"))
    uid = int(user["id"])
    semester = int(req["semesters_completed"]) + 1

    store.save_profile(uid, fixture["curriculum_code"], cohort_year=2024)
    store.save_transcript(uid, int(req["semesters_completed"]), list(req["results"]))
    store.save_plan(uid, semester, course_codes, min_credits=min_credits, max_credits=max_credits)
    return svc.get_plan_detail(uid, semester), uid, semester, svc


def _call_v1_plan_check(
    client: TestClient,
    fixture: dict,
    course_codes: list[str],
    *,
    min_credits: int | None,
    max_credits: int | None,
) -> dict:
    req = fixture["request"]
    payload: dict = {
        "semesters_completed": req["semesters_completed"],
        "results": req["results"],
        "course_codes": course_codes,
    }
    if min_credits is not None:
        payload["min_credits"] = min_credits
    if max_credits is not None:
        payload["max_credits"] = max_credits

    url = f"/v1/universities/{fixture['university_code']}/curricula/{fixture['curriculum_code']}/plan-check"
    resp = client.post(url, json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _assert_v2_check_matches_v1(v2_check, v1_json: dict) -> dict:
    v2_serialized = drop_inapplicable_nulls(to_jsonable(v2_check.model_dump(mode="json")))
    v1_comparable = {
        key: v1_json[key]
        for key in ("total_credits", "max_credits_per_term", "valid", "violations", "warnings")
    }
    assert v2_serialized == v1_comparable
    return v1_comparable


@pytest.mark.parametrize("fixture_path", FIXTURES, ids=lambda path: path.stem)
def test_parity_four_fixtures_null_min_max(parity_repo, parity_client, fixture_path: Path):
    """Ca (a): Kế hoạch lưu `min_credits=None, max_credits=None`; v2 giữ null ở plan nhưng `check` trùng v1."""
    fixture = _load_fixture(fixture_path)
    planned = list(fixture["expected"]["recommendations"]["items"])

    plan_v2, _, _, _ = _save_and_check_v2(
        parity_repo,
        fixture,
        planned,
        min_credits=None,
        max_credits=None,
    )
    assert plan_v2.min_credits is None
    assert plan_v2.max_credits is None

    v1 = _call_v1_plan_check(parity_client, fixture, planned, min_credits=None, max_credits=None)
    assert v1["min_credits"] == 10
    assert v1["max_credits"] == 20
    _assert_v2_check_matches_v1(plan_v2.check, v1)


@pytest.mark.parametrize("fixture_path", FIXTURES, ids=lambda path: path.stem)
def test_parity_four_fixtures_explicit_min_max(parity_repo, parity_client, fixture_path: Path):
    """Ca (b): Kế hoạch đặt `min_credits`, `max_credits` tường minh khớp v1 kể cả khi có vi phạm."""
    fixture = _load_fixture(fixture_path)
    req = fixture["request"]
    planned = list(fixture["expected"]["recommendations"]["items"])
    min_c = int(req["min_credits"])
    max_c = int(req["max_credits"])

    plan_v2, _, _, _ = _save_and_check_v2(
        parity_repo,
        fixture,
        planned,
        min_credits=min_c,
        max_credits=max_c,
    )
    assert plan_v2.min_credits == min_c
    assert plan_v2.max_credits == max_c

    v1 = _call_v1_plan_check(parity_client, fixture, planned, min_credits=min_c, max_credits=max_c)
    _assert_v2_check_matches_v1(plan_v2.check, v1)

    # Thêm một môn không đủ tiên quyết / vượt ngưỡng hẹp [15, 16] (khi có thể) để kiểm tra vi phạm & wording trùng hệt
    tight_codes = [*planned, "MAT3533"]
    plan_tight, _, _, _ = _save_and_check_v2(
        parity_repo,
        fixture,
        tight_codes,
        min_credits=15,
        max_credits=16,
    )
    v1_tight = _call_v1_plan_check(parity_client, fixture, tight_codes, min_credits=15, max_credits=16)
    matched = _assert_v2_check_matches_v1(plan_tight.check, v1_tight)
    assert matched["valid"] is False
    assert matched["violations"]


def test_parity_includes_hus1012_3_credits_in_total_and_after_remove(parity_repo, parity_client):
    """Ca (c): Kế hoạch chứa `HUS1012` phải cộng đủ cả 3 tín chỉ vào `total_credits` và trùng v1."""
    fixture = _load_fixture(Path("test/fixtures/transcripts/nam-nhat.json"))
    # MAT2502 (4) + PEC1008 (2) + HUS1012 (3) + HUS1011 (3) = 12 TC (có 3 TC từ HUS1012)
    initial_codes = ["MAT2502", "PEC1008", "HUS1012", "HUS1011"]
    plan_v2, uid, semester, svc = _save_and_check_v2(
        parity_repo,
        fixture,
        initial_codes,
        min_credits=None,
        max_credits=None,
    )
    assert plan_v2.check.total_credits == 12
    v1_init = _call_v1_plan_check(parity_client, fixture, initial_codes, min_credits=None, max_credits=None)
    _assert_v2_check_matches_v1(plan_v2.check, v1_init)

    # Sau khi remove 1 môn khác, HUS1012 (3 TC) vẫn được giữ nguyên trong total (9 TC -> < 10 nên báo thiếu tín chỉ)
    removed = svc.remove_planned_courses(uid, semester, ["HUS1011"])
    assert removed.plan.min_credits is None
    assert removed.plan.max_credits is None
    assert removed.plan.check.total_credits == 9
    v1_after = _call_v1_plan_check(
        parity_client,
        fixture,
        ["MAT2502", "PEC1008", "HUS1012"],
        min_credits=None,
        max_credits=None,
    )
    matched = _assert_v2_check_matches_v1(removed.plan.check, v1_after)
    assert any(
        v["code"] == "credit_below_minimum" and v["data"] == {"min_credits": 10, "total_credits": 9}
        for v in matched["violations"]
    )


def test_parity_sap_tot_nghiep_7_credits_with_null_min_has_no_credit_below_minimum(parity_repo, parity_client):
    """Ca (d): `sap-tot-nghiep` còn 7 TC để tốt nghiệp — `min_credits=None` không báo `credit_below_minimum`."""
    fixture = _load_fixture(Path("test/fixtures/transcripts/sap-tot-nghiep.json"))
    planned = ["MAT4083"]

    plan_v2, _, _, _ = _save_and_check_v2(
        parity_repo,
        fixture,
        planned,
        min_credits=None,
        max_credits=None,
    )
    assert plan_v2.min_credits is None
    assert plan_v2.max_credits is None

    v1 = _call_v1_plan_check(parity_client, fixture, planned, min_credits=None, max_credits=None)
    matched = _assert_v2_check_matches_v1(plan_v2.check, v1)
    assert matched["total_credits"] == 7
    assert matched["valid"] is True
    assert all(v["code"] != "credit_below_minimum" for v in matched["violations"])


def test_parity_below_10_credits_with_null_min_reports_min_credits_10(parity_repo, parity_client):
    """Ca (e): Sinh viên chưa sắp tốt nghiệp có kế hoạch < 10 TC và `min_credits=None` phải báo `min_credits = 10`."""
    fixture = _load_fixture(Path("test/fixtures/transcripts/nam-nhat.json"))
    # PHI1002 (2) + PEC1008 (2) = 4 TC (< 10)
    planned = ["PHI1002", "PEC1008"]

    plan_v2, uid, semester, svc = _save_and_check_v2(
        parity_repo,
        fixture,
        planned,
        min_credits=None,
        max_credits=None,
    )
    assert plan_v2.min_credits is None
    assert plan_v2.max_credits is None

    v1 = _call_v1_plan_check(parity_client, fixture, planned, min_credits=None, max_credits=None)
    matched = _assert_v2_check_matches_v1(plan_v2.check, v1)
    assert matched["total_credits"] == 4
    assert matched["valid"] is False
    below = [v for v in matched["violations"] if v["code"] == "credit_below_minimum"]
    assert len(below) == 1
    assert below[0]["data"] == {"min_credits": 10, "total_credits": 4}

    # Kiểm tra cả đường `undo_removal` với kế hoạch < 10 TC vẫn khớp v1
    rem = svc.remove_planned_courses(uid, semester, ["PEC1008"])
    v1_rem = _call_v1_plan_check(parity_client, fixture, ["PHI1002"], min_credits=None, max_credits=None)
    _assert_v2_check_matches_v1(rem.plan.check, v1_rem)

    undone = svc.undo_removal(uid, semester, undo_token=rem.undo.undo_token)
    _assert_v2_check_matches_v1(undone.plan.check, v1)


def test_parity_warnings_formatted_identically_when_transcript_has_anomaly(parity_repo, parity_client):
    """Cảnh báo bảng điểm (`warnings` qua `_format_warnings` / `explain.warning_text`) của v2 khớp nguyên văn v1."""
    # Đạt PEC1008 ở kỳ 1 mà chưa có PHI1006 -> tầng luật phát sinh cảnh báo `prerequisite_not_in_transcript`
    anomaly_fixture = {
        "university_code": "HUS",
        "curriculum_code": "HUS-7480113QTD-2022",
        "request": {
            "semesters_completed": 1,
            "results": [{"course_code": "PEC1008", "semester": 1, "score": 8.0}],
        },
    }
    planned = ["MAT2502", "FLF1107", "MAT3557"]
    plan_v2, _, _, _ = _save_and_check_v2(
        parity_repo,
        anomaly_fixture,
        planned,
        min_credits=None,
        max_credits=None,
    )
    v1 = _call_v1_plan_check(parity_client, anomaly_fixture, planned, min_credits=None, max_credits=None)
    matched = _assert_v2_check_matches_v1(plan_v2.check, v1)
    assert len(matched["warnings"]) == 1
    assert matched["warnings"][0]["code"] == "prerequisite_not_in_transcript"
    assert matched["warnings"][0]["text"]

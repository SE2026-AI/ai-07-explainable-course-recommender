"""RULES-8 regression tests across API §6.10 and the DATA-6 transcript store."""
import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.api.app import app
from src.api.deps import get_repo
from src.data.user_data import UserDataStore
from src.rules.transcript import build_student, normalize_transcript

FIXTURES = sorted(Path("test/fixtures/transcripts").glob("*.json"))
CURRICULUM = "HUS-7480113QTD-2022"
API_URL = f"/v1/universities/HUS/curricula/{CURRICULUM}/transcript"


def _fixture(fixture_path):
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    request = fixture["request"]
    # Transcript fixtures also contain §6.11 options; §6.10 receives these two fields.
    body = {key: request[key] for key in ("semesters_completed", "results")}
    return fixture["university_code"], fixture["curriculum_code"], body


def _save(repo, store, user_id, body):
    """Lưu như `PUT /v2/me/transcript` sẽ làm (API-7): RULES-8 trước, có lỗi thì không ghi gì."""
    code = store.profile(user_id)["curriculum_code"]
    normalized = normalize_transcript(repo.curriculum(code), repo.curriculum_courses(code),
                                      repo.grade_conversions(code), body)
    return store.save_transcript(user_id, normalized["semesters_completed"], normalized["results"])


@pytest.fixture
def stored_user(repo):
    def create(curriculum_code=CURRICULUM):
        store = UserDataStore(repo.engine)
        with repo.engine.begin() as conn:
            user_id = conn.execute(
                text("INSERT INTO users (email, password_hash) VALUES (:email, 'test-hash') RETURNING id"),
                {"email": f"{uuid4().hex}@hus.edu.vn"},
            ).scalar_one()
        store.save_profile(user_id, curriculum_code)
        return store, user_id
    return create


@pytest.fixture
def transcript_api(repo):
    app.dependency_overrides[get_repo] = lambda: repo
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_repo, None)


@pytest.mark.parametrize("fixture_path", FIXTURES, ids=lambda path: path.stem)
def test_four_fixtures_match_direct_api_after_storage_save_and_reload(
    fixture_path, repo, stored_user, transcript_api
):
    university, curriculum_code, body = _fixture(fixture_path)
    store, user_id = stored_user(curriculum_code)

    api_url = f"/v1/universities/{university}/curricula/{curriculum_code}/transcript"
    direct = transcript_api.post(api_url, json=body)
    assert direct.status_code == 200, direct.text

    profile = store.profile(user_id)
    normalized = normalize_transcript(
        repo.curriculum(profile["curriculum_code"]),
        repo.curriculum_courses(profile["curriculum_code"]),
        repo.grade_conversions(profile["curriculum_code"]),
        body,
    )
    saved = store.save_transcript(user_id, normalized["semesters_completed"], normalized["results"])
    assert saved["results"] == sorted(normalized["results"], key=lambda row: row["course_code"])

    reloaded = store.transcript(user_id)
    saved_body = {key: reloaded[key] for key in ("semesters_completed", "results")}
    after_reload = transcript_api.post(api_url, json=saved_body)
    assert after_reload.status_code == 200, after_reload.text
    assert direct.json() == after_reload.json()


def test_invalid_transcript_matches_api_error_and_does_not_overwrite_saved_data(
    repo, stored_user, transcript_api
):
    _, curriculum_code, valid = _fixture(FIXTURES[0])
    store, user_id = stored_user(curriculum_code)
    _save(repo, store, user_id, valid)
    before = store.transcript(user_id)

    invalid = {**valid, "results": [dict(row) for row in valid["results"]]}
    invalid["results"].extend([
        {"course_code": "HUS1011", "semester": 1, "score": 7.0},
        {"course_code": "MAT2400", "semester": 1, "score": 7.0},
        {"course_code": "MAT2501", "semester": 1, "score": 7.0},
    ])
    invalid["results"][3]["score"] = 11.0
    api_error = transcript_api.post(API_URL, json=invalid)
    assert api_error.status_code == 422
    fields = api_error.json()["error"]["details"]["fields"]
    assert fields.keys() == {"results[3].score"}

    with pytest.raises(ValueError) as error:
        _save(repo, store, user_id, invalid)
    path, message = str(error.value).split(": ", 1)
    assert {path: message} == fields
    after = store.transcript(user_id)
    assert after["semesters_completed"] == before["semesters_completed"]
    assert after["results"] == before["results"]


def test_storage_body_preserves_score_semester_course_and_exemption_fields(repo, stored_user):
    store, user_id = stored_user(CURRICULUM)
    body = {
        "semesters_completed": 1,
        "results": [
            {"course_code": "FLF1107", "semester": 1, "exempted": True},
            {"course_code": "HUS1011", "semester": 1, "score": 7},
        ],
    }
    _save(repo, store, user_id, body)
    loaded = store.transcript(user_id)
    assert loaded["results"] == [
        {"course_code": "FLF1107", "semester": 1, "exempted": True},
        {"course_code": "HUS1011", "semester": 1, "score": 7.0},
    ]


def test_invalid_nested_score_keeps_build_student_field_path(repo):
    body = {
        "semesters_completed": 4,
        "results": [
            {"course_code": code, "semester": i + 1, "score": 7.0}
            for i, code in enumerate(("HUS1011", "MAT2400", "MAT2501", "MAT3500"))
        ],
    }
    body["results"][3]["score"] = 11.0
    with pytest.raises(ValueError, match=r"^results\[3\]\.score: điểm số nằm ngoài phạm vi cho phép$"):
        normalize_transcript(
            repo.curriculum(CURRICULUM),
            repo.curriculum_courses(CURRICULUM),
            repo.grade_conversions(CURRICULUM),
            body,
        )


@pytest.mark.parametrize(
    ("score", "expected_status"),
    [
        (3.999, "failed"),
        (4.001, "passed"),
        (3.999999999999999, "failed"),
        (4.000000000000001, "passed"),
        (4.999, "passed"),
        (5.001, "passed"),
        (7.5, "passed"),
        (9.999999999999998, "passed"),
        (10.0, "passed"),
    ],
)
def test_score_precision_survives_api_validation_storage_reload_and_processing(
    score, expected_status, repo, stored_user, transcript_api
):
    store, user_id = stored_user(CURRICULUM)
    body = {"semesters_completed": 1,
            "results": [{"course_code": "HUS1011", "semester": 1, "score": score}]}
    direct = transcript_api.post(API_URL, json=body)
    assert direct.status_code == 200, direct.text

    _save(repo, store, user_id, body)
    reloaded = store.transcript(user_id)
    loaded_score = reloaded["results"][0]["score"]
    assert Decimal(str(loaded_score)) == Decimal(str(score))

    curriculum = repo.curriculum(CURRICULUM)
    courses = repo.curriculum_courses(CURRICULUM)
    conversions = repo.grade_conversions(CURRICULUM)
    direct_student = build_student(curriculum, courses, conversions, body["semesters_completed"], body["results"])
    reloaded_student = build_student(
        curriculum, courses, conversions, reloaded["semesters_completed"], reloaded["results"]
    )
    assert direct_student == reloaded_student
    assert direct_student["latest_attempts"]["HUS1011"]["status"] == expected_status
    assert direct_student["latest_attempts"]["HUS1011"]["score"] == score

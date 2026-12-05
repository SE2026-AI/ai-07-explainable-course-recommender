"""Database-free tests for RULES-8 transcript normalization."""

import pandas as pd
import pytest

from src.rules.transcript import normalize_transcript


def _in_memory_transcript_context():
    """Small rules inputs for tests that must not construct or access a repository."""
    curriculum = {
        "university_code": "TEST",
        "curriculum_code": "TEST-1",
        "pass_score": 5.0,
        "max_score": 10.0,
    }
    courses = pd.DataFrame(
        [
            {
                "course_code": code,
                "credits": 3,
                "block_code": "CORE",
                "block_required_credits": 3,
                "counts_toward_total": True,
                "prerequisite_groups": [],
            }
            for code in ("TST101", "TST102", "TST103", "TST104")
        ]
    )
    conversions = pd.DataFrame(
        [
            {"letter": "A", "min_score": 8.0, "grade_point": 4.0},
            {"letter": "C", "min_score": 5.0, "grade_point": 2.0},
            {"letter": "F", "min_score": 0.0, "grade_point": 0.0},
        ]
    )
    return curriculum, courses, conversions


def test_normalize_transcript_without_database_returns_normalized_request_body():
    curriculum, courses, conversions = _in_memory_transcript_context()
    transcript = {
        "semesters_completed": 2,
        "results": [
            {"course_code": "TST101", "semester": 1, "score": 7, "exempted": False},
            {"course_code": "TST102", "semester": 2, "score": None, "exempted": True},
        ],
    }

    normalized = normalize_transcript(curriculum, courses, conversions, transcript)

    assert normalized == {
        "semesters_completed": 2,
        "results": [
            {"course_code": "TST101", "semester": 1, "score": 7.0},
            {"course_code": "TST102", "semester": 2, "exempted": True},
        ],
    }
    assert isinstance(normalized["results"][0]["score"], float)


def test_normalize_transcript_without_database_preserves_nested_validation_path():
    curriculum, courses, conversions = _in_memory_transcript_context()
    transcript = {
        "semesters_completed": 4,
        "results": [
            {"course_code": code, "semester": i + 1, "score": 7.0}
            for i, code in enumerate(("TST101", "TST102", "TST103", "TST104"))
        ],
    }
    transcript["results"][3]["score"] = 10.1

    with pytest.raises(ValueError, match=r"^results\[3\]\.score: điểm số nằm ngoài phạm vi cho phép$"):
        normalize_transcript(curriculum, courses, conversions, transcript)

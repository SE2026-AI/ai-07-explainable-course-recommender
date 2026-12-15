"""FIX-8 (#92): mọi lỗi `422 validation_error` có câu tiếng Việt, và hai lỗi cùng một trường không ghi đè nhau."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from src.api.app import create_app
from src.api.deps import get_repo
from src.api.errors import validation_error

# Dấu hiệu câu lỗi tiếng Anh mặc định của Pydantic/FastAPI.
ENGLISH = re.compile(r"Field required|Input should|Extra inputs|String should|List should|Value error|valid integer")

CURRICULUM = "/v1/universities/HUS/curricula/HUS-7480113QTD-2022"


class _Sample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(ge=1, le=12)
    name: str = Field(min_length=3)
    codes: list[str] = Field(max_length=2)
    kind: str = "a"

    @field_validator("kind")
    @classmethod
    def _kind(cls, value: str) -> str:
        if value not in ("a", "b"):
            raise ValueError("chỉ nhận a hoặc b")
        return value


def _fields(payload: dict) -> dict[str, str]:
    with pytest.raises(ValidationError) as exc_info:
        _Sample.model_validate(payload)
    return validation_error(exc_info.value.errors()).details["fields"]


def test_builtin_pydantic_errors_are_translated_to_vietnamese():
    fields = _fields({"count": 0, "name": "ab", "codes": ["x", "y", "z"], "kind": "c", "extra": 1})
    assert fields == {
        "count": "Phải lớn hơn hoặc bằng 1.",
        "name": "Phải có ít nhất 3 ký tự.",
        "codes": "Không được quá 2 phần tử.",
        "kind": "chỉ nhận a hoặc b",
        "extra": "Trường này không được phép.",
    }
    assert _fields({})["count"] == "Thiếu trường bắt buộc."
    assert _fields({"count": "abc", "name": "abc", "codes": []})["count"] == "Phải là số nguyên."


def test_two_errors_on_the_same_field_are_joined_not_overwritten():
    fields = validation_error([
        {"type": "missing", "loc": ("body", "x"), "msg": "Field required"},
        {"type": "int_type", "loc": ("body", "x"), "msg": "Input should be a valid integer"},
        {"type": "missing", "loc": ("body", "x"), "msg": "Field required"},
    ]).details["fields"]
    assert fields == {"x": "Thiếu trường bắt buộc.; Phải là số nguyên."}


def test_custom_errors_keep_their_own_vietnamese_message():
    fields = validation_error([
        {"type": "email_format", "loc": ("body", "email"), "msg": "Email không đúng định dạng."},
        {"loc": ("query", "email"), "msg": "Email tìm kiếm không được để trống."},
    ]).details["fields"]
    assert fields == {"email": "Email không đúng định dạng.; Email tìm kiếm không được để trống."}


def test_literal_choices_are_listed_in_vietnamese():
    fields = validation_error([
        {"type": "literal_error", "loc": ("body", "status"), "msg": "Input should be 'a' or 'b'",
         "ctx": {"expected": "'a' or 'b'"}},
    ]).details["fields"]
    assert fields == {"status": "Phải là một trong các giá trị: 'a' hoặc 'b'."}


BAD_REQUESTS = [
    ("POST", f"{CURRICULUM}/transcript", {"results": []}),
    ("POST", f"{CURRICULUM}/transcript", {"semesters_completed": "hai", "results": []}),
    ("POST", f"{CURRICULUM}/transcript", {"semesters_completed": 1, "results": [], "x": 1}),
    ("POST", f"{CURRICULUM}/transcript", {"semesters_completed": 1, "results": [{"course_code": "MAT2400"}]}),
    ("POST", f"{CURRICULUM}/recommendations", {"semesters_completed": 0, "results": [], "min_credits": 5}),
    ("POST", f"{CURRICULUM}/recommendations", {"semesters_completed": 0, "results": [], "skip": "MAT2400"}),
    ("POST", f"{CURRICULUM}/plan-check", {"semesters_completed": 0, "results": [], "course_codes": [1]}),
    ("POST", f"{CURRICULUM}/plan-check", None),
    ("POST", "/v2/auth/register", {"email": "a@b.vn"}),
    ("POST", "/v2/auth/login", {"email": 5, "password": "x"}),
]


@pytest.mark.parametrize(("method", "path", "payload"), BAD_REQUESTS)
def test_every_422_over_http_is_in_vietnamese(repo, method, path, payload):
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.request(method, path, json=payload, headers={"Origin": "http://testserver"})
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"]["fields"], response.text
    assert not ENGLISH.search(response.text), response.text


def test_missing_required_field_over_http(repo):
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(f"{CURRICULUM}/transcript", json={"results": []})
    assert response.json()["error"]["details"]["fields"] == {"semesters_completed": "Thiếu trường bắt buộc."}

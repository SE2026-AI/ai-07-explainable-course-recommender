"""Kiểm thử tự động 14 endpoint API v1 theo hợp đồng api-contract.md."""
from __future__ import annotations

import ast
import copy
import json
import pathlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.api.app import create_app
from src.api.deps import get_repo
from src.api.routers import transcript as transcript_router
from src.data.repository import Repository
from src.recommender import ALGORITHM_VERSION

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def api_client(repo):
    """TestClient dùng dữ liệu repo thật (chỉ HUS)."""
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture(scope="session")
def api_client_all(repo_all):
    """TestClient dùng repo_all (HUS + DEMO)."""
    app = create_app()
    app.dependency_overrides[get_repo] = lambda: repo_all
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture(scope="session")
def api_client_no_db():
    """TestClient KHÔNG cần DB – dùng mock repo. Dành cho test 404 route, 503, v.v."""
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


# =====================================================================
# 1. GET /v1/health
# =====================================================================

def test_health(api_client: TestClient, repo, monkeypatch: pytest.MonkeyPatch):
    """GET /v1/health trả 200, không bọc meta.

    /health không đi qua Depends(get_repo) nên phải thay `_create_repo` bằng repo kiểm thử; nếu không,
    test sẽ nối vào database thật ở DATABASE_URL (có thể chưa nạp dữ liệu, như trên CI).
    """
    monkeypatch.setattr("src.api.routers.system._create_repo", lambda: repo)
    r = api_client.get("/v1/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["database"] == "up"
    assert "meta" not in data


# =====================================================================
# 2. GET /v1/meta
# =====================================================================

def test_meta(api_client: TestClient):
    """GET /v1/meta (mục 6.1) trả đủ các trường cấu hình."""
    r = api_client.get("/v1/meta")
    assert r.status_code == 200
    data = r.json()
    assert data["api_version"] == "1.0.0"
    assert data["schema_version"] == "3.0.0"
    assert data["algorithm"] == "rule_based_weighted"
    assert data["algorithm_version"] == ALGORITHM_VERSION
    assert data["default_term"] == "20261"
    assert "HUS-7480113QTD-2022" in data["curriculum_codes"]


# =====================================================================
# 3. GET /v1/universities
# =====================================================================

def test_universities(api_client: TestClient):
    """GET /v1/universities trả danh sách trường."""
    r = api_client.get("/v1/universities")
    assert r.status_code == 200
    unis = r.json()
    assert isinstance(unis, list)
    codes = [u["university_code"] for u in unis]
    assert "HUS" in codes


# =====================================================================
# 4. GET /v1/universities/{uni}/terms
# =====================================================================

def test_terms_success(api_client: TestClient):
    """GET /v1/universities/HUS/terms trả danh sách kỳ sắp theo code tăng dần."""
    r = api_client.get("/v1/universities/HUS/terms")
    assert r.status_code == 200
    terms = r.json()
    assert len(terms) > 0
    codes = [t["term_code"] for t in terms]
    assert codes == sorted(codes)
    assert any(t["term_code"] == "20261" for t in terms)


def test_terms_university_not_found(api_client: TestClient):
    """Trường không tồn tại -> 404 university_not_found."""
    r = api_client.get("/v1/universities/UNKNOWN_UNI/terms")
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "university_not_found"
    assert isinstance(err["details"], dict)
    assert "request_id" not in err


# =====================================================================
# 5. GET /v1/universities/{uni}/curricula
# =====================================================================

def test_curricula_of_university(api_client: TestClient):
    """GET /v1/universities/HUS/curricula trả danh sách khung của trường."""
    r = api_client.get("/v1/universities/HUS/curricula")
    assert r.status_code == 200
    curricula = r.json()
    assert len(curricula) >= 2
    for c in curricula:
        assert c["university_code"] == "HUS"


# =====================================================================
# 6. GET /v1/universities/{uni}/curricula/{curriculum_code}
# =====================================================================

def test_curriculum_detail(api_client: TestClient):
    """GET /v1/universities/HUS/curricula/HUS-7480113QTD-2022 (mục 6.2)."""
    r = api_client.get("/v1/universities/HUS/curricula/HUS-7480113QTD-2022")
    assert r.status_code == 200
    data = r.json()
    assert data["curriculum_code"] == "HUS-7480113QTD-2022"
    assert data["university_code"] == "HUS"
    assert "blocks" in data
    blocks = data["blocks"]
    assert len(blocks) > 0
    # Khối gốc có parent_block_code là null
    root_blocks = [b for b in blocks if b["parent_block_code"] is None]
    assert len(root_blocks) >= 1


def test_curriculum_not_found_wrong_university(api_client_all: TestClient):
    """Mã khung không thuộc trường trong đường dẫn -> 404 curriculum_not_found (mục 1.3)."""
    r = api_client_all.get("/v1/universities/DEMO/curricula/HUS-7480113QTD-2022")
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "curriculum_not_found"


# =====================================================================
# 7. GET /v1/universities/{uni}/curricula/{curriculum_code}/courses
# =====================================================================

def test_curriculum_courses(api_client: TestClient):
    """GET /v1/universities/HUS/curricula/HUS-7480113QTD-2022/courses (mục 6.3)."""
    r = api_client.get("/v1/universities/HUS/curricula/HUS-7480113QTD-2022/courses")
    assert r.status_code == 200
    data = r.json()
    assert data["curriculum_code"] == "HUS-7480113QTD-2022"
    assert data["count"] == len(data["courses"])
    assert data["count"] > 0
    c0 = data["courses"][0]
    assert "course_code" in c0
    assert "prerequisite_groups" in c0
    assert isinstance(c0["prerequisite_groups"], list)


# =====================================================================
# 8. GET /v1/data-issues
# =====================================================================

def test_data_issues(api_client: TestClient):
    """GET /v1/data-issues (mục 6.8)."""
    r = api_client.get("/v1/data-issues")
    assert r.status_code == 200
    data = r.json()
    assert "count" in data
    assert "issues" in data
    assert data["count"] == len(data["issues"])
    assert data["count"] > 0


# =====================================================================
# 9. Bất biến lỗi & Định dạng lỗi chung (mục 5)
# =====================================================================

def test_invariant_error_format(api_client_all: TestClient):
    """Mọi phản hồi từ 400 trở lên khớp lược đồ ở mục 5."""
    r_404 = api_client_all.get("/v1/universities/UNKNOWN_UNI/terms")
    assert r_404.status_code == 404
    body = r_404.json()
    assert "error" in body
    err = body["error"]
    assert "code" in err and isinstance(err["code"], str)
    assert "message" in err and isinstance(err["message"], str)
    assert "details" in err and isinstance(err["details"], dict)
    assert "request_id" not in err

    # 422
    app = create_app()

    @app.get("/v1/test-validation-invariant")
    def dummy_route(param: int):
        return {"param": param}

    client = TestClient(app)
    r_422 = client.get("/v1/test-validation-invariant?param=not-an-int")
    assert r_422.status_code == 422
    err_422 = r_422.json()["error"]
    assert err_422["code"] == "validation_error"
    assert isinstance(err_422["details"], dict)
    assert "request_id" not in err_422


def test_validation_error_format():
    """Kiểm tra định dạng lỗi 422 validation_error theo hợp đồng mục 5."""
    app = create_app()

    @app.get("/v1/test-validation")
    def dummy_route(param: int):
        return {"param": param}

    client = TestClient(app)
    r = client.get("/v1/test-validation?param=not-an-int")
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert isinstance(err["details"], dict)
    assert "fields" in err["details"]
    assert "param" in err["details"]["fields"]
    assert "request_id" not in err


def test_route_not_found(api_client_no_db: TestClient):
    """Đường dẫn không tồn tại -> 404 route_not_found."""
    r = api_client_no_db.get("/v1/nonexistent-route-xyz")
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "route_not_found"
    assert isinstance(err["details"], dict)
    assert "request_id" not in err


def test_method_not_allowed(api_client_no_db: TestClient):
    """Phương thức HTTP không hỗ trợ -> 405 method_not_allowed."""
    r = api_client_no_db.post("/v1/health")
    assert r.status_code == 405
    err = r.json()["error"]
    assert err["code"] == "method_not_allowed"
    assert isinstance(err["details"], dict)
    assert "request_id" not in err


def test_internal_error_format():
    """Kiểm tra định dạng lỗi 500 internal_error không lộ chi tiết nội bộ."""
    app = create_app()

    @app.get("/v1/test-crash")
    def dummy_crash():
        raise RuntimeError("Secret DB connection string failed!")

    client = TestClient(app, raise_server_exceptions=False)
    r = client.get("/v1/test-crash")
    assert r.status_code == 500
    err = r.json()["error"]
    assert err["code"] == "internal_error"
    assert "Secret DB connection string" not in r.text
    assert "request_id" not in err


def test_openapi_matches_committed_file():
    """docs/api/openapi.json đã commit phải khớp với app.openapi()."""
    committed_path = PROJECT_ROOT / "docs" / "api" / "openapi.json"
    assert committed_path.exists(), "docs/api/openapi.json chưa tồn tại"

    committed = json.loads(committed_path.read_text(encoding="utf-8"))
    current = create_app().openapi()

    def _normalize(spec: dict) -> dict:
        # Chuẩn hóa khác biệt giữa Pydantic 2.9 (không có additionalProperties) và Pydantic 2.10+ (có additionalProperties: True)

        s = copy.deepcopy(spec)

        def _clean(d):
            if isinstance(d, dict):
                if d.get("title") == "Details" and d.get("type") == "object":
                    d.pop("additionalProperties", None)
                for v in d.values():
                    _clean(v)
            elif isinstance(d, list):
                for x in d:
                    _clean(x)

        _clean(s)
        return s

    assert _normalize(committed) == _normalize(current), "docs/api/openapi.json không khớp với app.openapi()"


# =====================================================================
# 10. Gaps & Schema Invariants (mục catalog & system)
# =====================================================================

def test_no_inapplicable_nulls_in_catalog_and_system(api_client_all: TestClient):
    """Lỗi 5: null rò rỉ ở catalog và system.

    Duyệt đệ quy mọi phản hồi catalog & system, chỉ chấp nhận null ở tập khóa được phép:
    parent_block_code, effective_to_cohort.
    """
    client = api_client_all
    allowed_null_keys = {"parent_block_code", "effective_to_cohort"}

    def assert_no_forbidden_null(obj, path=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                cur_path = f"{path}.{k}" if path else k
                if v is None:
                    assert k in allowed_null_keys, (
                        f"Phát hiện null không hợp lệ tại '{cur_path}' (khóa '{k}' không nằm trong {allowed_null_keys})"
                    )
                else:
                    assert_no_forbidden_null(v, cur_path)
        elif isinstance(obj, list):
            for i, it in enumerate(obj):
                assert_no_forbidden_null(it, f"{path}[{i}]")

    urls = [
        "/v1/meta",
        "/v1/universities",
        "/v1/data-issues",
        "/v1/universities/HUS/terms",
        "/v1/universities/HUS/curricula",
        "/v1/universities/HUS/curricula/HUS-7480113QTD-2022",
        "/v1/universities/HUS/curricula/HUS-7480113QTD-2022/courses",
    ]

    for url in urls:
        resp = client.get(url)
        assert resp.status_code == 200, f"{url} trả về {resp.status_code}: {resp.text}"
        assert_no_forbidden_null(resp.json(), path=url)


def test_no_sql_outside_data_layer():
    """Lỗi 6: SQL trong tầng API (_q / SELECT ngoài src/data/).

    Quét AST mọi file .py dưới src/api/, src/rules/, src/recommender/, src/explain/:
    Khẳng định KHÔNG có lời gọi _q( và KHÔNG có chuỗi 'SELECT ' (bỏ qua docstring/comment).
    """
    dirs_to_check = ["src/api", "src/rules", "src/recommender", "src/explain"]

    violations = []

    for d in dirs_to_check:
        dir_path = PROJECT_ROOT / d
        if not dir_path.exists():
            continue
        for py_file in dir_path.rglob("*.py"):
            with open(py_file, "r", encoding="utf-8") as f:
                code = f.read()
            tree = ast.parse(code, filename=str(py_file))

            docstring_nodes = set()
            for node in ast.walk(tree):
                if (
                    isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                    and node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    docstring_nodes.add(node.body[0].value)

            for node in ast.walk(tree):
                # 1. Kiểm tra gọi hàm _q(...)
                if isinstance(node, ast.Call):
                    is_q = (
                        (isinstance(node.func, ast.Attribute) and node.func.attr == "_q")
                        or (isinstance(node.func, ast.Name) and node.func.id == "_q")
                    )
                    if is_q:
                        violations.append(
                            f"{py_file.relative_to(PROJECT_ROOT)}:{node.lineno}: Gọi hàm nội bộ '_q'"
                        )

                # 2. Kiểm tra chuỗi chứa 'SELECT ' ngoài docstring
                if (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and node not in docstring_nodes
                    and "SELECT " in node.value.upper()
                ):
                    violations.append(
                        f"{py_file.relative_to(PROJECT_ROOT)}:{node.lineno}: Chứa chuỗi SQL '{node.value.strip()[:40]}...'"
                    )

    assert not violations, "Phát hiện SQL / _q vi phạm kiến trúc data-model:\n" + "\n".join(violations)


def test_openapi_enums_enforced():
    """Lỗi 7: Khóa hợp đồng bằng kiểu dữ liệu (Literal enums + xuất lại OpenAPI).

    Đọc docs/api/openapi.json và khẳng định các trường enum được khai báo chính xác.
    """
    openapi_path = PROJECT_ROOT / "docs" / "api" / "openapi.json"
    assert openapi_path.exists(), "docs/api/openapi.json chưa tồn tại"

    with open(openapi_path, "r", encoding="utf-8") as f:
        spec = json.load(f)

    schemas = spec.get("components", {}).get("schemas", {})

    expected_enums = {
        ("CurriculumBlockOut", "selection_rule"): {
            "all",
            "choose_credits",
            "container",
        },
        ("DataIssueItemOut", "status"): {
            "open",
            "resolved_in_data",
            "closed",
        },
        ("CourseStatusItemOut", "status"): {
            "passed",
            "block_complete",
            "missing_prerequisite",
            "retake",
            "eligible",
        },
    }

    errors = []
    for (schema_name, field_name), exp_set in expected_enums.items():
        schema = schemas.get(schema_name)
        if not schema:
            errors.append(f"Schema '{schema_name}' không tồn tại trong openapi.json")
            continue
        field_prop = schema.get("properties", {}).get(field_name, {})
        actual_enum = field_prop.get("enum")
        if actual_enum is None:
            errors.append(f"'{schema_name}.{field_name}' không có trường 'enum' trong OpenAPI spec")
        elif set(actual_enum) != exp_set:
            errors.append(
                f"'{schema_name}.{field_name}' enum không khớp. Nhận được: {set(actual_enum)}, Kỳ vọng: {exp_set}"
            )

    assert not errors, "Các trường enum OpenAPI chưa được khóa đúng hợp đồng:\n" + "\n".join(errors)


# =====================================================================
# 11. Health Database Down & CleanJSONResponse (API-3)
# =====================================================================

def test_health_database_down():
    """GET /v1/health trả 503 theo §5 khi kết nối DB lỗi."""
    from unittest.mock import MagicMock, patch

    mock_repo = MagicMock()
    mock_repo.setting.side_effect = RuntimeError("Mất kết nối database PostgreSQL")

    with patch("src.api.routers.system._create_repo", return_value=mock_repo):
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        r = client.get("/v1/health")

    assert r.status_code == 503
    body = r.json()
    # Phải tuân thủ §5 envelope
    assert "error" in body
    err = body["error"]
    assert err["code"] == "service_unavailable"
    assert isinstance(err["message"], str) and len(err["message"]) > 0
    assert isinstance(err["details"], dict)
    assert err["details"]["database"] == "down"


def test_health_database_down_create_repo_fails():
    """GET /v1/health trả 503 theo §5 khi _create_repo() raise Exception (DB không kết nối được)."""
    from unittest.mock import patch

    with patch("src.api.routers.system._create_repo", side_effect=RuntimeError("Connection refused")):
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        r = client.get("/v1/health")

    assert r.status_code == 503
    err = r.json()["error"]
    assert err["code"] == "service_unavailable"
    assert err["details"]["database"] == "down"
    # Không lộ thông tin nội bộ
    assert "Connection refused" not in r.text


def test_clean_json_response_null_handling():
    """Kiểm tra CleanJSONResponse và drop_inapplicable_nulls:

    - Không xóa null trong các dict tự do (reasons[].data, violations[].data).
    - Giữ null ở các trường được phép: gpa, parent_block_code, effective_to_cohort,
      last_attempt.score, last_attempt.letter_grade.
    - Lọc bỏ inapplicable null ở các trường khác.
    """
    from src.api.serialization import drop_inapplicable_nulls

    raw_payload = {
        "university_code": "HUS",
        "gpa": None,
        "items": [
            {
                "course_code": "MAT1001",
                "score": 8.0,
                "reasons": [
                    {
                        "code": "unlocks",
                        "contribution": 1.5,
                        "data": {"count": 5, "missing_extra_field": None},
                    }
                ],
            }
        ],
        "courses": [
            {
                "course_code": "MAT2505",
                "last_attempt": {
                    "term_code": "20251",
                    "attempt_no": 1,
                    "score": None,
                    "letter_grade": None,
                },
                "missing_prerequisites": None,
            }
        ],
        "extra_null_field": None,
    }

    cleaned = drop_inapplicable_nulls(raw_payload)

    assert "extra_null_field" not in cleaned
    assert "missing_prerequisites" not in cleaned["courses"][0]
    assert cleaned["gpa"] is None
    assert cleaned["courses"][0]["last_attempt"]["score"] is None
    assert cleaned["courses"][0]["last_attempt"]["letter_grade"] is None
    assert cleaned["items"][0]["reasons"][0]["data"]["missing_extra_field"] is None


# =====================================================================
# 12. Endpoints Sinh Viên: profile & course-status (API-1)
# =====================================================================

def test_student_profile_t03(api_client_all: TestClient):
    """GET .../profile cho sinh viên T03 (mục 6.4) khớp dữ liệu hợp đồng."""
    r = api_client_all.get("/v1/universities/HUS/students/T03/profile?term=20261")
    assert r.status_code == 200
    data = r.json()
    assert data["university_code"] == "HUS"
    assert data["student_code"] == "T03"
    assert data["full_name"] == "Sinh viên test HUS T03"
    assert data["curriculum_code"] == "HUS-7480113QTD-2022"
    assert data["major_code"] == "7480113QTD"
    assert data["major_name"] == "Khoa học máy tính và thông tin"
    assert data["cohort_year"] == 2025
    assert data["year_of_study"] == 2
    assert data["term"] == "20261"
    assert data["target_semester"] == 3
    assert data["credits_earned"] == 34
    assert data["credits_outstanding"] == 3
    assert data["total_credits"] == 129
    assert data["gpa"] == 2.76
    assert data["max_credits_per_term"] == 40
    assert data["interests"] == ["phan_mem"]
    assert data["outstanding_courses"] == ["MAT2505"]

    expected_blocks = [
        {"block_code": "I.1", "required_credits": 16, "earned_credits": 8, "counts_toward_total": True},
        {"block_code": "I.2", "required_credits": 5, "earned_credits": 5, "counts_toward_total": True},
        {"block_code": "II", "required_credits": 5, "earned_credits": 2, "counts_toward_total": True},
        {"block_code": "IV", "required_credits": 28, "earned_credits": 13, "counts_toward_total": True},
        {"block_code": "V.1", "required_credits": 49, "earned_credits": 6, "counts_toward_total": True},
    ]
    assert data["blocks"] == expected_blocks


def test_graduation_conditions_are_exposed_for_database_and_self_entered_transcripts(api_client_all: TestClient):
    """Điều kiện tốt nghiệp dùng chung qua phản hồi DB-backed và bảng điểm tự nhập."""
    profile = api_client_all.get("/v1/universities/HUS/students/T03/profile?term=20261")
    assert profile.status_code == 200
    profile_data = profile.json()
    assert profile_data["total_credits"] == 129
    assert profile_data["graduation_conditions"] == [{
        "block_code": "I.3",
        "block_name": "Kỹ năng bổ trợ",
        "met": False,
        "missing_courses": ["HUS1012"],
        "text": "Chưa hoàn thành điều kiện tốt nghiệp Kỹ năng bổ trợ: cần đạt Kỹ năng bổ trợ (HUS1012). "
                "Khối này không tính vào 129 tín chỉ tốt nghiệp.",
    }]
    assert set(profile_data["graduation_conditions"][0]) == {
        "block_code", "block_name", "met", "missing_courses", "text",
    }

    transcript = api_client_all.post(
        "/v1/universities/HUS/curricula/HUS-7480113QTD-2022/transcript",
        json={"semesters_completed": 1, "results": [{
            "course_code": "HUS1012", "semester": 1, "exempted": True,
        }]},
    )
    assert transcript.status_code == 200, transcript.text
    transcript_data = transcript.json()
    assert transcript_data["graduation_conditions"] == [{
        "block_code": "I.3",
        "block_name": "Kỹ năng bổ trợ",
        "met": True,
        "missing_courses": [],
        "text": "Đã hoàn thành điều kiện tốt nghiệp Kỹ năng bổ trợ. "
                "Khối này không tính vào 129 tín chỉ tốt nghiệp.",
    }]
    assert transcript_data["credits_earned"] == 0


def test_database_profile_counts_exempted_graduation_course_as_passed(api_client_all: TestClient, repo_all):
    """The DB latest-result path treats an exempted qualifying course as passed for the profile condition."""
    result = repo_all._q(
        """SELECT r.id, r.status, r.score, r.letter_grade, r.grade_point
           FROM course_results r
           JOIN students s ON s.id = r.student_id
           JOIN courses c ON c.id = r.course_id
           JOIN terms t ON t.id = r.term_id
           WHERE s.student_code = 'T15' AND c.code = 'HUS1012' AND t.code = '20251'"""
    ).iloc[0]
    params = {key: (None if result[key] is None else result[key])
              for key in ("score", "letter_grade", "grade_point")}
    params["result_id"] = int(result["id"])
    try:
        with repo_all.engine.begin() as conn:
            conn.execute(
                text("""UPDATE course_results
                        SET status = 'exempted', score = NULL, letter_grade = NULL, grade_point = NULL
                        WHERE id = :result_id"""),
                {"result_id": params["result_id"]},
            )

        student = repo_all.student("HUS", "T15", "20261")
        assert "HUS1012" in student["passed_courses"]
        assert student["latest_attempts"]["HUS1012"]["status"] == "exempted"

        response = api_client_all.get("/v1/universities/HUS/students/T15/profile?term=20261")
        assert response.status_code == 200, response.text
        assert response.json()["graduation_conditions"] == [{
            "block_code": "I.3",
            "block_name": "Kỹ năng bổ trợ",
            "met": True,
            "missing_courses": [],
            "text": "Đã hoàn thành điều kiện tốt nghiệp Kỹ năng bổ trợ. "
                    "Khối này không tính vào 129 tín chỉ tốt nghiệp.",
        }]
    finally:
        with repo_all.engine.begin() as conn:
            conn.execute(
                text("""UPDATE course_results
                        SET status = :status, score = :score, letter_grade = :letter_grade,
                            grade_point = :grade_point
                        WHERE id = :result_id"""),
                {**params, "status": str(result["status"])},
            )


def test_student_profile_target_semester_by_term(api_client_all: TestClient):
    """Mục 2.1: target_semester và year_of_study của profile thay đổi chính xác theo term."""
    # Kỳ 20251: năm 1, kỳ 1 -> target_semester = 1, year_of_study = 1
    r1 = api_client_all.get("/v1/universities/HUS/students/T03/profile?term=20251")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["term"] == "20251"
    assert d1["year_of_study"] == 1
    assert d1["target_semester"] == 1

    # Kỳ 20252: năm 1, kỳ 2 -> target_semester = 2, year_of_study = 1
    r2 = api_client_all.get("/v1/universities/HUS/students/T03/profile?term=20252")
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["term"] == "20252"
    assert d2["year_of_study"] == 1
    assert d2["target_semester"] == 2

    # Kỳ 20261: năm 2, kỳ 1 -> target_semester = 3, year_of_study = 2
    r3 = api_client_all.get("/v1/universities/HUS/students/T03/profile?term=20261")
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["term"] == "20261"
    assert d3["year_of_study"] == 2
    assert d3["target_semester"] == 3


def test_student_profile_null_gpa(api_client_all: TestClient):
    """Sinh viên T01 năm 1 chưa có điểm thì gpa là null (mục 3.2 và 6.4)."""
    r = api_client_all.get("/v1/universities/HUS/students/T01/profile")
    assert r.status_code == 200
    data = r.json()
    assert data["student_code"] == "T01"
    assert data["gpa"] is None
    assert ('"gpa":null' in r.text) or ('"gpa": null' in r.text)


def test_student_profile_errors(api_client_all: TestClient):
    """Kiểm tra các mã lỗi 404 cho sinh viên: university_not_found, student_not_found, term_not_found."""
    # 404 university_not_found
    r1 = api_client_all.get("/v1/universities/UNKNOWN/students/T03/profile")
    assert r1.status_code == 404
    assert r1.json()["error"]["code"] == "university_not_found"

    # 404 student_not_found
    r2 = api_client_all.get("/v1/universities/HUS/students/UNKNOWN/profile")
    assert r2.status_code == 404
    assert r2.json()["error"]["code"] == "student_not_found"

    # 404 term_not_found
    r3 = api_client_all.get("/v1/universities/HUS/students/T03/profile?term=99999")
    assert r3.status_code == 404
    assert r3.json()["error"]["code"] == "term_not_found"


def test_student_no_primary_program(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """Lỗi 409 no_primary_program khi sinh viên không có CTĐT chính hoạt động."""
    orig_programs = Repository.student_programs

    def mock_programs(self, university_code, student_code):
        df = orig_programs(self, university_code, student_code).copy()
        if student_code == "T03":
            df["is_primary"] = False
        return df

    monkeypatch.setattr(Repository, "student_programs", mock_programs)
    r = api_client_all.get("/v1/universities/HUS/students/T03/profile")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "no_primary_program"


def test_course_status_summary_matches_expected_for_all_test_students(api_client_all: TestClient):
    """Summary của course-status khớp expected_course_status.csv cho toàn bộ sinh viên kiểm thử."""
    import pandas as pd
    expected_df = pd.read_csv(PROJECT_ROOT / "test" / "fixtures" / "students" / "expected_course_status.csv")
    students_in_test = expected_df[["university_code", "student_code"]].drop_duplicates()

    for _, s_row in students_in_test.iterrows():
        u = str(s_row["university_code"])
        s = str(s_row["student_code"])
        r = api_client_all.get(f"/v1/universities/{u}/students/{s}/course-status")
        assert r.status_code == 200, f"Sinh viên {u}/{s} lỗi: {r.text}"
        data = r.json()
        summary = data["summary"]

        s_expected = expected_df[(expected_df["university_code"] == u) & (expected_df["student_code"] == s)]
        counts = s_expected["expected_status"].value_counts().to_dict()

        for status_key in ("passed", "retake", "eligible", "missing_prerequisite", "block_complete"):
            exp_val = counts.get(status_key, 0)
            act_val = summary.get(status_key, 0)
            assert act_val == exp_val, f"Sinh viên {u}/{s}: trạng thái {status_key} mong đợi {exp_val}, nhận {act_val}"

        total_courses = len(data["courses"])
        assert sum(summary.values()) == total_courses


def test_course_status_example_t03(api_client_all: TestClient):
    """GET .../course-status cho T03 (mục 6.5) trả đúng trạng thái các môn mẫu."""
    r = api_client_all.get("/v1/universities/HUS/students/T03/course-status?term=20261")
    assert r.status_code == 200
    data = r.json()
    assert data["university_code"] == "HUS"
    assert data["student_code"] == "T03"
    assert data["curriculum_code"] == "HUS-7480113QTD-2022"
    assert data["term"] == "20261"
    assert data["summary"] == {"passed": 10, "retake": 1, "eligible": 15, "missing_prerequisite": 33, "block_complete": 6}

    courses_by_code = {c["course_code"]: c for c in data["courses"]}
    assert courses_by_code["MAT2505"]["status"] == "retake"
    assert courses_by_code["MAT2505"]["last_attempt"]["score"] == 3.0
    assert courses_by_code["MAT2505"]["last_attempt"]["letter_grade"] == "F"

    assert courses_by_code["MAT3533"]["status"] == "missing_prerequisite"
    assert courses_by_code["MAT3533"]["missing_prerequisites"] == [["MAT2323"]]

    assert courses_by_code["FLF1207"]["status"] == "block_complete"
    assert courses_by_code["FLF1207"]["block"]["block_code"] == "I.2"

    assert courses_by_code["MAT2323"]["status"] == "eligible"

    assert courses_by_code["PHI1006"]["status"] == "passed"
    assert courses_by_code["PHI1006"]["last_attempt"]["score"] == 7.5


def test_course_status_integration_with_stub(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """Kiểm tra ghép nối course-status với stub status_text (chờ EXPLAIN-1)."""
    import src.explain
    monkeypatch.setattr(
        src.explain,
        "status_text",
        lambda course, detail, names: f"Giải thích cho {course['course_code']}",
        raising=False,
    )

    r = api_client_all.get("/v1/universities/HUS/students/T03/course-status?term=20261")
    assert r.status_code == 200
    data = r.json()
    courses_by_code = {c["course_code"]: c for c in data["courses"]}
    assert courses_by_code["MAT2505"]["status"] == "retake"
    assert courses_by_code["MAT2505"]["text"] == "Giải thích cho MAT2505"


# =====================================================================
# 13. Gợi ý học phần & Kế hoạch (API-2)
# =====================================================================

def test_recommendations_limits_and_weights_validation(api_client_all: TestClient):
    """Kiểm tra validation cho limit, weights và assumptions ở recommendations."""
    # limit ngoài khoảng [1, 20]
    r1 = api_client_all.get("/v1/universities/HUS/students/T03/recommendations?limit=0")
    assert r1.status_code == 422
    assert r1.json()["error"]["code"] == "validation_error"

    r2 = api_client_all.get("/v1/universities/HUS/students/T03/recommendations?limit=25")
    assert r2.status_code == 422
    assert r2.json()["error"]["code"] == "validation_error"

    # weights có trọng số âm
    r3 = api_client_all.post(
        "/v1/universities/HUS/students/T03/recommendations",
        json={"weights": {"overdue": -1.0}},
    )
    assert r3.status_code == 422
    assert r3.json()["error"]["code"] == "validation_error"

    # weights có khóa lạ
    r4 = api_client_all.post(
        "/v1/universities/HUS/students/T03/recommendations",
        json={"weights": {"unknown_weight": 2.0}},
    )
    assert r4.status_code == 422
    assert r4.json()["error"]["code"] == "validation_error"


def test_plan_check_credits(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """POST .../plan-check tính total_credits (17 tín chỉ) và max_credits_per_term (40 tín chỉ).

    Kiểm tra bất biến §6.7:
    - Bỏ trùng: mã môn lặp lại không cộng dồn tín chỉ nhiều lần.
    - Khối không tích lũy: môn thuộc khối có counts_toward_total = False (ví dụ HUS1012 khối I.3) không tính vào
      tổng tín chỉ tốt nghiệp, nhưng VẪN cộng vào total_credits của học kỳ (lỗi số 1 của review 27/11).
    """
    import src.explain
    import src.rules.plan
    monkeypatch.setattr(src.rules.plan, "check_plan", lambda *a: [])
    monkeypatch.setattr(src.explain, "violation_text", lambda *a: "")

    body = {
        "term": "20261",
        "course_codes": ["MAT2505", "MAT2323", "MAT2503", "PHI1002", "HIS1056", "MAT3533"],
    }
    r = api_client_all.post("/v1/universities/HUS/students/T03/plan-check", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["total_credits"] == 17
    assert data["max_credits_per_term"] == 40
    assert data["university_code"] == "HUS"
    assert data["student_code"] == "T03"
    assert data["valid"] is True

    # Thêm môn HUS1012 (khối I.3 có counts_toward_total = False, 3 tín chỉ)
    # và lặp lại môn MAT2505 -> 17 + 3 = 20: HUS1012 chiếm tín chỉ của học kỳ, MAT2505 chỉ cộng một lần
    body_with_extra = {
        "term": "20261",
        "course_codes": [
            "MAT2505", "MAT2323", "MAT2503", "PHI1002", "HIS1056", "MAT3533",
            "HUS1012",  # counts_toward_total = False, vẫn tính vào tín chỉ học kỳ
            "MAT2505",  # mã môn trùng lặp
        ],
    }
    r2 = api_client_all.post("/v1/universities/HUS/students/T03/plan-check", json=body_with_extra)
    assert r2.status_code == 200
    assert r2.json()["total_credits"] == 20


def test_plan_check_violations_contract(api_client_all: TestClient):
    """Kiểm tra các bất biến của plan-check (§6.7, §7) khi có RULES-2 và EXPLAIN-1."""
    body = {
        "term": "20261",
        "course_codes": ["MAT2505", "MAT2323", "MAT2503", "PHI1002", "HIS1056", "MAT3533"],
    }
    r = api_client_all.post("/v1/universities/HUS/students/T03/plan-check", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["total_credits"] == 17
    assert data["max_credits_per_term"] == 40

    violation_codes = [v["code"] for v in data["violations"]]
    violation_courses = [v.get("course_code") for v in data["violations"]]
    assert "missing_prerequisite" in violation_codes
    assert "MAT3533" in violation_courses

    assert (len(data["violations"]) == 0) == data["valid"]


def test_recommendations_contract_invariants(api_client_all: TestClient):
    """Bất biến §7 cho recommendations."""
    import pandas as pd

    r = api_client_all.get("/v1/universities/HUS/students/T03/recommendations?term=20261&limit=5")
    assert r.status_code == 200
    data = r.json()

    exp_status_df = pd.read_csv(PROJECT_ROOT / "test" / "fixtures" / "students" / "expected_course_status.csv")
    t03_status = exp_status_df[
        (exp_status_df["university_code"] == "HUS") & (exp_status_df["student_code"] == "T03")
    ].set_index("course_code")["expected_status"].to_dict()

    for item in data["items"]:
        c_code = item["course_code"]
        assert c_code in t03_status
        assert t03_status[c_code] in ("eligible", "retake")

    for item in data["items"]:
        contrib_sum = sum(reason["contribution"] for reason in item["reasons"])
        assert item["score"] == round(contrib_sum, 4)

    resp_weights = data["weights"]
    for item in data["items"]:
        for reason in item["reasons"]:
            assert reason["code"] in resp_weights

    r_cs = api_client_all.get("/v1/universities/HUS/students/T03/course-status?term=20261")
    assert r_cs.status_code == 200
    cs_data = r_cs.json()
    cs_not_eligible_codes = [c["course_code"] for c in cs_data["courses"] if c["status"] not in ("eligible", "retake")]
    rec_not_eligible_codes = [c["course_code"] for c in data["not_eligible"]]
    assert rec_not_eligible_codes == cs_not_eligible_codes

    r_repeat = api_client_all.get("/v1/universities/HUS/students/T03/recommendations?term=20261&limit=5")
    assert r.content == r_repeat.content


def test_recommendations_precision_at_5(api_client_all: TestClient):
    """Bất biến Có ích (§7): đo precision@5 so với course_registrations.csv của kỳ 20261, trung bình >= 0.85."""
    import pandas as pd
    # dtype=str: mã sinh viên như 23000001 không được đọc thành số, nếu không so sánh với chuỗi luôn sai.
    regs_df = pd.read_csv(PROJECT_ROOT / "data" / "synthetic" / "course_registrations.csv", dtype=str)
    regs_20261 = regs_df[regs_df["term_code"].astype(str) == "20261"]

    synthetic_students = pd.read_csv(PROJECT_ROOT / "data" / "synthetic" / "students.csv", dtype=str)
    precisions = []

    for _, s in synthetic_students.iterrows():
        u = str(s["university_code"])
        sc = str(s["student_code"])
        actual_registered = set(
            regs_20261[(regs_20261["university_code"] == u) & (regs_20261["student_code"] == sc)]["course_code"]
        )
        if not actual_registered:
            continue

        r = api_client_all.get(f"/v1/universities/{u}/students/{sc}/recommendations?term=20261&limit=5")
        assert r.status_code == 200, f"{u}/{sc}: {r.status_code} {r.text}"
        rec_codes = [it["course_code"] for it in r.json()["items"][:5]]
        hits = sum(1 for c in rec_codes if c in actual_registered)
        # Không gợi ý gì thì precision = 0, không bỏ qua sinh viên đó.
        precisions.append(hits / len(rec_codes) if rec_codes else 0.0)

    assert len(precisions) > 0, "Không có dữ liệu sinh viên nào để tính precision@5"
    mean_p5 = sum(precisions) / len(precisions)
    print(f"precision@5 = {mean_p5:.4f} trên {len(precisions)} sinh viên")  # ghi số này vào mô tả PR
    assert mean_p5 >= 0.85, f"Precision@5 đo được {mean_p5:.4f} < ngưỡng hợp đồng 0.85"


# =====================================================================
# 14. Sơ đồ tiên quyết (prerequisite-graph, mục 6.9)
# =====================================================================

def test_prerequisite_graph_errors(api_client_all: TestClient):
    """Kiểm tra lỗi 404 cho prerequisite-graph."""
    # 404 university_not_found
    r1 = api_client_all.get("/v1/universities/UNKNOWN/curricula/HUS-7480113QTD-2022/prerequisite-graph")
    assert r1.status_code == 404
    assert r1.json()["error"]["code"] == "university_not_found"

    # 404 curriculum_not_found
    r2 = api_client_all.get("/v1/universities/HUS/curricula/UNKNOWN_CURRICULUM/prerequisite-graph")
    assert r2.status_code == 404
    assert r2.json()["error"]["code"] == "curriculum_not_found"


@pytest.mark.skipif(hasattr(Repository, "prerequisite_graph"), reason="DATA-2 đã merge")
def test_prerequisite_graph_waits_for_data2(api_client_all: TestClient):
    """Khi Repository.prerequisite_graph chưa có: 500 internal_error rõ ràng, không tự dựng đồ thị trong API."""
    r = api_client_all.get("/v1/universities/HUS/curricula/HUS-7480113QTD-2022/prerequisite-graph")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"


@pytest.mark.skipif(not hasattr(Repository, "prerequisite_graph"), reason="chờ DATA-2")
def test_prerequisite_graph_contract(api_client_all: TestClient):
    """Kiểm tra các bất biến của prerequisite-graph (§6.9) khi DATA-2 đã merge."""
    r = api_client_all.get("/v1/universities/HUS/curricula/HUS-7480113QTD-2022/prerequisite-graph")
    assert r.status_code == 200
    data = r.json()

    assert data["curriculum_code"] == "HUS-7480113QTD-2022"
    nodes = data["nodes"]
    edges = data["edges"]

    node_codes = {n["course_code"] for n in nodes}
    all_codes = {c["course_code"] for c in api_client_all.get(
        "/v1/universities/HUS/curricula/HUS-7480113QTD-2022/courses").json()["courses"]}
    assert node_codes == all_codes  # nodes gồm mọi học phần của khung
    keys = [(e["course_code"], e["group_no"], e["required_course_code"]) for e in edges]
    assert keys == sorted(keys)  # §3.3
    for e in edges:
        assert e["course_code"] in node_codes
        assert e["required_course_code"] in node_codes

    r_courses = api_client_all.get("/v1/universities/HUS/curricula/HUS-7480113QTD-2022/courses")
    assert r_courses.status_code == 200
    courses_data = r_courses.json()["courses"]
    courses_map = {c["course_code"]: c["prerequisite_groups"] for c in courses_data}

    edges_grouped: dict[str, dict[int, list[str]]] = {}
    for e in edges:
        c = e["course_code"]
        g = e["group_no"]
        req = e["required_course_code"]
        edges_grouped.setdefault(c, {}).setdefault(g, []).append(req)

    for c_code, groups_dict in edges_grouped.items():
        reconstructed_groups = [sorted(groups_dict[g]) for g in sorted(groups_dict.keys())]
        expected_groups = [sorted(grp) for grp in courses_map[c_code]]
        assert reconstructed_groups == expected_groups


# =====================================================================
# 15. Quét khóa cấm (Bảo mật & công bằng, mục 7)
# =====================================================================

@pytest.mark.parametrize(
    "method,endpoint,body,skip_reason",
    [
        ("GET", "/v1/universities/HUS/students/T03/profile", None, None),
        (
            "GET",
            "/v1/universities/HUS/students/T03/course-status",
            None,
            None,
        ),
        (
            "GET",
            "/v1/universities/HUS/students/T03/recommendations",
            None,
            None,
        ),
        (
            "POST",
            "/v1/universities/HUS/students/T03/recommendations",
            {"term": "20261", "limit": 5, "weights": {"outstanding_retake": 3.0}},
            None,
        ),
        (
            "POST",
            "/v1/universities/HUS/students/T03/plan-check",
            {"term": "20261", "course_codes": ["MAT2505", "MAT2323"]},
            None,
        ),
    ],
)
def test_no_sensitive_or_internal_keys(
    api_client_all: TestClient, method: str, endpoint: str, body: dict | None, skip_reason: str | None
):
    """Bất biến §7: Quét đệ quy GET profile, course-status, recommendations và POST recommendations, plan-check."""
    if skip_reason is not None:
        pytest.skip(skip_reason)

    forbidden_keys = {"fairness_group", "gender", "student_id", "curriculum_id", "course_id", "student_program_id"}

    def _check_forbidden(obj, path=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                cur = f"{path}.{k}" if path else k
                assert k not in forbidden_keys, f"Phát hiện khóa bị cấm '{k}' tại '{cur}'"
                _check_forbidden(v, cur)
        elif isinstance(obj, list):
            for i, it in enumerate(obj):
                _check_forbidden(it, f"{path}[{i}]")

    if method == "GET":
        r = api_client_all.get(endpoint)
    else:
        r = api_client_all.post(endpoint, json=body)

    assert r.status_code == 200, f"{method} {endpoint} trả {r.status_code}"
    _check_forbidden(r.json(), path=f"{method} {endpoint}")


# =====================================================================
# 16. Test Bổ Sung Khớp Hợp Đồng & Mock Wiring (P5)
# =====================================================================

# Đúng những khóa `recommend()` trả (src/recommender/__init__.py): API tự thêm university_code, student_code,
# curriculum_code, term, algorithm_version.
MOCK_RECOMMENDATION_DICT = {
    "what_if": False,
    "weights": {
        "outstanding_retake": 3.0,
        "overdue": 2.0,
        "on_time": 2.0,
        "unlocks": 1.5,
        "strong_topic": 1.0,
        "interest": 0.5,
    },
    "candidate_count": 16,
    "items": [
        {
            "rank": 1,
            "course_code": "MAT2505",
            "course_name": "Lập trình cơ bản",
            "credits": 3,
            "block_code": "III",
            "status": "retake",
            "score": 3.0,
            "reasons": [
                {
                    "code": "outstanding_retake",
                    "contribution": 3.0,
                    "text": "Môn nợ cần học lại",
                    "data": {"attempt_no": 1},
                }
            ],
        }
    ],
    "not_eligible": [
        {
            "course_code": "MAT3533",
            "course_name": "Học máy",
            "credits": 3,
            "block_code": "V.1",
            "status": "missing_prerequisite",
            "missing_prerequisites": [["MAT2323"]],
            "text": "Chưa hoàn thành môn tiên quyết MAT2323",
        }
    ],
}


def test_fairness_stub(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """Fairness §7: hai sinh viên chỉ khác fairness_group nhận cùng items;

    API không chuyển fairness_group vào recommend().
    """
    import src.recommender

    captured_calls = []

    def stub_recommend(repo, student, k=5, weights=None, assumptions=None, term_code=None, skip=None, swap=None):
        captured_calls.append({"student": student, "k": k, "weights": weights, "assumptions": assumptions})
        return copy.deepcopy(MOCK_RECOMMENDATION_DICT)

    monkeypatch.setattr(src.recommender, "recommend", stub_recommend)

    r1 = api_client_all.get("/v1/universities/HUS/students/T03/recommendations")
    assert r1.status_code == 200
    d1 = r1.json()

    # Kiểm tra API không đưa fairness_group vào bất kỳ tham số nào của recommend()
    assert len(captured_calls) >= 1
    call = captured_calls[-1]
    assert "fairness_group" not in call
    assert "fairness_group" not in (call.get("weights") or {})
    # Kiểm tra response không chứa fairness_group
    assert "fairness_group" not in d1
    for it in d1.get("items", []):
        assert "fairness_group" not in it


def test_assumptions_body_shape_validation_422(api_client_all: TestClient):
    """Kiểm tra hình dạng body của assumptions (schema, không cần tầng recommender) trả 422:

    - status lạ (ngoài passed, failed)
    - body có khóa lạ (extra='forbid')
    - assumption item có khóa lạ

    Nội dung assumptions (mã môn không thuộc khung, điểm ngoài thang) do apply_assumptions() của
    RANK-2 kiểm; API chỉ đổi ValueError thành 422 (xem test_recommend_value_error_becomes_422).
    """
    # 1. status lạ
    r4 = api_client_all.post(
        "/v1/universities/HUS/students/T03/recommendations",
        json={"assumptions": [{"course_code": "MAT2505", "status": "invalid_status", "score": 8.0}]},
    )
    assert r4.status_code == 422
    assert r4.json()["error"]["code"] == "validation_error"

    # 2. body có khóa lạ (extra='forbid')
    r5 = api_client_all.post(
        "/v1/universities/HUS/students/T03/recommendations",
        json={"extra_key_forbidden": "hello"},
    )
    assert r5.status_code == 422
    assert r5.json()["error"]["code"] == "validation_error"

    # 3. assumption item có khóa lạ
    r6 = api_client_all.post(
        "/v1/universities/HUS/students/T03/recommendations",
        json={"assumptions": [{"course_code": "MAT2505", "status": "passed", "unknown_field": 123}]},
    )
    assert r6.status_code == 422
    assert r6.json()["error"]["code"] == "validation_error"


def test_weights_partial_merge(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """weights: gửi một phần thì merged_weights truyền xuống recommend() đã ghép đủ 6 khóa mặc định."""
    import src.recommender

    captured_weights = {}

    def stub_recommend(repo, student, k=5, weights=None, assumptions=None, term_code=None, skip=None, swap=None):
        nonlocal captured_weights
        captured_weights = weights
        resp = copy.deepcopy(MOCK_RECOMMENDATION_DICT)
        if weights:
            resp["weights"] = weights
        return resp

    monkeypatch.setattr(src.recommender, "recommend", stub_recommend)

    body = {"weights": {"outstanding_retake": 4.5}}
    r = api_client_all.post("/v1/universities/HUS/students/T03/recommendations", json=body)
    assert r.status_code == 200
    assert captured_weights is not None
    expected_keys = {"outstanding_retake", "overdue", "on_time", "unlocks", "strong_topic", "interest"}
    assert set(captured_weights.keys()) == expected_keys
    assert captured_weights["outstanding_retake"] == 4.5
    assert captured_weights["overdue"] == 2.0


def test_get_post_recommendations_parity(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """GET và POST /recommendations cùng cấu trúc, what_if = true đúng khi assumptions khác rỗng."""
    import src.recommender

    def stub_recommend(repo, student, k=5, weights=None, assumptions=None, term_code=None, skip=None, swap=None):
        resp = copy.deepcopy(MOCK_RECOMMENDATION_DICT)
        resp["what_if"] = bool(assumptions or skip or swap)
        return resp

    monkeypatch.setattr(src.recommender, "recommend", stub_recommend)

    # 1. GET
    r_get = api_client_all.get("/v1/universities/HUS/students/T03/recommendations")
    assert r_get.status_code == 200
    d_get = r_get.json()
    assert d_get["what_if"] is False

    # 2. POST không có assumptions -> what_if false
    r_post_empty = api_client_all.post("/v1/universities/HUS/students/T03/recommendations", json={})
    assert r_post_empty.status_code == 200
    d_post_empty = r_post_empty.json()
    assert d_post_empty["what_if"] is False

    # Cùng các khóa cấu trúc
    assert set(d_get.keys()) == set(d_post_empty.keys())

    # 3. POST có assumptions hợp lệ -> what_if true
    r_post_whatif = api_client_all.post(
        "/v1/universities/HUS/students/T03/recommendations",
        json={"assumptions": [{"course_code": "MAT2505", "status": "passed", "score": 7.0}]},
    )
    assert r_post_whatif.status_code == 200
    assert r_post_whatif.json()["what_if"] is True


def test_plan_check_multi_violations_and_duplicates(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """plan-check: một học phần sinh nhiều vi phạm (stub check_plan trả 2 vi phạm cùng course_code),

    valid=false, và kiểm tra mã trùng trong course_codes vẫn được gửi đủ cho check_plan.
    """
    import src.explain
    import src.rules.plan

    received_course_codes = []

    def stub_check_plan(repo, student, course_codes):
        nonlocal received_course_codes
        received_course_codes = list(course_codes)
        return [
            {"code": "missing_prerequisite", "course_code": "MAT3533", "data": {"missing": ["MAT2323"]}},
            {"code": "duplicate_course", "course_code": "MAT3533", "data": {"count": 2}},
        ]

    monkeypatch.setattr(src.rules.plan, "check_plan", stub_check_plan)
    monkeypatch.setattr(src.explain, "violation_text", lambda v, c, names: f"Lỗi {v['code']}")

    body = {
        "term": "20261",
        "course_codes": ["MAT3533", "MAT3533"],
    }
    r = api_client_all.post("/v1/universities/HUS/students/T03/plan-check", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["valid"] is False
    assert len(data["violations"]) == 2
    assert all(v["course_code"] == "MAT3533" for v in data["violations"])
    assert data["violations"][0]["code"] == "missing_prerequisite"
    assert data["violations"][1]["code"] == "duplicate_course"
    # Kiểm tra check_plan nhận đúng course_codes gốc (không bị dedupe)
    assert received_course_codes == ["MAT3533", "MAT3533"]
    # Nhưng total_credits chỉ tính một lần cho MAT3533 (3 tín chỉ)
    assert data["total_credits"] == 3


def test_recommendations_wiring_stub(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """P5.6: Recommendations wiring bằng stub: monkeypatch recommend, kiểm 200 và schema,

    kiểm limit, weights, assumptions truyền đúng xuống recommend().
    """
    import src.recommender

    captured_args = {}

    def stub_recommend(repo, student, k=5, weights=None, assumptions=None, term_code=None, skip=None, swap=None):
        nonlocal captured_args
        captured_args = {
            "student_code": str(student["student_code"]),
            "k": k,
            "weights": weights,
            "assumptions": assumptions,
            "term_code": term_code,
            "year_of_study": int(student["year_of_study"]),
            "skip": skip,
            "swap": swap,
        }
        resp = copy.deepcopy(MOCK_RECOMMENDATION_DICT)
        resp["what_if"] = bool(assumptions or skip or swap)
        return resp

    monkeypatch.setattr(src.recommender, "recommend", stub_recommend)

    body = {
        "term": "20261",
        "limit": 7,
        "weights": {"unlocks": 2.5},
        "assumptions": [{"course_code": "MAT2505", "status": "passed", "score": 8.0}],
        "skip": ["MAT2503"],
        "swap": [{"course_code": "HIS1056", "replacement": "HUS1024"}],
    }
    r = api_client_all.post("/v1/universities/HUS/students/T03/recommendations", json=body)
    assert r.status_code == 200
    data = r.json()
    # Kiểm schema
    assert data["university_code"] == "HUS"
    assert data["student_code"] == "T03"
    assert data["curriculum_code"] == "HUS-7480113QTD-2022"
    assert data["term"] == "20261"
    assert data["algorithm_version"] == ALGORITHM_VERSION
    assert data["what_if"] is True  # do recommend() quyết định, kể cả khi chỉ có skip/swap
    assert isinstance(data["items"], list)
    assert isinstance(data["not_eligible"], list)
    assert isinstance(data["weights"], dict)

    # Kiểm tra các tham số truyền đúng xuống recommend()
    assert captured_args["student_code"] == "T03"
    assert captured_args["k"] == 7
    assert captured_args["weights"]["unlocks"] == 2.5
    assert len(captured_args["assumptions"]) == 1
    assert captured_args["assumptions"][0]["course_code"] == "MAT2505"
    assert captured_args["assumptions"][0]["status"] == "passed"
    assert captured_args["assumptions"][0]["score"] == 8.0
    # term đi xuống cả hai đường: sinh viên đọc theo kỳ đó và recommend() nhận term_code
    assert captured_args["term_code"] == "20261"
    assert captured_args["year_of_study"] == 2
    assert captured_args["skip"] == ["MAT2503"]
    assert captured_args["swap"] == [{"course_code": "HIS1056", "replacement": "HUS1024"}]


# =====================================================================
# 17. Bổ sung: limit trong OpenAPI, term, ValueError → 422, DB không đổi
# =====================================================================

def test_limit_bounds_documented_and_enforced(api_client_all: TestClient):
    """limit có ge=1, le=20 trong OpenAPI (GET và POST), không chỉ kiểm bằng tay."""
    spec = api_client_all.get("/openapi.json").json()
    path = "/v1/universities/{uni}/students/{student_code}/recommendations"
    get_limit = next(p for p in spec["paths"][path]["get"]["parameters"] if p["name"] == "limit")
    assert get_limit["schema"]["minimum"] == 1 and get_limit["schema"]["maximum"] == 20
    body_ref = spec["paths"][path]["post"]["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    body_schema = spec["components"]["schemas"][body_ref.rsplit("/", 1)[1]]
    assert body_schema["properties"]["limit"]["minimum"] == 1
    assert body_schema["properties"]["limit"]["maximum"] == 20

    r = api_client_all.post(path.format(uni="HUS", student_code="T03"), json={"limit": 21})
    assert r.status_code == 422
    assert "limit" in r.json()["error"]["details"]["fields"]


def test_recommendations_term_reaches_student_and_recommend(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """`term` làm đổi cả sinh viên được đọc (year_of_study theo kỳ) lẫn `term_code` truyền cho recommend()."""
    import src.recommender

    seen = []

    def stub_recommend(repo, student, k=5, weights=None, assumptions=None, term_code=None, skip=None, swap=None):
        seen.append((term_code, int(student["year_of_study"])))
        return copy.deepcopy(MOCK_RECOMMENDATION_DICT)

    monkeypatch.setattr(src.recommender, "recommend", stub_recommend)
    r = api_client_all.get("/v1/universities/HUS/students/T03/recommendations?term=20252")
    assert r.status_code == 200
    assert r.json()["term"] == "20252"
    assert seen == [("20252", 1)]  # T03 khóa 2025: kỳ 20252 vẫn là năm 1

    r404 = api_client_all.get("/v1/universities/HUS/students/T03/recommendations?term=99999")
    assert r404.status_code == 404 and r404.json()["error"]["code"] == "term_not_found"


def test_recommend_value_error_becomes_422(api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch):
    """ValueError từ recommend()/apply_assumptions() → 422 validation_error kèm details.fields."""
    import src.recommender

    def stub_recommend(repo, student, k=5, weights=None, assumptions=None, term_code=None, skip=None, swap=None):
        raise ValueError("assumptions[0].score: phải là số trong [0, 10], nhận được 99")

    monkeypatch.setattr(src.recommender, "recommend", stub_recommend)
    r = api_client_all.post(
        "/v1/universities/HUS/students/T03/recommendations",
        json={"assumptions": [{"course_code": "MAT2505", "status": "passed", "score": 6.0}]},
    )
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert list(err["details"]["fields"]) == ["assumptions[0].score"]


@pytest.mark.parametrize(
    "body,message,field",
    [
        ({"skip": ["MAT2503"]}, "skip[0]: MAT2503 không gợi ý được ở học kỳ này", "skip[0]"),
        (
            {"swap": [{"course_code": "HIS1056", "replacement": "HUS1024"}]},
            "swap[0].replacement: HUS1024 làm khối tự chọn II không còn hoàn thành đúng số tín chỉ được",
            "swap[0].replacement",
        ),
        ({"skip": ["MAT2503"]}, "lỗi không có đường dẫn", "skip"),
    ],
)
def test_recommend_value_error_of_skip_and_swap_becomes_422(
    api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch, body: dict, message: str, field: str
):
    """ValueError do `skip` / `swap` sai → 422 validation_error, `details.fields` mang đúng đường dẫn trường."""
    import src.recommender

    def stub_recommend(repo, student, k=5, weights=None, assumptions=None, term_code=None, skip=None, swap=None):
        raise ValueError(message)

    monkeypatch.setattr(src.recommender, "recommend", stub_recommend)
    r = api_client_all.post("/v1/universities/HUS/students/T03/recommendations", json=body)
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert list(err["details"]["fields"]) == [field]


def test_recommend_value_error_without_assumptions_is_not_422(
    api_client_all: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """ValueError từ recommend() khi KHÔNG có assumptions, skip hay swap là lỗi nội bộ (500), không giả làm 422.

    weights đã được kiểm bằng merge_weights() ở API, nên ValueError còn lại không phải lỗi đầu vào.
    """
    import src.recommender

    def stub_recommend(repo, student, k=5, weights=None, assumptions=None, term_code=None, skip=None, swap=None):
        raise ValueError("lỗi bên trong tầng xếp hạng")

    monkeypatch.setattr(src.recommender, "recommend", stub_recommend)
    r = api_client_all.get("/v1/universities/HUS/students/T03/recommendations")
    assert r.status_code == 500
    err = r.json()["error"]
    assert err["code"] == "internal_error"
    assert "lỗi bên trong tầng xếp hạng" not in r.text


def test_assumptions_do_not_change_database(api_client_all: TestClient, repo_all):
    """§6 điểm 6, §7: what-if chỉ tính trong bộ nhớ, kết quả học tập trong DB không đổi."""
    before = repo_all.course_results().reset_index(drop=True)
    r = api_client_all.post(
        "/v1/universities/HUS/students/T03/recommendations",
        json={"assumptions": [{"course_code": "MAT2505", "status": "passed", "score": 6.0}]},
    )
    assert r.status_code == 200 and r.json()["what_if"] is True
    after = repo_all.course_results().reset_index(drop=True)
    assert before.equals(after)

# =====================================================================
# 18. Ghép nối với các tầng thật (không stub): bắt lỗi chữ ký và lỗi dựng phản hồi
# =====================================================================

STUDENT_URL = "/v1/universities/HUS/students/{code}"


def test_student_endpoints_work_with_real_layers(api_client_all: TestClient):
    """5 endpoint sinh viên gọi tầng luật, xếp hạng, giải thích THẬT và trả 200 cho mọi sinh viên kiểm thử.

    Các test stub ở trên không bắt được lệch chữ ký giữa API và tầng dưới; test này bắt.
    """
    import pandas as pd

    expected = pd.read_csv(PROJECT_ROOT / "test" / "fixtures" / "students" / "expected_course_status.csv")
    for code in sorted(expected.loc[expected["university_code"] == "HUS", "student_code"].unique()):
        base = STUDENT_URL.format(code=code)
        for response in (
            api_client_all.get(f"{base}/profile"),
            api_client_all.get(f"{base}/course-status"),
            api_client_all.get(f"{base}/recommendations"),
            api_client_all.post(f"{base}/recommendations", json={}),
            api_client_all.post(f"{base}/plan-check", json={"course_codes": ["MAT2505", "MAT2505", "NOPE999"]}),
        ):
            assert response.status_code == 200, f"{code} {response.request.method} {response.request.url}: {response.text}"


def test_recommendations_carry_identity_and_algorithm_version(api_client_all: TestClient):
    """API chỉ thêm trường nhận dạng; `what_if`, `weights`, `candidate_count`, `items`, `not_eligible` do recommend()."""
    data = api_client_all.get(STUDENT_URL.format(code="T03") + "/recommendations?term=20261").json()
    assert data["university_code"] == "HUS"
    assert data["student_code"] == "T03"
    assert data["curriculum_code"] == "HUS-7480113QTD-2022"
    assert data["term"] == "20261"
    assert data["algorithm_version"] == ALGORITHM_VERSION
    assert data["what_if"] is False
    assert data["candidate_count"] >= len(data["items"])


def test_term_changes_recommendations_course_status_and_profile(api_client_all: TestClient):
    """`?term=` đổi kết quả thật: sinh viên khóa 2023 ở kỳ 20251 khác hẳn ở kỳ mặc định 20261."""
    base = STUDENT_URL.format(code="23000001")

    def codes(url: str) -> list[str]:
        return [item["course_code"] for item in api_client_all.get(url).json()["items"]]

    assert codes(f"{base}/recommendations?term=20251") != codes(f"{base}/recommendations")

    p_old = api_client_all.get(f"{base}/profile?term=20251").json()
    p_new = api_client_all.get(f"{base}/profile").json()
    assert (p_old["year_of_study"], p_new["year_of_study"]) == (3, 4)
    assert p_old["target_semester"] < p_new["target_semester"]
    assert p_old["credits_earned"] <= p_new["credits_earned"]

    s_old = api_client_all.get(f"{base}/course-status?term=20251").json()["summary"]
    s_new = api_client_all.get(f"{base}/course-status").json()["summary"]
    assert s_old != s_new


def test_skip_and_swap_change_items_and_set_what_if(api_client_all: TestClient):
    """`skip` và `swap` đi tới recommend(): môn bị bỏ vắng mặt, `what_if` do recommend() trả là true."""
    url = STUDENT_URL.format(code="23000001") + "/recommendations"
    base = api_client_all.post(url, json={}).json()
    assert base["what_if"] is False
    first, second = base["items"][0]["course_code"], base["items"][1]["course_code"]

    skipped = api_client_all.post(url, json={"skip": [first]})
    assert skipped.status_code == 200
    assert skipped.json()["what_if"] is True
    assert first not in [i["course_code"] for i in skipped.json()["items"]]
    assert skipped.json()["candidate_count"] == base["candidate_count"]

    swapped = api_client_all.post(url, json={"swap": [{"course_code": second, "replacement": base["items"][-1]["course_code"]}]})
    assert swapped.status_code == 200
    assert swapped.json()["what_if"] is True


@pytest.mark.parametrize(
    "body,field",
    [
        ({"skip": ["MAT9999"]}, "skip[0]"),
        ({"swap": [{"course_code": "MAT9999", "replacement": "MAT9998"}]}, "swap[0].course_code"),
        ({"assumptions": [{"course_code": "MAT9999", "status": "passed"}]}, "assumptions[0].course_code"),
        ({"assumptions": [{"course_code": "MAT2505", "status": "passed", "score": 99}]}, "assumptions[0].score"),
    ],
)
def test_invalid_choices_are_422_with_field_path(api_client_all: TestClient, body: dict, field: str):
    """Nội dung `assumptions` / `skip` / `swap` sai do tầng xếp hạng phát hiện → 422, khóa là đường dẫn trường."""
    r = api_client_all.post(STUDENT_URL.format(code="T03") + "/recommendations", json=body)
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == "validation_error"
    assert list(r.json()["error"]["details"]["fields"]) == [field]


def test_plan_check_texts_come_from_explain_layer(api_client_all: TestClient):
    """plan-check dùng check_plan() và violation_text() thật: mỗi vi phạm có câu tiếng Việt nêu tên môn."""
    r = api_client_all.post(
        STUDENT_URL.format(code="T03") + "/plan-check",
        json={"term": "20261", "course_codes": ["MAT3533", "MAT3533"]},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["valid"] is False
    assert {v["code"] for v in data["violations"]} >= {"missing_prerequisite", "duplicate_course"}
    for violation in data["violations"]:
        assert violation["text"] and "Học máy" in violation["text"]


# =====================================================================
# 19. API-4: POST /v1/universities/{uni}/curricula/{curriculum_code}/transcript (§6.10)
# =====================================================================

TRANSCRIPT_CURRICULUM_URL = "/v1/universities/HUS/curricula/HUS-7480113QTD-2022"

TRANSCRIPT_FIXTURE_NAMES = [
    "nam-nhat.json",
    "khoi-tu-chon-gan-day.json",
    "no-nhieu-mon.json",
    "sap-tot-nghiep.json",
]

T03_TRANSCRIPT_BODY = {
    "semesters_completed": 2,
    "results": [
        {"course_code": "HUS1011", "semester": 1, "score": 7.5},
        {"course_code": "MAT2400", "semester": 1, "score": 7.5},
        {"course_code": "MAT2501", "semester": 1, "score": 7.5},
        {"course_code": "MAT3500", "semester": 1, "score": 7.5},
        {"course_code": "PHI1006", "semester": 1, "score": 7.5},
        {"course_code": "FLF1107", "semester": 2, "score": 7.5},
        {"course_code": "HUS1022", "semester": 2, "score": 7.5},
        {"course_code": "MAT2502", "semester": 2, "score": 7.5},
        {"course_code": "MAT3557", "semester": 2, "score": 7.5},
        {"course_code": "PEC1008", "semester": 2, "score": 7.5},
        {"course_code": "MAT2505", "semester": 2, "score": 3.0},
    ],
}


def _has_transcript_fixtures() -> bool:
    fixtures_dir = PROJECT_ROOT / "test" / "fixtures" / "transcripts"
    return all((fixtures_dir / name).exists() for name in TRANSCRIPT_FIXTURE_NAMES)


def _table_row_counts(repo_inst: Repository) -> dict[str, int]:
    from sqlalchemy import text

    counts: dict[str, int] = {}
    with repo_inst.engine.connect() as conn:
        for table in ("course_results", "course_registrations", "recommendation_runs"):
            counts[table] = int(conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())
    return counts


def test_transcript_404_errors(api_client_all: TestClient):
    """API-4: 404 university_not_found và curriculum_not_found (kể cả khung thuộc trường khác)."""
    r_uni = api_client_all.post(
        "/v1/universities/UNKNOWN_UNI/curricula/HUS-7480113QTD-2022/transcript",
        json={"semesters_completed": 0, "results": []},
    )
    assert r_uni.status_code == 404
    assert r_uni.json()["error"]["code"] == "university_not_found"

    r_cur = api_client_all.post(
        "/v1/universities/HUS/curricula/NO-SUCH-CURRICULUM/transcript",
        json={"semesters_completed": 0, "results": []},
    )
    assert r_cur.status_code == 404
    assert r_cur.json()["error"]["code"] == "curriculum_not_found"

    r_wrong_uni = api_client_all.post(
        "/v1/universities/DEMO/curricula/HUS-7480113QTD-2022/transcript",
        json={"semesters_completed": 0, "results": []},
    )
    assert r_wrong_uni.status_code == 404
    assert r_wrong_uni.json()["error"]["code"] == "curriculum_not_found"


@pytest.mark.parametrize(
    "body,expected_field",
    [
        ({"semesters_completed": -1, "results": []}, "semesters_completed"),
        ({"semesters_completed": 13, "results": []}, "semesters_completed"),
        ({"semesters_completed": True, "results": []}, "semesters_completed"),
        (
            {
                "semesters_completed": 2,
                "results": [{"course_code": f"M{i}", "semester": 1, "score": 7.0} for i in range(201)],
            },
            "results",
        ),
        (
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 0, "score": 7.0}]},
            "results[0].semester",
        ),
        (
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 3, "score": 7.0}]},
            "results[0].semester",
        ),
        (
            {
                "semesters_completed": 2,
                "results": [
                    {"course_code": "HUS1011", "semester": 1, "score": 7.0},
                    {"course_code": "MAT2505", "semester": 2, "score": -0.5},
                ],
            },
            "results[1].score",
        ),
        (
            {
                "semesters_completed": 2,
                "results": [
                    {"course_code": "HUS1011", "semester": 1, "score": 7.0},
                    {"course_code": "MAT2505", "semester": 2, "score": 10.5},
                ],
            },
            "results[1].score",
        ),
        (
            {
                "semesters_completed": 2,
                "results": [{"course_code": "MAT2505", "semester": 1, "score": 7.0, "exempted": True}],
            },
            "results[0].score",
        ),
        (
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1}]},
            "results[0].score",
        ),
        (
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1, "exempted": False}]},
            "results[0].score",
        ),
        (
            {"semesters_completed": 2, "results": [{"course_code": "NOT_IN_CURR", "semester": 1, "score": 7.0}]},
            "results[0].course_code",
        ),
        (
            {
                "semesters_completed": 2,
                "results": [
                    {"course_code": "MAT2505", "semester": 1, "score": 3.0},
                    {"course_code": "MAT2505", "semester": 2, "score": 7.0},
                ],
            },
            "results[1].course_code",
        ),
        ({"semesters_completed": 2, "results": [], "extra_key": 1}, "extra_key"),
        (
            {
                "semesters_completed": 2,
                "results": [{"course_code": "MAT2505", "semester": 1, "score": 7.0, "extra": 1}],
            },
            "results[0].extra",
        ),
    ],
)
def test_transcript_validation_422_fields(api_client_all: TestClient, body: dict, expected_field: str):
    """API-4: Kiểm tra mọi lỗi 422 validation_error và đường dẫn kiểu JS trong details.fields (§5, §6.10)."""
    r = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/transcript", json=body)
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert isinstance(err["details"], dict)
    actual_fields = set(err["details"]["fields"])
    assert actual_fields == {expected_field}, f"Kỳ vọng {{{expected_field}}} nhưng có {actual_fields}"
    assert "request_id" not in err


def test_transcript_endpoint_contract_determinism_stateless_and_privacy(api_client_all: TestClient, repo_all):
    """API-4: Khớp cấu trúc §6.10, tất định byte-for-byte, không ghi DB, không rò rỉ trường nhạy cảm."""
    before = _table_row_counts(repo_all)

    r1 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/transcript", json=T03_TRANSCRIPT_BODY)
    r2 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/transcript", json=T03_TRANSCRIPT_BODY)

    after = _table_row_counts(repo_all)
    assert before == after, f"Bảng DB thay đổi sau request stateless: {before} -> {after}"
    assert r1.status_code == 200, r1.text
    assert r1.content == r2.content
    assert "fairness_group" not in r1.text
    assert "gender" not in r1.text

    data = r1.json()
    assert data["university_code"] == "HUS"
    assert data["curriculum_code"] == "HUS-7480113QTD-2022"
    assert data["semesters_completed"] == 2
    assert data["target_semester"] == 3
    assert data["total_credits"] == 129
    assert data["max_credits_per_term"] == 40
    assert isinstance(data["summary"], dict)
    assert isinstance(data["courses"], list) and len(data["courses"]) > 0
    assert isinstance(data["warnings"], list)

    # Kiểm tra môn được miễn (exempted: true) được chấp nhận hợp lệ
    exempted_body = {
        "semesters_completed": 1,
        "results": [{"course_code": "FLF1107", "semester": 1, "exempted": True}],
    }
    r_ex = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/transcript", json=exempted_body)
    assert r_ex.status_code == 200, r_ex.text


def test_transcript_live_pipeline_wiring(
    api_client_all: TestClient, repo_all, monkeypatch: pytest.MonkeyPatch
):
    """API-4: Kiểm tra nối tầng thật (DATA-4 + RULES-4 + RULES-5 + EXPLAIN-2) qua monkeypatch."""
    import pandas as pd

    import src.explain
    import src.rules.status

    captured: dict = {}

    def fake_grade_conversions(curriculum_code: str):
        captured["grade_conversions_code"] = curriculum_code
        return pd.DataFrame([{"letter": "A", "min_score": 8.5, "max_score": 10.0, "grade_point": 4.0, "is_pass": 1}])

    def fake_build_student(curriculum, courses, conversions, semesters_completed, results):
        captured["build_student_args"] = {
            "curriculum_code": str(curriculum.name),
            "courses_count": len(courses),
            "conversions_count": len(conversions),
            "semesters_completed": semesters_completed,
            "results": results,
        }
        return {
            "student_id": None,
            "university_code": "HUS",
            "curriculum_code": "HUS-7480113QTD-2022",
            "semesters_completed": semesters_completed,
            "target_semester": semesters_completed + 1,
            "credits_earned": 5,
            "credits_outstanding": 0,
            "gpa": None,
            "passed_courses": ["FLF1107"],
            "outstanding_courses": [],
            "blocks": [{"block_code": "I.2", "required_credits": 5, "earned_credits": 5, "counts_toward_total": True}],
            "latest_attempts": {"FLF1107": {"semester": 1, "score": None, "letter_grade": None, "status": "exempted"}},
            "latest_scores": {},
            "fairness_group": "secret_group",
            "gender": "secret_gender",
            "warnings": [
                {
                    "code": "studied_before_prerequisite",
                    "course_code": "MAT2323",
                    "data": {"semester": 1, "prerequisite_code": "MAT2502", "prerequisite_semester": 1},
                }
            ],
        }

    def fake_course_status_details(repo, student):
        captured["student_id_in_details"] = student.get("student_id")
        courses_df = repo.curriculum_courses(student["curriculum_code"])
        out = {}
        for c_code in courses_df["course_code"].astype(str):
            if c_code == "FLF1107":
                out[c_code] = {
                    "status": "passed",
                    "last_attempt": {"semester": 1, "score": None, "letter_grade": None},
                }
            else:
                out[c_code] = {"status": "eligible"}
        return out

    monkeypatch.setattr(transcript_router, "build_student", fake_build_student)
    monkeypatch.setattr(repo_all, "grade_conversions", fake_grade_conversions, raising=False)
    monkeypatch.setattr(src.rules.status, "course_status_details", fake_course_status_details)
    monkeypatch.setattr(src.explain, "warning_text", lambda w, names: f"Cảnh báo {w['code']}", raising=False)

    body = {
        "semesters_completed": 1,
        "results": [
            {"course_code": "FLF1107", "semester": 1, "exempted": True},
            {"course_code": "PHI1006", "semester": 1, "score": 8.0, "exempted": False},
        ],
    }
    r = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/transcript", json=body)
    assert r.status_code == 200, r.text

    # Đảm bảo exempted=False được chuẩn hóa bỏ đi trước khi truyền xuống build_student()
    assert captured["grade_conversions_code"] == "HUS-7480113QTD-2022"
    assert captured["student_id_in_details"] is None
    assert captured["build_student_args"]["results"] == [
        {"course_code": "FLF1107", "semester": 1, "exempted": True},
        {"course_code": "PHI1006", "semester": 1, "score": 8.0},
    ]

    data = r.json()
    assert data["gpa"] is None
    assert "fairness_group" not in r.text
    assert "gender" not in r.text
    assert "latest_attempts" not in data
    assert "latest_scores" not in data
    assert sum(data["summary"].values()) == len(data["courses"])

    # Môn được miễn giữ score=null và letter_grade=null trong last_attempt (§3.2, §6.10)
    flf = next(c for c in data["courses"] if c["course_code"] == "FLF1107")
    assert flf["last_attempt"] == {"semester": 1, "score": None, "letter_grade": None}
    assert data["warnings"] == [
        {
            "code": "studied_before_prerequisite",
            "course_code": "MAT2323",
            "text": "Cảnh báo studied_before_prerequisite",
            "data": {"semester": 1, "prerequisite_code": "MAT2502", "prerequisite_semester": 1},
        }
    ]

    # ValueError có đường dẫn trường -> 422; ValueError nội bộ -> 500 không lộ thông tin
    def failing_field_build(*args):
        raise ValueError("results[0].score: điểm vượt thang điểm của khung")

    monkeypatch.setattr(transcript_router, "build_student", failing_field_build)
    r_422 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/transcript", json=body)
    assert r_422.status_code == 422
    assert r_422.json()["error"]["details"]["fields"] == {"results[0].score": "điểm vượt thang điểm của khung"}

    def failing_internal_build(*args):
        raise ValueError("lỗi lập trình bí mật bên trong build_student")

    monkeypatch.setattr(transcript_router, "build_student", failing_internal_build)
    r_500 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/transcript", json=body)
    assert r_500.status_code == 500
    assert r_500.json()["error"]["code"] == "internal_error"
    assert "bí mật" not in r_500.text


@pytest.mark.skipif(not _has_transcript_fixtures(), reason="Thiếu fixtures trong test/fixtures/transcripts/")
@pytest.mark.parametrize("fixture_name", TRANSCRIPT_FIXTURE_NAMES)
def test_transcript_matches_contract_fixtures(api_client_all: TestClient, fixture_name: str):
    """API-4: Khớp toàn bộ 4 bảng điểm mẫu trong test/fixtures/transcripts/ với tầng thật (§6.10, §7)."""
    fixture = json.loads((PROJECT_ROOT / "test" / "fixtures" / "transcripts" / fixture_name).read_text(encoding="utf-8"))
    uni = fixture["university_code"]
    cur = fixture["curriculum_code"]
    req = fixture["request"]
    body = {"semesters_completed": req["semesters_completed"], "results": req["results"]}

    r = api_client_all.post(f"/v1/universities/{uni}/curricula/{cur}/transcript", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    expected = fixture["expected"]["transcript"]
    for field in ("target_semester", "credits_earned", "credits_outstanding", "gpa", "outstanding_courses"):
        assert data[field] == expected[field], f"{fixture_name}.{field}"
    assert sum(data["summary"].values()) == len(data["courses"])
    if "summary" in expected:
        assert data["summary"] == expected["summary"]
    if "blocks" in expected:
        assert data["blocks"] == expected["blocks"]
    if "courses" in expected:
        actual_courses = {c["course_code"]: c["status"] for c in data["courses"]}
        for exp_c in expected["courses"]:
            assert actual_courses.get(exp_c["course_code"]) == exp_c["status"]

    if "plan_check" in fixture.get("expected", {}):
        plan_exp = fixture["expected"]["plan_check"]
        body_plan = {
            "semesters_completed": req["semesters_completed"],
            "results": req["results"],
            "course_codes": plan_exp.get("course_codes", []),
            "min_credits": req.get("min_credits", 10),
            "max_credits": req.get("max_credits", 20),
        }
        r_pc = api_client_all.post(f"/v1/universities/{uni}/curricula/{cur}/plan-check", json=body_plan)
        assert r_pc.status_code == 200, r_pc.text
        data_pc = r_pc.json()
        if "valid" in plan_exp:
            assert data_pc["valid"] == plan_exp["valid"]
        if "total_credits" in plan_exp:
            assert data_pc["total_credits"] == plan_exp["total_credits"]


# =====================================================================
# 20. API-5: POST /v1/universities/{uni}/curricula/{curriculum_code}/recommendations (§6.11)
# =====================================================================

DEMO_CURRICULUM_URL = "/v1/universities/DEMO/curricula/DEMO-7480201-2024"


def test_transcript_recommendations_404_errors(api_client_all: TestClient):
    """API-5: 404 university_not_found và curriculum_not_found (kể cả khung thuộc trường khác)."""
    body = {"semesters_completed": 0, "results": []}

    r_uni = api_client_all.post(
        "/v1/universities/UNKNOWN_UNI/curricula/HUS-7480113QTD-2022/recommendations",
        json=body,
    )
    assert r_uni.status_code == 404
    assert r_uni.json()["error"]["code"] == "university_not_found"

    r_cur = api_client_all.post(
        "/v1/universities/HUS/curricula/NO-SUCH-CURRICULUM/recommendations",
        json=body,
    )
    assert r_cur.status_code == 404
    assert r_cur.json()["error"]["code"] == "curriculum_not_found"

    r_wrong_uni = api_client_all.post(
        "/v1/universities/DEMO/curricula/HUS-7480113QTD-2022/recommendations",
        json=body,
    )
    assert r_wrong_uni.status_code == 404
    assert r_wrong_uni.json()["error"]["code"] == "curriculum_not_found"


@pytest.mark.parametrize(
    "url,body,expected_field",
    [
        (f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", {"semesters_completed": -1, "results": []}, "semesters_completed"),
        (f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", {"semesters_completed": 13, "results": []}, "semesters_completed"),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {
                "semesters_completed": 2,
                "results": [{"course_code": f"M{i}", "semester": 1, "score": 7.0} for i in range(201)],
            },
            "results",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 3, "score": 7.0}]},
            "results[0].semester",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1, "score": 11.0}]},
            "results[0].score",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1, "score": 7.0, "exempted": True}]},
            "results[0].score",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 2, "results": [{"course_code": "NOPE999", "semester": 1, "score": 7.0}]},
            "results[0].course_code",
        ),
        (f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", {"semesters_completed": 0, "min_credits": 9}, "min_credits"),
        (f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", {"semesters_completed": 0, "min_credits": 41}, "min_credits"),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "min_credits": 25, "max_credits": 20},
            "min_credits",
        ),
        (f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", {"semesters_completed": 0, "max_credits": 41}, "max_credits"),
        # DEMO-7480201-2024 có max_credits_per_term = 12 -> max_credits = 15 phải ra 422 tại "max_credits"
        (
            f"{DEMO_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "min_credits": 10, "max_credits": 15},
            "max_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "skip": ["NOPE999"]},
            "skip[0]",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "include": ["NOPE999"]},
            "include[0]",
        ),
        # PHI1006 không có tiên quyết nên sinh viên 0 kỳ vẫn học được: `skip[0]` hợp lệ, lỗi nằm ở `include[0]`
        # (môn vừa skip vừa include). Không dùng MAT2503: chưa đủ tiên quyết nên `skip[0]` sai trước ở tầng thật.
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "skip": ["PHI1006"], "include": ["PHI1006"]},
            "include[0]",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "weights": {"invalid_key": 1.0}},
            "weights.invalid_key",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "weights": {"unlocks": -1.0}},
            "weights.unlocks",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "weights": {"unlocks": "not-a-number"}},
            "weights.unlocks",
        ),
        # Các trường bị cấm theo §6.11: limit, assumptions, swap
        (f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", {"semesters_completed": 0, "limit": 5}, "limit"),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "assumptions": [{"course_code": "MAT2505", "status": "passed"}]},
            "assumptions",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "swap": [{"course_code": "MAT2505", "replacement": "MAT2323"}]},
            "swap",
        ),
    ],
)
def test_transcript_recommendations_validation_422_fields(
    api_client_all: TestClient, url: str, body: dict, expected_field: str
):
    """API-5: Kiểm tra mọi ca 422 validation_error và khóa đường dẫn trong details.fields (§5, §6.11)."""
    r = api_client_all.post(url, json=body)
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert isinstance(err["details"], dict)
    actual_fields = set(err["details"]["fields"])
    assert actual_fields == {expected_field}, f"Kỳ vọng {{{expected_field}}} nhưng có {actual_fields}"
    assert "request_id" not in err


def test_transcript_recommendations_defaults_determinism_stateless_and_privacy(
    api_client_all: TestClient, repo_all
):
    """API-5: Mặc định max_credits = min(max(20, min_credits), trần khung), tất định, không ghi DB, không lộ trường nhạy cảm."""
    before = _table_row_counts(repo_all)

    # 1. Mặc định khi không gửi min_credits/max_credits -> [10, 20]
    body_default = {**T03_TRANSCRIPT_BODY}
    r1 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", json=body_default)
    r2 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", json=body_default)
    assert r1.status_code == 200, r1.text
    assert r1.content == r2.content
    assert "fairness_group" not in r1.text
    assert "gender" not in r1.text
    d1 = r1.json()
    assert d1["credit_window"]["min_credits"] == 10
    assert d1["credit_window"]["max_credits"] == 20
    assert d1["what_if"] is False

    # 2. Gửi min_credits=25 mà không gửi max_credits -> mặc định max_credits = min(max(20, 25), 40) = 25
    r_high = api_client_all.post(
        f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
        json={**T03_TRANSCRIPT_BODY, "min_credits": 25},
    )
    assert r_high.status_code == 200, r_high.text
    assert r_high.json()["credit_window"]["min_credits"] == 25
    assert r_high.json()["credit_window"]["max_credits"] == 25

    # 3. Gửi skip và include hợp lệ -> what_if = true, đủ cấu trúc §6.11
    r_wi = api_client_all.post(
        f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
        json={**T03_TRANSCRIPT_BODY, "min_credits": 15, "max_credits": 20, "skip": ["MAT2503"], "include": ["MAT2407"]},
    )
    assert r_wi.status_code == 200, r_wi.text
    d_wi = r_wi.json()
    assert d_wi["what_if"] is True
    assert d_wi["target_semester"] == 3
    assert isinstance(d_wi["items"], list)
    assert isinstance(d_wi["not_selected"], list)
    assert isinstance(d_wi["not_eligible"], list)
    assert isinstance(d_wi["warnings"], list)

    after = _table_row_counts(repo_all)
    assert before == after, f"Bảng DB thay đổi sau request stateless: {before} -> {after}"


def test_transcript_recommendation_schema_keeps_max_credits_none_and_checks_order_only_when_both_sent():
    """API-5: Schema giữ `max_credits=None` khi client không gửi; chỉ kiểm `min_credits > max_credits` khi gửi cả hai."""
    from pydantic import ValidationError

    from src.api.schemas.transcript import TranscriptRecommendationIn

    # Không gửi max_credits: giữ None (kể cả khi min_credits lớn), mặc định do tầng xếp hạng tính theo trần của khung
    assert TranscriptRecommendationIn(semesters_completed=0, results=[]).max_credits is None
    assert TranscriptRecommendationIn(semesters_completed=0, results=[], min_credits=30).max_credits is None

    # Gửi cả hai và min_credits > max_credits: lỗi ở min_credits
    with pytest.raises(ValidationError) as exc_info:
        TranscriptRecommendationIn(semesters_completed=0, results=[], min_credits=25, max_credits=20)
    assert [error["loc"] for error in exc_info.value.errors()] == [("min_credits",)]

    # Gửi cả hai hợp lệ: giữ nguyên giá trị client gửi
    assert TranscriptRecommendationIn(semesters_completed=0, results=[], min_credits=10, max_credits=15).max_credits == 15


def test_transcript_recommendations_default_max_credits_respects_curriculum_cap(api_client_all: TestClient):
    """API-5: Khung có trần thấp (DEMO: 12) mà client không gửi max_credits -> 200 với max_credits = trần, không 422."""
    r = api_client_all.post(f"{DEMO_CURRICULUM_URL}/recommendations", json={"semesters_completed": 0, "results": []})
    assert r.status_code == 200, r.text
    cw = r.json()["credit_window"]
    # DEMO-7480201-2024 có max_credits_per_term = 12 -> min(max(20, 10), 12) = 12
    assert cw["min_credits"] == 10
    assert cw["max_credits"] == 12
    assert cw["total_credits"] <= cw["max_credits"]


def test_transcript_recommendations_forwards_missing_max_credits_and_returns_window_from_result(
    api_client_all: TestClient, repo_all, monkeypatch: pytest.MonkeyPatch
):
    """API-5: Client không gửi max_credits -> `recommend()` nhận None; phản hồi lấy khoảng từ `credit_window` của kết quả."""
    import pandas as pd

    import src.recommender

    captured: dict = {}

    def fake_build_student(curriculum, courses, conversions, semesters_completed, results):
        return {"student_id": None, "target_semester": semesters_completed + 1, "warnings": []}

    def fake_recommend(repo, student, weights=None, skip=None, include=None, min_credits=None, max_credits=None):
        captured["max_credits"] = max_credits
        # Giả lập RANK-3: tự tính mặc định min(max(20, min_credits), trần của khung) rồi trả lại trong credit_window
        used_max = 12
        return {
            "what_if": False,
            "weights": {"outstanding_retake": 3.0},
            "target_semester": 1,
            "credit_window": {
                "min_credits": min_credits,
                "max_credits": used_max,
                "total_credits": 0,
                "text": "Không có học phần nào để xếp.",
            },
            "candidate_count": 0,
        }

    monkeypatch.setattr(transcript_router, "build_student", fake_build_student)
    monkeypatch.setattr(
        repo_all,
        "grade_conversions",
        lambda curriculum_code: pd.DataFrame(
            [{"letter": "B", "min_score": 7.0, "max_score": 7.9, "grade_point": 3.0, "is_pass": 1}]
        ),
        raising=False,
    )
    monkeypatch.setattr(src.recommender, "recommend", fake_recommend)

    r = api_client_all.post(f"{DEMO_CURRICULUM_URL}/recommendations", json={"semesters_completed": 0, "results": []})
    assert r.status_code == 200, r.text
    assert captured["max_credits"] is None
    assert r.json()["credit_window"]["max_credits"] == 12


def test_transcript_recommendations_live_pipeline_wiring(
    api_client_all: TestClient, repo_all, monkeypatch: pytest.MonkeyPatch
):
    """API-5: Kiểm tra nối tầng thật (DATA-4 + RULES-4 + RANK-3 + EXPLAIN-2) và chuyển đổi ValueError -> 422."""
    import pandas as pd

    import src.recommender

    captured: dict = {}

    def fake_grade_conversions(curriculum_code: str):
        return pd.DataFrame([{"letter": "B", "min_score": 7.0, "max_score": 7.9, "grade_point": 3.0, "is_pass": 1}])

    def fake_build_student(curriculum, courses, conversions, semesters_completed, results):
        return {
            "student_id": None,
            "university_code": "HUS",
            "curriculum_code": "HUS-7480113QTD-2022",
            "target_semester": semesters_completed + 1,
            "passed_courses": ["PHI1006"],
            "outstanding_courses": ["MAT2505"],
            "latest_scores": {"PHI1006": 7.5, "MAT2505": 3.0},
            "latest_attempts": {},
            "warnings": [],
        }

    def fake_recommend(repo, student, weights=None, skip=None, include=None, min_credits=None, max_credits=None):
        captured["recommend_kwargs"] = {
            "student_id": student.get("student_id"),
            "weights": weights,
            "skip": skip,
            "include": include,
            "min_credits": min_credits,
            "max_credits": max_credits,
        }
        return {
            "what_if": bool(skip or include),
            "weights": weights or {"outstanding_retake": 3.0, "overdue": 2.0, "on_time": 2.0,
                                   "unlocks": 1.5, "strong_topic": 1.0, "interest": 0.5},
            "target_semester": 3,
            "credit_window": {
                "min_credits": min_credits,
                "max_credits": max_credits,
                "total_credits": 3,
                "text": f"Tổng 3 tín chỉ, thấp hơn mức tối thiểu {min_credits} bạn đặt.",
            },
            "candidate_count": 2,
            "items": [
                {
                    "rank": 1,
                    "course_code": "MAT2505",
                    "course_name": "Lập trình cơ bản",
                    "credits": 3,
                    "block_code": "III",
                    "status": "retake",
                    "score": 3.0,
                    "reasons": [
                        {
                            "code": "outstanding_retake",
                            "contribution": 3.0,
                            "text": "Bạn chưa đạt môn này ở kỳ 2 (điểm 3,0).",
                            "data": {"semester": 2, "score": 3.0},
                        }
                    ],
                }
            ],
            "not_selected": [
                {
                    "course_code": "MAT2503",
                    "course_name": "Giải tích 3",
                    "credits": 2,
                    "block_code": "IV",
                    "status": "eligible",
                    "score": 2.0,
                    "reason": "skipped",
                    "text": "Bạn chọn chưa học Giải tích 3 ở kỳ này.",
                    "data": {},
                }
            ],
            "not_eligible": [
                {
                    "course_code": "FLF1107",
                    "course_name": "Tiếng Anh B1",
                    "credits": 5,
                    "block_code": "I.2",
                    "status": "passed",
                    "last_attempt": {"semester": 1, "score": None, "letter_grade": None},
                    "text": "Đã đạt Tiếng Anh B1 (được miễn).",
                }
            ],
            "warnings": [
                {
                    "code": "below_min_credits",
                    "text": "Chỉ xếp được 3 tín chỉ, thấp hơn mức tối thiểu bạn đặt.",
                    "data": {"min_credits": min_credits, "total_credits": 3},
                }
            ],
        }

    monkeypatch.setattr(transcript_router, "build_student", fake_build_student)
    monkeypatch.setattr(repo_all, "grade_conversions", fake_grade_conversions, raising=False)
    monkeypatch.setattr(src.recommender, "recommend", fake_recommend)

    body = {
        "semesters_completed": 2,
        "results": [{"course_code": "MAT2505", "semester": 2, "score": 3.0}],
        "min_credits": 12,
        "max_credits": 18,
        "skip": ["MAT2503"],
        "include": ["MAT2505"],
        "weights": {"unlocks": 2.5},
    }
    r = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", json=body)
    assert r.status_code == 200, r.text
    assert captured["recommend_kwargs"]["student_id"] is None
    assert captured["recommend_kwargs"]["min_credits"] == 12
    assert captured["recommend_kwargs"]["max_credits"] == 18
    assert captured["recommend_kwargs"]["skip"] == ["MAT2503"]
    assert captured["recommend_kwargs"]["include"] == ["MAT2505"]
    assert captured["recommend_kwargs"]["weights"]["unlocks"] == 2.5
    assert captured["recommend_kwargs"]["weights"]["outstanding_retake"] == 3.0

    data = r.json()
    assert data["what_if"] is True
    assert data["not_eligible"][0]["last_attempt"] == {"semester": 1, "score": None, "letter_grade": None}
    assert data["warnings"][0]["code"] == "below_min_credits"
    assert "course_code" not in data["warnings"][0]

    # Kiểm tra tầng xếp hạng báo lỗi include[0] / skip[0] không thuộc trạng thái retake/eligible -> 422
    for err_msg, expected_key in (
        ("include[0]: MAT3533 không gợi ý được ở học kỳ này (trạng thái missing_prerequisite)", "include[0]"),
        ("skip[0]: PHI1006 không gợi ý được ở học kỳ này (trạng thái passed)", "skip[0]"),
        ("max_credits: không được vượt 12 tín chỉ", "max_credits"),
    ):
        def failing_rec(repo, student, weights=None, skip=None, include=None, min_credits=None, max_credits=None, msg=err_msg):
            raise ValueError(msg)

        monkeypatch.setattr(src.recommender, "recommend", failing_rec)
        r_err = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", json=body)
        assert r_err.status_code == 422
        assert list(r_err.json()["error"]["details"]["fields"]) == [expected_key]

    # ValueError nội bộ không theo mẫu đường dẫn trường -> 500 internal_error, không rò rỉ chi tiết
    def crashing_rec(repo, student, weights=None, skip=None, include=None, min_credits=None, max_credits=None):
        raise ValueError("lỗi nội bộ tuyệt mật")

    monkeypatch.setattr(src.recommender, "recommend", crashing_rec)
    r_500 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/recommendations", json=body)
    assert r_500.status_code == 500
    assert r_500.json()["error"]["code"] == "internal_error"
    assert "tuyệt mật" not in r_500.text


def test_transcript_openapi_enums_enforced():
    """API-4/API-5: Enum của NotSelectedCourseOut.reason và TranscriptWarningOut.code được khóa trong OpenAPI."""
    spec = json.loads((PROJECT_ROOT / "docs" / "api" / "openapi.json").read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]

    reason_enum = set(schemas["NotSelectedCourseOut"]["properties"]["reason"]["enum"])
    assert reason_enum == {"skipped", "block_full", "credit_budget"}

    warning_enum = set(schemas["TranscriptWarningOut"]["properties"]["code"]["enum"])
    assert warning_enum == {"below_min_credits", "prerequisite_not_in_transcript", "studied_before_prerequisite"}


@pytest.mark.skipif(not _has_transcript_fixtures(), reason="Thiếu fixtures trong test/fixtures/transcripts/")
@pytest.mark.parametrize("fixture_name", TRANSCRIPT_FIXTURE_NAMES)
def test_transcript_recommendations_matches_contract_fixtures(api_client_all: TestClient, fixture_name: str):
    """API-5: Khớp toàn bộ 4 bảng điểm mẫu và bất biến §7 với tầng thật (§6.11)."""
    fixture = json.loads((PROJECT_ROOT / "test" / "fixtures" / "transcripts" / fixture_name).read_text(encoding="utf-8"))
    uni = fixture["university_code"]
    cur = fixture["curriculum_code"]
    req = fixture["request"]

    r = api_client_all.post(f"/v1/universities/{uni}/curricula/{cur}/recommendations", json=req)
    assert r.status_code == 200, r.text
    data = r.json()
    expected = fixture["expected"]["recommendations"]

    assert [item["course_code"] for item in data["items"]] == expected["items"]
    assert data["credit_window"]["total_credits"] == expected["total_credits"]
    assert {item["course_code"]: item["reason"] for item in data["not_selected"]} == expected["not_selected"]
    assert [w["code"] for w in data["warnings"]] == expected["warnings"]

    # Bất biến §7: total_credits <= max_credits; below_min_credits <=> total < min; phân hoạch ứng viên
    cw = data["credit_window"]
    assert cw["total_credits"] <= cw["max_credits"]
    has_below = any(w["code"] == "below_min_credits" for w in data["warnings"])
    assert has_below == (cw["total_credits"] < cw["min_credits"])
    assert len(data["items"]) + len(data["not_selected"]) == data["candidate_count"]


# =====================================================================
# 21. API-6: POST /v1/universities/{uni}/curricula/{curriculum_code}/plan-check (§6.12)
# =====================================================================


def test_transcript_plan_check_404_errors(api_client_all: TestClient):
    """API-6: 404 university_not_found và curriculum_not_found (kể cả khung thuộc trường khác)."""
    body = {"semesters_completed": 0, "results": [], "course_codes": []}

    r_uni = api_client_all.post(
        "/v1/universities/UNKNOWN_UNI/curricula/HUS-7480113QTD-2022/plan-check",
        json=body,
    )
    assert r_uni.status_code == 404
    assert r_uni.json()["error"]["code"] == "university_not_found"

    r_cur = api_client_all.post(
        "/v1/universities/HUS/curricula/NO-SUCH-CURRICULUM/plan-check",
        json=body,
    )
    assert r_cur.status_code == 404
    assert r_cur.json()["error"]["code"] == "curriculum_not_found"

    r_wrong_uni = api_client_all.post(
        "/v1/universities/DEMO/curricula/HUS-7480113QTD-2022/plan-check",
        json=body,
    )
    assert r_wrong_uni.status_code == 404
    assert r_wrong_uni.json()["error"]["code"] == "curriculum_not_found"


@pytest.mark.parametrize(
    "url,body,expected_field",
    [
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": -1, "results": [], "course_codes": []},
            "semesters_completed",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 13, "results": [], "course_codes": []},
            "semesters_completed",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": []},
            "course_codes",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "min_credits": 9},
            "min_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "min_credits": 41},
            "min_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "min_credits": 25, "max_credits": 20},
            "min_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "max_credits": 41},
            "max_credits",
        ),
        (
            f"{DEMO_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "min_credits": 10, "max_credits": 15},
            "max_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {
                "semesters_completed": 1,
                "results": [{"course_code": "MAT2505", "semester": 2, "score": 7.0}],
                "course_codes": [],
            },
            "results[0].semester",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {
                "semesters_completed": 1,
                "results": [{"course_code": "MAT2505", "semester": 1, "score": 11.0}],
                "course_codes": [],
            },
            "results[0].score",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {
                "semesters_completed": 1,
                "results": [{"course_code": "NOPE999", "semester": 1, "score": 7.0}],
                "course_codes": [],
            },
            "results[0].course_code",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "extra_forbidden": 1},
            "extra_forbidden",
        ),
    ],
)
def test_transcript_plan_check_validation_422_fields(
    api_client_all: TestClient, url: str, body: dict, expected_field: str
):
    """API-6: Kiểm tra các ca 422 validation_error và đường dẫn trường trong details.fields."""
    r = api_client_all.post(url, json=body)
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    actual_fields = set(err["details"]["fields"])
    assert actual_fields == {expected_field}, f"Kỳ vọng {{{expected_field}}} nhưng có {actual_fields}"
    assert "request_id" not in err


def test_transcript_plan_check_credits_determinism_stateless_and_privacy(
    api_client_all: TestClient, repo_all
):
    """API-6: Tính total_credits (bỏ trùng, cộng cả khối counts_toward_total=false), tất định, không ghi DB."""
    before = _table_row_counts(repo_all)

    body = {
        **T03_TRANSCRIPT_BODY,
        "course_codes": [
            "MAT2505", "MAT2323", "MAT2503", "PHI1002", "HIS1056", "MAT3533",
            "HUS1012",  # counts_toward_total = False (khối I.3), vẫn tính vào tín chỉ học kỳ
            "MAT2505",  # mã môn trùng lặp
        ],
    }
    r1 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/plan-check", json=body)
    r2 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/plan-check", json=body)

    after = _table_row_counts(repo_all)
    assert before == after, f"Bảng DB thay đổi sau request stateless: {before} -> {after}"
    assert r1.status_code == 200, r1.text
    assert r1.content == r2.content
    assert "fairness_group" not in r1.text
    assert "gender" not in r1.text

    data = r1.json()
    assert data["university_code"] == "HUS"
    assert data["curriculum_code"] == "HUS-7480113QTD-2022"
    assert data["target_semester"] == 3
    assert data["min_credits"] == 10
    assert data["max_credits"] == 20
    assert data["total_credits"] == 20
    assert data["max_credits_per_term"] == 40
    assert isinstance(data["violations"], list)
    assert isinstance(data["warnings"], list)


def test_transcript_plan_check_live_pipeline_wiring(
    api_client_all: TestClient, repo_all, monkeypatch: pytest.MonkeyPatch
):
    """API-6: Kiểm tra nối tầng thật (DATA-4 + RULES-4 + RULES-6 + EXPLAIN-2) cho plan-check."""
    import pandas as pd

    import src.explain
    import src.rules.plan

    captured: dict = {}

    def fake_grade_conversions(curriculum_code: str):
        return pd.DataFrame([{"letter": "B", "min_score": 7.0, "max_score": 7.9, "grade_point": 3.0, "is_pass": 1}])

    def fake_build_student(curriculum, courses, conversions, semesters_completed, results):
        return {
            "student_id": None,
            "university_code": "HUS",
            "curriculum_code": "HUS-7480113QTD-2022",
            "target_semester": semesters_completed + 1,
            "passed_courses": ["PHI1006"],
            "outstanding_courses": ["MAT2505"],
            "latest_scores": {"PHI1006": 7.5, "MAT2505": 3.0},
            "latest_attempts": {},
            "warnings": [],
        }

    def fake_check_plan(repo, student, course_codes, min_credits=10, max_credits=20):
        captured["check_plan_args"] = {
            "course_codes": list(course_codes),
            "min_credits": min_credits,
            "max_credits": max_credits,
        }
        return [
            {
                "code": "missing_prerequisite",
                "course_code": "MAT3533",
                "data": {"missing_prerequisites": [["MAT2323"]]},
            },
            {
                "code": "duplicate_course",
                "course_code": "MAT3533",
                "data": {"occurrence": 2},
            },
        ]

    monkeypatch.setattr(transcript_router, "build_student", fake_build_student)
    monkeypatch.setattr(repo_all, "grade_conversions", fake_grade_conversions, raising=False)
    monkeypatch.setattr(src.rules.plan, "check_plan", fake_check_plan)

    body = {
        **T03_TRANSCRIPT_BODY,
        "course_codes": ["MAT3533", "MAT3533"],
        "min_credits": 12,
        "max_credits": 18,
    }
    r = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/plan-check", json=body)
    assert r.status_code == 200, r.text
    assert captured["check_plan_args"] == {
        "course_codes": ["MAT3533", "MAT3533"],
        "min_credits": 12,
        "max_credits": 18,
    }
    data = r.json()
    assert data["valid"] is False
    assert data["total_credits"] == 3
    assert len(data["violations"]) == 2
    assert all("Học máy" in v["text"] for v in data["violations"])

    # ValueError có đường dẫn trường từ check_plan -> 422
    def failing_plan(repo, student, course_codes, min_credits=10, max_credits=20):
        raise ValueError("max_credits: vượt quá mức tối đa của khung")

    monkeypatch.setattr(src.rules.plan, "check_plan", failing_plan)
    r_422 = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/plan-check", json=body)
    assert r_422.status_code == 422
    assert list(r_422.json()["error"]["details"]["fields"]) == ["max_credits"]


@pytest.mark.parametrize(
    ("url", "extra_body", "expected_max_credits"),
    [
        # HUS có max_credits_per_term = 40: min(max(20, min_credits), 40)
        (TRANSCRIPT_CURRICULUM_URL, {}, 20),
        (TRANSCRIPT_CURRICULUM_URL, {"min_credits": 25}, 25),
        # DEMO có max_credits_per_term = 12: mặc định bị chặn bởi trần của khung, không ra 422
        (DEMO_CURRICULUM_URL, {}, 12),
        # Client gửi max_credits thì giữ nguyên
        (TRANSCRIPT_CURRICULUM_URL, {"max_credits": 15}, 15),
    ],
)
def test_transcript_plan_check_default_max_credits_is_computed_by_endpoint(
    api_client_all: TestClient,
    repo_all,
    monkeypatch: pytest.MonkeyPatch,
    url: str,
    extra_body: dict,
    expected_max_credits: int,
):
    """API-6: `check_plan()` không lấy mặc định, nên endpoint tự tính `min(max(20, min_credits), trần của khung)` (§6.12)."""
    import pandas as pd

    import src.rules.plan

    captured: dict = {}

    def fake_build_student(curriculum, courses, conversions, semesters_completed, results):
        return {"student_id": None, "target_semester": semesters_completed + 1, "warnings": []}

    def fake_check_plan(repo, student, course_codes, min_credits=None, max_credits=None):
        captured["max_credits"] = max_credits
        return []

    monkeypatch.setattr(transcript_router, "build_student", fake_build_student)
    monkeypatch.setattr(
        repo_all,
        "grade_conversions",
        lambda curriculum_code: pd.DataFrame(
            [{"letter": "B", "min_score": 7.0, "max_score": 7.9, "grade_point": 3.0, "is_pass": 1}]
        ),
        raising=False,
    )
    monkeypatch.setattr(src.rules.plan, "check_plan", fake_check_plan)

    r = api_client_all.post(
        f"{url}/plan-check", json={"semesters_completed": 0, "results": [], "course_codes": [], **extra_body}
    )
    assert r.status_code == 200, r.text
    assert captured["max_credits"] == expected_max_credits
    assert r.json()["max_credits"] == expected_max_credits


def test_transcript_plan_check_reports_violations_with_real_layers(api_client_all: TestClient):
    """API-6: Kế hoạch có môn chưa đủ tiên quyết và thiếu tín chỉ phải `valid=false` (không được luôn hợp lệ)."""
    r = api_client_all.post(
        f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
        json={**T03_TRANSCRIPT_BODY, "course_codes": ["MAT3533"]},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["valid"] is False
    by_code = {(v["code"], v.get("course_code")) for v in data["violations"]}
    # T03 chưa đạt MAT2323 nên MAT3533 chưa đủ tiên quyết (§6.11: `not_eligible`)
    assert ("missing_prerequisite", "MAT3533") in by_code
    # 3 tín chỉ thấp hơn min_credits mặc định (10): vi phạm `credit_below_minimum`, không phải cảnh báo
    assert any(v["code"] == "credit_below_minimum" for v in data["violations"])
    assert "below_min_credits" not in [w["code"] for w in data["warnings"]]


def _contract_json_examples(section: str) -> list[dict]:
    """Các khối ```json trong một mục `### <section>` của hợp đồng, theo thứ tự xuất hiện."""
    import re

    text = (PROJECT_ROOT / "docs" / "architecture" / "api-contract.md").read_text(encoding="utf-8")
    start = text.index(f"### {section} ")
    end = text.find("\n### ", start + 1)
    body = text[start : end if end != -1 else len(text)]
    return [json.loads(block) for block in re.findall(r"```json\n(.*?)\n```", body, flags=re.DOTALL)]


def test_transcript_plan_check_matches_contract_example(api_client_all: TestClient):
    """API-6: Phản hồi khớp ví dụ §6.12 (body T03 của §6.10 cộng body §6.12), như test của §6.10 và §6.11."""
    examples = _contract_json_examples("6.12")
    assert len(examples) >= 2, "§6.12 phải có ví dụ body và ví dụ phản hồi (xem RANK-3, DATA-3, #36)"
    request_example, response_example = examples[0], examples[1]
    # Ví dụ trong hợp đồng ghi `results` là chuỗi giữ chỗ "... như mục 6.10 ...": chỉ lấy phần bổ sung, giữ bảng điểm T03.
    extra = {key: request_example[key] for key in ("course_codes", "min_credits", "max_credits")}

    r = api_client_all.post(f"{TRANSCRIPT_CURRICULUM_URL}/plan-check", json={**T03_TRANSCRIPT_BODY, **extra})
    assert r.status_code == 200, r.text
    assert r.json() == response_example


# =====================================================================
# 22. Kiểu dữ liệu chặt (Strict types) cho cả 3 endpoint transcript (Lỗi 2 / §6.10, §6.11, §6.12)
# =====================================================================


@pytest.mark.parametrize(
    "url,body,expected_field",
    [
        # --- score: chuỗi và boolean bị từ chối ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1, "score": "7.5"}]},
            "results[0].score",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1, "score": True}]},
            "results[0].score",
        ),
        # --- exempted: chuỗi và int bị từ chối ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1, "exempted": "yes"}]},
            "results[0].exempted",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1, "exempted": "true"}]},
            "results[0].exempted",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1, "exempted": 1}]},
            "results[0].exempted",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": 1, "exempted": 0}]},
            "results[0].exempted",
        ),
        # --- semester: boolean bị từ chối ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": 2, "results": [{"course_code": "MAT2505", "semester": True, "score": 5.0}]},
            "results[0].semester",
        ),
        # --- semesters_completed: chuỗi bị từ chối ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": "2", "results": []},
            "semesters_completed",
        ),
        # --- min_credits: chuỗi và boolean bị từ chối ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "min_credits": "15"},
            "min_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "min_credits": True},
            "min_credits",
        ),
        # --- weights values: boolean và chuỗi bị từ chối ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "weights": {"unlocks": True}},
            "weights.unlocks",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "weights": {"unlocks": "1.5"}},
            "weights.unlocks",
        ),
        # --- skip: chứa số hoặc chuỗi rỗng ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "skip": [123]},
            "skip[0]",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "skip": [""]},
            "skip[0]",
        ),
        # --- course_codes: chứa mã dài hơn 32 ký tự ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {
                "semesters_completed": 0,
                "results": [],
                "course_codes": ["X" * 33],
            },
            "course_codes[0]",
        ),
        # --- skip: dài hơn 200 phần tử ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {
                "semesters_completed": 0,
                "results": [],
                "skip": [f"M{i}" for i in range(201)],
            },
            "skip",
        ),
        # --- min_credits cho plan-check: chuỗi bị từ chối ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "min_credits": "15"},
            "min_credits",
        ),
        # --- course_code: chuỗi rỗng và mã > 32 ký tự trong results ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": 2, "results": [{"course_code": "", "semester": 1, "score": 7.0}]},
            "results[0].course_code",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/transcript",
            {"semesters_completed": 2, "results": [{"course_code": "X" * 33, "semester": 1, "score": 7.0}]},
            "results[0].course_code",
        ),
        # --- include: chứa số hoặc chuỗi rỗng hoặc > 200 phần tử ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "include": [123]},
            "include[0]",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "include": [""]},
            "include[0]",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "include": [f"M{i}" for i in range(201)]},
            "include",
        ),
        # --- course_codes cho plan-check: chứa chuỗi rỗng hoặc > 200 phần tử ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [""]},
            "course_codes[0]",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [f"M{i}" for i in range(201)]},
            "course_codes",
        ),
        # --- min_credits và max_credits sai kiểu cho cả hai endpoint ---
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "min_credits": True},
            "min_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "max_credits": "20"},
            "max_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
            {"semesters_completed": 0, "results": [], "max_credits": True},
            "max_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "max_credits": "20"},
            "max_credits",
        ),
        (
            f"{TRANSCRIPT_CURRICULUM_URL}/plan-check",
            {"semesters_completed": 0, "results": [], "course_codes": [], "max_credits": True},
            "max_credits",
        ),
    ],
)
def test_strict_type_validation_422(api_client_all: TestClient, url: str, body: dict, expected_field: str):
    """Lỗi 2: Strict types trong schema transcript – chuỗi/boolean/số sai loại phải trả 422 với đúng field."""
    r = api_client_all.post(url, json=body)
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    fields = err["details"]["fields"]
    assert set(fields) == {expected_field}, f"Kỳ vọng {{{expected_field}}} nhưng có {set(fields)}"
    assert "request_id" not in err


def test_transcript_recommendations_weights_error_names_each_bad_key(api_client_all: TestClient):
    """Mỗi trọng số sai có một khóa `weights.<mã>` riêng trong `details.fields`."""
    r = api_client_all.post(
        f"{TRANSCRIPT_CURRICULUM_URL}/recommendations",
        json={"semesters_completed": 0, "results": [], "weights": {"khong_co_ma_nay": 1.0, "unlocks": -1.0}},
    )
    assert r.status_code == 422, r.text
    assert set(r.json()["error"]["details"]["fields"]) == {"weights.khong_co_ma_nay", "weights.unlocks"}


# =====================================================================
# 24. plan_undo (Feat/vt097 plan undo, #35) phải còn được đăng ký trong app thật
# =====================================================================


def test_plan_undo_router_is_registered_in_app():
    """Mọi path của `plan_undo.router` có trong app thật, để gỡ router khỏi `create_app()` không bị bỏ sót.

    `test_plan_undo.py` tự dựng app riêng nên không bắt được lỗi này.
    """
    from src.api.routers import plan_undo
    from src.api.version import API_VERSION

    expected = {f"/{API_VERSION}{route.path}" for route in plan_undo.router.routes}
    assert expected, "plan_undo.router không có route nào"
    app_paths = set(create_app().openapi()["paths"])
    assert expected <= app_paths, f"Thiếu path của plan_undo trong app: {sorted(expected - app_paths)}"

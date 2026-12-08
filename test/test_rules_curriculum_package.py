import csv
import json
from copy import deepcopy
from pathlib import Path

import pytest

from src.rules.curriculum_package import validate_curriculum_package


def block(code, rule, required, parent=None, counts=True):
    return dict(
        block_code=code,
        block_name=code,
        selection_rule=rule,
        required_credits=required,
        parent_block_code=parent,
        counts_toward_total=counts,
        sort_order=1,
    )


def course(code, credits, owner, semester=1):
    return dict(
        course_code=code, course_name=code, credits=credits, block_code=owner,
        sort_no=1, recommended_semester=semester, prerequisites=[],
    )


@pytest.fixture
def package():
    return {
        "curriculum": {
            "curriculum_code": "TEST",
            "faculty_code": "F",
            "major_code": "M",
            "major_name": "Ngành mẫu",
            "name": "Khung mẫu",
            "name_en": "Example",
            "program_type": "standard",
            "effective_from_cohort": 2026,
            "total_credits": 3,
            "standard_semesters": 8,
            "max_credits_per_term": 3,
            "grading_scheme_code": "HUS_10",
            "source": {"code": "QD1", "title": "Quyết định mẫu", "document_number": "1", "issued_date": "2026-01-01"},
        },
        "blocks": [block("P", "container", 3), block("A", "all", 3, "P")],
        "courses": [course("X", 3, "A")],
    }


def validate(package):
    return validate_curriculum_package(package, {"X": {"name": "X", "credits": 3}, "EXT": {"name": "E", "credits": 2}}, {"F"})


def check(package, path, reason):
    assert any(e["path"] == path and reason in e["message"] for e in validate(package))


def test_minimal(package):
    assert validate(package) == []


@pytest.mark.parametrize(
    ("section", "index", "key", "value", "path", "reason"),
    [
        ("curriculum", None, "total_credits", 1, "curriculum.total_credits", "tính được là 3, khác total_credits 1"),
        ("blocks", 0, "required_credits", 1, "blocks[0].required_credits", "khối con"),
        ("blocks", 1, "required_credits", 1, "blocks[1].required_credits", "các môn"),
        ("courses", 0, "block_code", "P", "courses[0].block_code", "khối lá"),
        ("courses", 0, "block_code", "?", "courses[0].block_code", "không tồn tại"),
        ("courses", 0, "course_name", "Y", "courses[0]", "Tên"),
        ("courses", 0, "credits", 2, "courses[0]", "tín chỉ"),
        ("courses", 0, "prerequisites", [["?"]], "courses[0].prerequisites[0]", "thuộc gói"),
        ("blocks", 1, "parent_block_code", "?", "blocks[1].parent_block_code", "?"),
        ("curriculum", None, "faculty_code", "?", "curriculum.faculty_code", "?"),
        ("courses", 0, "prerequisites", [["X"]], "courses[0].prerequisites", "vòng"),
    ],
)
def test_invalid_field(package, section, index, key, value, path, reason):
    target = package[section] if index is None else package[section][index]
    target[key] = value
    check(package, path, reason)


def test_duplicate_blocks(package):
    package["blocks"].append(package["blocks"][1].copy())
    check(package, "blocks[2].block_code", "trùng")


def test_duplicate_container_and_independent_total(package):
    package["blocks"].append(package["blocks"][0].copy())
    package["curriculum"]["total_credits"] = 5
    assert [e["path"] for e in validate(package)] == ["blocks[2].block_code", "curriculum.total_credits"]


def test_assignment_to_non_container_parent(package):
    package["blocks"].append(block("S", "all", 0, "A", False))
    check(package, "courses[0].block_code", "khối lá")


@pytest.fixture
def semesters(package):
    package["blocks"].append(block("B", "all", 4, "P", False))
    package["courses"][0]["recommended_semester"] = 2
    package["courses"].extend([course("Y", 2, "B", 1), course("Z", 2, "B", 3)])
    return package


@pytest.mark.parametrize("group", [["Y"], ["Y", "MISSING"], ["Y", "EXT"], ["Z", "Y"]])
def test_unknown_or_alternative(semesters, group):
    semesters["courses"][0]["prerequisites"] = [group]
    assert validate(semesters) == []


@pytest.mark.parametrize("group", [[], ["EXT"], ["UNKNOWN"]])
def test_group_without_internal_course(semesters, group):
    semesters["courses"][0]["prerequisites"] = [["Y"], group]
    assert validate(semesters) == [{
        "path": "courses[0].prerequisites[1]",
        "message": "Nhóm tiên quyết của X phải có ít nhất một học phần thuộc gói.",
    }]


@pytest.mark.parametrize("semester", [2, 3])
def test_prerequisite_must_be_earlier(semesters, semester):
    semesters["courses"][1]["recommended_semester"] = semester
    semesters["courses"][0]["prerequisites"] = [["Y", "EXT"]]
    assert validate(semesters) == [{
        "path": "courses[0].prerequisites[0]",
        "message": "Nhóm tiên quyết của X cần có học phần thuộc gói ở học kỳ sớm hơn.",
    }]


@pytest.mark.parametrize("code", ["Y", "EXT"])
def test_duplicate_alternative(semesters, code):
    semesters["courses"][0]["prerequisites"] = [["Y", "EXT", code], ["Y"]]
    assert validate(semesters) == [{
        "path": "courses[0].prerequisites[0][2]",
        "message": f"Mã {code} bị trùng trong cùng nhóm tiên quyết của X.",
    }]


def test_duplicate_course(semesters):
    semesters["courses"].append(course("Y", 3, "B", 4))
    semesters["courses"][0]["prerequisites"] = [["Y"]]
    assert validate(semesters) == [{"path": "courses[3].course_code", "message": "Mã học phần Y bị trùng trong gói."}]


@pytest.mark.parametrize("length", [1, 2, 3])
def test_parent_cycles(package, length):
    blocks = package["blocks"]
    for i in range(length):
        blocks.append(block(str(i), "container", 0, str((i + 1) % length), False))
    package["curriculum"]["faculty_code"] = "?"
    errors = validate(package)
    assert errors[0]["path"] == "curriculum.faculty_code"
    assert errors[1:] == [
        {"path": f"blocks[{i + 2}].parent_block_code", "message": f"Khối {i} nằm trong vòng tham chiếu khối cha."}
        for i in range(length)
    ]


def test_cycle_with_or_alternative(semesters):
    semesters["courses"][0]["prerequisites"] = [["Y", "EXT"]]
    assert validate(semesters) == []
    semesters["courses"][1]["prerequisites"] = [["X"]]
    errors = validate(semesters)
    assert [e["path"] for e in errors if "học kỳ sớm hơn" in e["message"]] == ["courses[1].prerequisites[0]"]
    assert [e["path"] for e in errors if "vòng tiên quyết" in e["message"]] == [
        "courses[0].prerequisites", "courses[1].prerequisites",
    ]


def test_supplementary_all(package):
    package["blocks"].append(block("S", "all", 2, "P", False))
    package["courses"].append(course("Y", 2, "S"))
    assert validate(package) == []
    package["blocks"][-1]["required_credits"] = 3
    check(package, "blocks[2].required_credits", "các môn")


def test_exact_subset(package):
    package["blocks"].append(block("E", "choose_credits", 5, "P", False))
    package["courses"].extend(course(code, 3, "E") for code in ("A", "B", "C"))
    check(package, "blocks[2].required_credits", "đúng 5")
    package["courses"][-1]["credits"] = 2
    assert validate(package) == []
    package["blocks"][-1]["required_credits"] = 4
    check(package, "blocks[2].required_credits", "đúng 4")


def test_independent_errors_and_immutability(package):
    package["blocks"][0]["parent_block_code"] = "?"
    package["courses"][0]["prerequisites"] = [["?"]]
    catalog, faculties = {}, {"G"}
    original = deepcopy((package, catalog, faculties))
    errors = validate_curriculum_package(package, catalog, faculties)
    assert [e["path"] for e in errors] == [
        "curriculum.faculty_code",
        "blocks[0].parent_block_code",
        "courses[0].prerequisites[0]",
    ]
    assert validate_curriculum_package(package, catalog, faculties) == errors
    assert (package, catalog, faculties) == original


@pytest.mark.parametrize("code", ["HUS-7480113QTD-2022", "HUS-7460108-2022"])
def test_seed_curriculum(code):
    data = Path(__file__).resolve().parents[1] / "data"
    packages = data / "curricula" / "HUS"
    package = json.loads((packages / f"{code}.json").read_text(encoding="utf-8"))
    del package["status"]
    catalog = {}
    for path in packages.glob("HUS-*.json"):
        if path.stem != code:
            other = json.loads(path.read_text(encoding="utf-8"))
            catalog.update({c["course_code"]: {"name": c["course_name"], "credits": c["credits"]} for c in other["courses"]})
    with (data / "seed" / "faculties.csv").open(encoding="utf-8-sig", newline="") as f:
        faculties = {r["code"] for r in csv.DictReader(f) if r["university_code"] == "HUS"}
    original = deepcopy(package)
    assert validate_curriculum_package(package, catalog, faculties) == []
    assert package == original

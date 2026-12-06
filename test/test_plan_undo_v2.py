"""Bộ kiểm thử VT097-2 trên PostgreSQL thật cho `PlanUndoV2Service` và schema (VT097-2, #62).

Kiểm chứng đủ 12 ca TC-01..TC-12 chuyển từ VT-097 sang `UserDataStore` + `check_plan()` (trần khung HUS 40):
- Bỏ kho in-memory & `seed_plan()`, giao dịch nguyên tử `store.transaction()`, token lưu dạng SHA-256.
- Bỏ `X-Actor-Student-Code`, dùng `user_id` của chủ sở hữu (`TC-12`: token người khác -> 409 `reason="none"`).
- Bỏ trần 24 tín chỉ cứng, dùng `check_plan()` theo trần 40 tín chỉ của khung HUS.
- Kiểm tra thêm `plan_changed`, `plan_read_only`, `profile_required` và tranh chấp đồng thời trên PostgreSQL.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from src.api.errors import ApiError
from src.api.schemas.plan_undo import PlanRemoveV2In
from src.api.services.auth import hash_password, hash_token
from src.api.services.plan_undo import PlanUndoV2Service
from src.data.accounts import AccountStore
from src.data.db.build import scratch_build
from src.data.repository import Repository
from src.data.user_data import UserDataStore

CURRICULUM_HUS = "HUS-7480113QTD-2022"


class FakeDateTimeClock:
    """Đồng hồ giả bất biến múi giờ UTC để kiểm thử chính xác biên TTL 300 giây."""

    def __init__(self, initial: datetime | None = None) -> None:
        self.now = initial or datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now = self.now + timedelta(seconds=seconds)


@pytest.fixture(scope="module")
def v2_repo():
    with scratch_build(["data/seed"]) as engine:
        yield Repository(engine=engine)


def _create_student_with_plan(
    repo: Repository,
    course_codes: list[str],
    *,
    semesters_completed: int = 1,
    target_semester: int = 2,
    min_credits: int | None = None,
    max_credits: int | None = None,
) -> tuple[int, UserDataStore]:
    accounts = AccountStore(repo.engine)
    store = UserDataStore(repo.engine)
    user = accounts.create_user(f"vt097.{uuid4().hex[:10]}@hus.edu.vn", hash_password("mat-khau-du-dai"))
    uid = int(user["id"])
    store.save_profile(uid, CURRICULUM_HUS, cohort_year=2024)
    store.save_transcript(uid, semesters_completed, [])
    store.save_plan(uid, target_semester, course_codes, min_credits=min_credits, max_credits=max_credits)
    return uid, store


def test_tc01_unit_bva_min_valid_remove_1_course_and_undo(v2_repo):
    """TC-01 [BVA/PostgreSQL]: Biên dưới N=1 môn, dt=0.0s; undo khôi phục phiên bản trước và tăng version."""
    clock = FakeDateTimeClock()
    svc = PlanUndoV2Service(v2_repo, clock_fn=clock)
    uid, store = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400", "MAT2505"])  # 3 + 5 + 3 = 11 TC

    rem = svc.remove_planned_courses(uid, 2, ["PHI1006"])
    assert rem.plan.version == 2
    assert rem.plan.editable is True
    assert rem.plan.course_codes == ["MAT2400", "MAT2505"]
    assert rem.plan.check.total_credits == 8
    assert rem.undo.removed_codes == ["PHI1006"]
    assert rem.undo.expires_at == clock.now + timedelta(seconds=300)

    # DB chỉ lưu SHA-256 của undo_token chứ không lưu token gốc
    with v2_repo.engine.connect() as conn:
        stored_hashes = [
            r[0]
            for r in conn.execute(
                text(
                    """SELECT s.token_hash FROM plan_undo_snapshots s
                       JOIN study_plans p ON p.id = s.plan_id WHERE p.user_id = :u"""
                ),
                {"u": uid},
            ).all()
        ]
    assert stored_hashes == [hash_token(rem.undo.undo_token)]
    assert rem.undo.undo_token not in stored_hashes

    undone = svc.undo_removal(uid, 2, undo_token=rem.undo.undo_token)
    assert undone.restored_codes == ["PHI1006"]
    assert undone.plan.version == 3
    assert undone.plan.course_codes == ["PHI1006", "MAT2400", "MAT2505"]
    assert undone.plan.check.total_credits == 11
    assert store.undo_snapshot(uid, 2, hash_token(rem.undo.undo_token))["consumed_at"] is not None


def test_tc02_unit_bva_max_valid_remove_10_courses_and_undo_before_ttl_300s(v2_repo):
    """TC-02 [BVA/PostgreSQL]: Biên trên N=10 môn và hoàn tác sát biên TTL 299.9s (< 300s)."""
    clock = FakeDateTimeClock()
    svc = PlanUndoV2Service(v2_repo, clock_fn=clock)
    courses_10 = [
        "PHI1006", "HUS1011", "HUS1021", "HUS1022", "HUS1023",
        "HUS1024", "HIS1056", "MAT2505", "MAT2400", "MAT2501",
    ]  # 3+3+3+2+2+3+3+3+5+4 = 31 TC
    uid, _ = _create_student_with_plan(v2_repo, courses_10)

    rem = svc.remove_planned_courses(uid, 2, courses_10)
    assert rem.plan.course_codes == []
    assert rem.plan.check.total_credits == 0
    assert len(rem.undo.removed_codes) == 10

    # UserDataStore.consume_undo_snapshot dùng `expires_at > now`, nên 299.9s hợp lệ
    clock.advance(299.9)
    undone = svc.undo_removal(uid, 2, undo_token=rem.undo.undo_token)
    assert undone.restored_codes == courses_10
    assert undone.plan.course_codes == courses_10
    assert undone.plan.check.total_credits == 31


def test_tc03_negative_empty_course_list_n0(v2_repo):
    """TC-03 [BVA - Negative]: Danh sách rỗng N=0 -> 422 validation_error, không tạo snapshot."""
    svc = PlanUndoV2Service(v2_repo)
    uid, store = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"])

    with pytest.raises(ApiError) as exc:
        svc.remove_planned_courses(uid, 2, [])
    assert exc.value.status == 422
    assert exc.value.code == "validation_error"
    assert set(exc.value.details["fields"]) == {"course_codes"}
    assert store.plan(uid, 2)["version"] == 1
    assert store.undo_snapshot(uid, 2) is None


def test_tc04_negative_exceed_max_batch_n11(v2_repo):
    """TC-04 [BVA - Negative]: N=11 (> MAX_BATCH_REMOVE=10) -> 422 validation_error, không đổi DB."""
    svc = PlanUndoV2Service(v2_repo)
    courses_11 = [
        "PHI1006", "HUS1011", "HUS1021", "HUS1022", "HUS1023",
        "HUS1024", "HIS1056", "MAT2505", "MAT2400", "MAT2501", "MAT3500",
    ]
    uid, store = _create_student_with_plan(v2_repo, courses_11)

    with pytest.raises(ApiError) as exc:
        svc.remove_planned_courses(uid, 2, courses_11)
    assert exc.value.status == 422
    assert exc.value.code == "validation_error"
    assert set(exc.value.details["fields"]) == {"course_codes"}
    assert store.plan(uid, 2)["version"] == 1
    assert store.undo_snapshot(uid, 2) is None


def test_tc05_negative_code_and_token_boundaries(v2_repo):
    """TC-05 [BVA - Negative]: Mã rỗng, L=2, L=17, ký tự lạ, mã lặp, không có trong kế hoạch và token sai biên."""
    svc = PlanUndoV2Service(v2_repo)
    uid, store = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"])

    # Biên mã hợp lệ L=3 và L=16 qua schema
    validated = PlanRemoveV2In.model_validate({"course_codes": ["  ABC  ", "HUS_MAT3514_2026"]})
    assert validated.course_codes == ["ABC", "HUS_MAT3514_2026"]

    for bad_code in ["", "   ", "IT", "HUS_MAT3514_EXTRA", "MAT$3514", "PEC1008"]:
        with pytest.raises(ApiError, match=None) as exc:
            svc.remove_planned_courses(uid, 2, [bad_code])
        assert exc.value.status == 422
        assert exc.value.code == "validation_error"
        assert "course_codes[0]" in exc.value.details["fields"]

    with pytest.raises(ApiError) as dup_exc:
        svc.remove_planned_courses(uid, 2, ["PHI1006", "PHI1006"])
    assert dup_exc.value.status == 422
    assert "course_codes[1]" in dup_exc.value.details["fields"]

    for bad_token in ["", "   ", "tok12", "u" * 65]:
        with pytest.raises(ApiError) as tok_exc:
            svc.undo_removal(uid, 2, undo_token=bad_token)
        assert tok_exc.value.status == 422
        assert "undo_token" in tok_exc.value.details["fields"]

    assert store.plan(uid, 2)["version"] == 1
    assert store.undo_snapshot(uid, 2) is None


def test_tc06_bva_hus_max_credits_40_passes_check_plan(v2_repo):
    """TC-06 [BVA]: Bỏ trần 24 TC cứng — kế hoạch đặt max_credits=40 (trần HUS) đúng 40 TC không bị credit_limit_exceeded."""
    svc = PlanUndoV2Service(v2_repo)
    # 5+5 + 4+4+4+4+4 + 3+3+2+2 = 40 TC đúng trần khung HUS-7480113QTD-2022
    courses_40 = [
        "FLF1107", "MAT2400",
        "MAT2501", "MAT2502", "MAT2323", "MAT3500", "MAT3507",
        "PHI1006", "HUS1011", "HUS1022", "HUS1023",
    ]
    uid, _ = _create_student_with_plan(v2_repo, courses_40, max_credits=40)

    rem = svc.remove_planned_courses(uid, 2, ["HUS1022"])
    assert rem.plan.min_credits is None
    assert rem.plan.max_credits == 40
    assert rem.plan.check.total_credits == 38
    assert rem.plan.check.max_credits_per_term == 40
    assert all(v.code != "credit_limit_exceeded" for v in rem.plan.check.violations)

    undone = svc.undo_removal(uid, 2, undo_token=rem.undo.undo_token)
    assert undone.plan.check.total_credits == 40
    assert undone.plan.check.max_credits_per_term == 40
    assert all(v.code != "credit_limit_exceeded" for v in undone.plan.check.violations)


def test_tc07_exceed_40_credits_reports_check_violation_and_plan_changed_returns_409(v2_repo):
    """TC-07 [VT097-2]: Vượt trần 40 TC vẫn hoàn tác được và báo trong check.violations; sửa kế hoạch -> plan_changed."""
    svc = PlanUndoV2Service(v2_repo)
    courses_43 = [
        "FLF1107", "MAT2400",
        "MAT2501", "MAT2502", "MAT2323", "MAT3500", "MAT3507",
        "PHI1006", "HUS1011", "HUS1022", "HUS1023", "HUS1021",
    ]  # 40 + 3 = 43 TC
    uid, store = _create_student_with_plan(v2_repo, courses_43, max_credits=40)

    rem = svc.remove_planned_courses(uid, 2, ["HUS1021"])
    assert rem.plan.check.total_credits == 40

    # Khi chưa sửa kế hoạch, undo vẫn khôi phục được bản nháp 43 TC và check_plan báo vi phạm vượt trần 40
    undone = svc.undo_removal(uid, 2, undo_token=rem.undo.undo_token)
    assert undone.plan.check.total_credits == 43
    assert undone.plan.check.valid is False
    credit_violations = [v for v in undone.plan.check.violations if v.code == "credit_limit_exceeded"]
    assert len(credit_violations) == 1
    assert credit_violations[0].data["max_credits"] == 40
    assert credit_violations[0].data["total_credits"] == 43

    # Nếu kế hoạch bị lưu phiên bản mới sau lần remove -> 409 undo_unavailable (reason="plan_changed")
    rem2 = svc.remove_planned_courses(uid, 2, ["HUS1022"])
    store.save_plan(uid, 2, rem2.plan.course_codes + ["HUS1024"], expected_version=rem2.plan.version)
    with pytest.raises(ApiError) as changed_exc:
        svc.undo_removal(uid, 2, undo_token=rem2.undo.undo_token)
    assert changed_exc.value.status == 409
    assert changed_exc.value.code == "undo_unavailable"
    assert changed_exc.value.details == {"reason": "plan_changed"}
    assert "HUS1024" in store.plan(uid, 2)["course_codes"]


def test_tc08_negative_ttl_expired_at_300_1s(v2_repo):
    """TC-08 [BVA - Negative]: Quá 300.1s -> 409 undo_unavailable (reason='expired'), kế hoạch không đổi."""
    clock = FakeDateTimeClock()
    svc = PlanUndoV2Service(v2_repo, clock_fn=clock)
    uid, store = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"])

    rem = svc.remove_planned_courses(uid, 2, ["PHI1006"])
    clock.advance(300.1)

    with pytest.raises(ApiError) as exc:
        svc.undo_removal(uid, 2, undo_token=rem.undo.undo_token)
    assert exc.value.status == 409
    assert exc.value.code == "undo_unavailable"
    assert exc.value.details == {"reason": "expired"}
    assert store.plan(uid, 2)["course_codes"] == ["MAT2400"]


def test_tc09_failure_path_double_undo_returns_consumed(v2_repo):
    """TC-09 [Failure Path]: Hoàn tác lần 2 với cùng token hoặc quick-undo -> 409 (reason='consumed')."""
    svc = PlanUndoV2Service(v2_repo)
    uid, _ = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"])

    rem = svc.remove_planned_courses(uid, 2, ["PHI1006"])
    first = svc.undo_removal(uid, 2, undo_token=rem.undo.undo_token)
    assert first.plan.version == 3

    for tok in (rem.undo.undo_token, None):
        with pytest.raises(ApiError) as exc:
            svc.undo_removal(uid, 2, undo_token=tok)
        assert exc.value.status == 409
        assert exc.value.code == "undo_unavailable"
        assert exc.value.details == {"reason": "consumed"}


def test_tc10_validation_and_plan_state_guards(v2_repo):
    """TC-10 [Validation & State]: Mã toàn khoảng trắng, thiếu hồ sơ, kỳ quá khứ (plan_read_only), chưa có kế hoạch."""
    svc = PlanUndoV2Service(v2_repo)
    accounts = AccountStore(v2_repo.engine)
    store = UserDataStore(v2_repo.engine)

    # Chưa chọn khung -> 409 profile_required
    no_prof = accounts.create_user(f"noprof.{uuid4().hex[:8]}@hus.edu.vn", hash_password("mat-khau-du-dai"))
    with pytest.raises(ApiError) as prof_exc:
        svc.remove_planned_courses(int(no_prof["id"]), 1, ["PHI1006"])
    assert prof_exc.value.status == 409
    assert prof_exc.value.code == "profile_required"

    # Đã học xong 2 kỳ: kỳ 2 là quá khứ (409 plan_read_only), kỳ 4 sau kỳ kế tiếp cũng chỉ đọc (409)
    uid, _ = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"], semesters_completed=1, target_semester=2)
    with pytest.raises(ApiError) as ws_exc:
        svc.remove_planned_courses(uid, 2, ["   "])
    assert ws_exc.value.status == 422
    assert "course_codes[0]" in ws_exc.value.details["fields"]

    store.save_transcript(uid, 2, [{"course_code": "PHI1006", "semester": 1, "score": 8.0}])
    for fn in (lambda: svc.remove_planned_courses(uid, 2, ["MAT2400"]), lambda: svc.undo_removal(uid, 2)):
        with pytest.raises(ApiError) as ro_exc:
            fn()
        assert ro_exc.value.status == 409
        assert ro_exc.value.code == "plan_read_only"
        assert ro_exc.value.details == {"semester": 2, "next_semester": 3}

    # Kỳ sau kỳ kế tiếp cũng có editable = false -> 409 plan_read_only (hợp đồng v2 §6.12, quy định 6);
    # 422 ở `semester` chỉ dành cho PUT (§6.11)
    for fn in (lambda: svc.remove_planned_courses(uid, 4, ["PHI1006"]), lambda: svc.undo_removal(uid, 4)):
        with pytest.raises(ApiError) as fut_exc:
            fn()
        assert fut_exc.value.status == 409
        assert fut_exc.value.code == "plan_read_only"
        assert fut_exc.value.details == {"semester": 4, "next_semester": 3}

    # Ngoài khoảng 1–12 -> 422 ở `semester`
    for bad in (0, 13):
        with pytest.raises(ApiError) as range_exc:
            svc.remove_planned_courses(uid, bad, ["PHI1006"])
        assert range_exc.value.status == 422
        assert "semester" in range_exc.value.details["fields"]

    # Kỳ kế tiếp (kỳ 3) chưa tạo kế hoạch -> 404 plan_not_found cho remove, 409 none cho undo
    with pytest.raises(ApiError) as not_found_exc:
        svc.remove_planned_courses(uid, 3, ["PHI1006"])
    assert not_found_exc.value.status == 404
    assert not_found_exc.value.code == "plan_not_found"

    with pytest.raises(ApiError) as none_exc:
        svc.undo_removal(uid, 3)
    assert none_exc.value.status == 409
    assert none_exc.value.code == "undo_unavailable"
    assert none_exc.value.details == {"reason": "none"}


def test_tc11_quick_undo_never_touches_another_users_snapshot(v2_repo):
    """TC-11 [Security - Quick Undo]: Tài khoản khác gọi quick-undo (undo_token=None) -> 409 none."""
    svc = PlanUndoV2Service(v2_repo)
    uid_a, _ = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"])
    uid_b, store = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"])

    rem_a = svc.remove_planned_courses(uid_a, 2, ["PHI1006"])
    with pytest.raises(ApiError) as exc:
        svc.undo_removal(uid_b, 2, undo_token=None)
    assert exc.value.status == 409
    assert exc.value.code == "undo_unavailable"
    assert exc.value.details == {"reason": "none"}
    assert store.plan(uid_a, 2)["course_codes"] == ["MAT2400"]

    # Chủ sở hữu A vẫn hoàn tác bình thường
    assert svc.undo_removal(uid_a, 2, undo_token=None).restored_codes == ["PHI1006"]
    assert rem_a.undo.undo_token


def test_tc12_explicit_cross_user_token_returns_409_none_not_403(v2_repo):
    """TC-12 [Security/VT097-2]: Token của tài khoản khác trả 409 undo_unavailable (reason='none'), không lộ 403."""
    svc = PlanUndoV2Service(v2_repo)
    uid_owner, _ = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"])
    uid_attacker, _ = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"])

    rem = svc.remove_planned_courses(uid_owner, 2, ["PHI1006"])

    with pytest.raises(ApiError) as exc:
        svc.undo_removal(uid_attacker, 2, undo_token=rem.undo.undo_token)
    assert exc.value.status == 409
    assert exc.value.code == "undo_unavailable"
    assert exc.value.details == {"reason": "none"}

    # Token của chủ sở hữu vẫn còn nguyên và hoàn tác thành công
    restored = svc.undo_removal(uid_owner, 2, undo_token=rem.undo.undo_token)
    assert restored.restored_codes == ["PHI1006"]
    assert restored.plan.check.total_credits == 8


def test_concurrent_undo_allows_exactly_one_success_and_rejects_rest_as_consumed(v2_repo):
    """20 luồng cùng hoàn tác đồng thời một token trên PostgreSQL: đúng 1 thành công, 19 trả consumed."""
    svc = PlanUndoV2Service(v2_repo)
    uid, store = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400", "MAT2505"])
    rem = svc.remove_planned_courses(uid, 2, ["PHI1006"])

    def attempt(_: int) -> str:
        try:
            svc.undo_removal(uid, 2, undo_token=rem.undo.undo_token)
            return "SUCCESS"
        except ApiError as exc:
            return f"{exc.status}:{exc.code}:{exc.details.get('reason')}"

    with ThreadPoolExecutor(max_workers=20) as pool:
        outcomes = list(pool.map(attempt, range(20)))

    assert outcomes.count("SUCCESS") == 1
    assert outcomes.count("409:undo_unavailable:consumed") == 19
    assert store.plan(uid, 2)["version"] == 3
    assert store.plan(uid, 2)["course_codes"] == ["PHI1006", "MAT2400", "MAT2505"]


def test_remove_rolls_back_plan_version_when_snapshot_write_fails(v2_repo, monkeypatch: pytest.MonkeyPatch):
    """Lưu phiên bản kế hoạch và tạo ảnh chụp hoàn tác nằm trong cùng transaction: lỗi một bước -> hủy hết."""
    svc = PlanUndoV2Service(v2_repo)
    uid, store = _create_student_with_plan(v2_repo, ["PHI1006", "MAT2400"], min_credits=5, max_credits=20)

    def boom(*args, **kwargs):
        raise RuntimeError("Lỗi ghi ảnh chụp giả lập")

    monkeypatch.setattr(svc.user_store, "add_undo_snapshot", boom)
    with pytest.raises(RuntimeError, match="Lỗi ghi ảnh chụp giả lập"):
        svc.remove_planned_courses(uid, 2, ["PHI1006"])

    plan_after = store.plan(uid, 2)
    assert plan_after["version"] == 1
    assert plan_after["course_codes"] == ["PHI1006", "MAT2400"]

    # Khi ghi bình thường và kế hoạch có min_credits/max_credits riêng, check_plan dùng đúng khoảng đó
    monkeypatch.undo()
    rem = svc.remove_planned_courses(uid, 2, ["MAT2400"])
    assert rem.plan.min_credits == 5
    assert rem.plan.max_credits == 20
    assert rem.plan.updated_at.utcoffset() == timedelta(hours=7)
    assert rem.undo.expires_at.utcoffset() == timedelta(hours=7)
    assert rem.plan.check.total_credits == 3
    assert any(v.code == "credit_below_minimum" for v in rem.plan.check.violations)

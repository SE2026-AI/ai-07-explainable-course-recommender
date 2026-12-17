"""Migration Alembic (DATA-5, #61): chạy được trên database trống lẫn database của v1, và luôn ra đúng lược đồ của
`src/data/db/schema.py`. CI đã khóa `data/schema/schema_postgresql.sql` theo `schema.py`; các test này khóa nốt
`migrations/` theo `schema.py`, nên quên tạo migration sau khi sửa lược đồ thì test đỏ ngay, không đợi tới lúc nâng
database production.
"""
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from conftest import seed_curricula_count
from sqlalchemy import inspect, text

from src.data.db.build import build, get_engine, temporary_database
from src.data.db.migrate import V1_REVISION, alembic_config, current_revision, migrate
from src.data.db.schema import USER_TABLES, metadata
from src.data.db.views import VIEWS
from src.data.user_data import UserDataStore
from tools import build_db

HEAD = ScriptDirectory.from_config(alembic_config()).get_current_head()


def _diff(url):
    engine = get_engine(url)
    try:
        with engine.connect() as conn:
            return compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), metadata)
    finally:
        engine.dispose()


def _tables_and_views(url):
    engine = get_engine(url)
    try:
        insp = inspect(engine)
        return set(insp.get_table_names()), set(insp.get_view_names())
    finally:
        engine.dispose()


def _count(url, table):
    engine = get_engine(url)
    try:
        with engine.connect() as conn:
            return conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
    finally:
        engine.dispose()


def test_migrating_an_empty_database_gives_exactly_schema_py():
    with temporary_database() as url:
        assert migrate(url) == [f"nâng database trống -> {HEAD}"]
        assert current_revision(url) == HEAD
        assert _diff(url) == []
        tables, views = _tables_and_views(url)
        assert set(metadata.tables) <= tables and set(VIEWS) <= views


def test_a_v1_database_is_stamped_then_upgraded_keeping_its_data():
    """Database dựng bằng `tools.build_db` của v1: có bảng tham chiếu, chưa có bảng người dùng, chưa có
    `alembic_version`. Mô phỏng bằng cách dựng ở phiên bản này rồi xóa bảng người dùng và `alembic_version`."""
    with temporary_database() as url:
        engine, _ = build(url, ["data/seed"])
        with engine.begin() as conn:
            for name in (*USER_TABLES, "alembic_version"):
                conn.execute(text(f"DROP TABLE {name} CASCADE"))
        engine.dispose()
        curricula = _count(url, "curricula")
        assert migrate(url) == [f"đánh dấu {V1_REVISION}: database dựng ở lược đồ 3.0.0 (v1)", f"nâng {V1_REVISION} -> {HEAD}"]
        assert _count(url, "curricula") == curricula == seed_curricula_count()
        assert _diff(url) == []


def test_build_records_the_head_revision_so_migrate_has_nothing_to_guess():
    with temporary_database() as url:
        build(url, ["data/seed"])[0].dispose()
        assert current_revision(url) == HEAD
        assert migrate(url) == [], "database dựng bằng build() đã ở head"
        assert _diff(url) == []


def test_a_database_built_before_build_recorded_its_revision_is_stamped_at_head():
    """Database dựng bằng `build()` của bản #66 đầu tiên: đủ mọi bảng nhưng chưa có `alembic_version`."""
    with temporary_database() as url:
        engine, _ = build(url, ["data/seed"])
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE alembic_version"))
        engine.dispose()
        assert migrate(url) == ["đánh dấu head: database dựng bằng build() khi chưa ghi alembic_version"]
        assert current_revision(url) == HEAD
        assert migrate(url) == [], "chạy lại không làm gì"


def test_build_on_a_migrated_database_upgrades_it_instead_of_creating_tables_behind_alembic():
    """`create_all()` không sửa bảng đã có và không ghi `alembic_version`. Nếu `build()` chỉ dựa vào nó thì trên
    database đang ở phiên bản cũ, bảng người dùng được tạo ngoài migration, rồi `tools.migrate` chạy lại migration
    tạo đúng các bảng đó và vấp lỗi bảng đã tồn tại. `build()` phải nâng database lên head trước."""
    with temporary_database() as url:
        migrate(url)
        command.downgrade(alembic_config(url), V1_REVISION)
        build(url, ["data/seed"])[0].dispose()
        assert current_revision(url) == HEAD
        assert _diff(url) == []
        assert migrate(url) == []


def test_downgrading_to_v1_removes_only_user_tables():
    with temporary_database() as url:
        migrate(url)
        command.downgrade(alembic_config(url), V1_REVISION)
        tables, views = _tables_and_views(url)
        assert not tables & set(USER_TABLES)
        assert set(metadata.tables) - set(USER_TABLES) <= tables and set(VIEWS) <= views


def test_transcript_score_migration_preserves_existing_rows_and_allows_full_float_precision():
    """Upgrade existing v2 rows from NUMERIC(4, 2) without losing their values, then retain later precision."""
    with temporary_database() as url:
        command.upgrade(alembic_config(url), "0002")
        engine = get_engine(url)
        with engine.begin() as conn:
            user_id = conn.execute(
                text("INSERT INTO users (email, password_hash) VALUES ('precision@hus.edu.vn', 'hash') RETURNING id")
            ).scalar_one()
            conn.execute(
                text("INSERT INTO student_profiles (user_id, university_code, curriculum_code) "
                     "VALUES (:user_id, 'HUS', 'HUS-7480113QTD-2022')"),
                {"user_id": user_id},
            )
            conn.execute(
                text("INSERT INTO transcript_results (user_id, course_code, semester, score) "
                     "VALUES (:user_id, 'HUS1011', 1, 4.99)"),
                {"user_id": user_id},
            )
        command.upgrade(alembic_config(url), "head")
        with engine.connect() as conn:
            score, score_type = conn.execute(
                text("SELECT score, pg_typeof(score)::text FROM transcript_results WHERE user_id = :user_id"),
                {"user_id": user_id},
            ).one()
        assert str(score_type) == "double precision"
        assert float(score) == 4.99, "legacy two-decimal scores must remain unchanged during type migration"

        store = UserDataStore(engine)
        store.save_transcript(user_id, 1, [{"course_code": "HUS1011", "semester": 1, "score": 4.999}])
        assert store.transcript(user_id)["results"][0]["score"] == 4.999
        with pytest.raises(RuntimeError, match="stored scores have more than two decimal places"):
            command.downgrade(alembic_config(url), "0002")
        assert current_revision(url) == HEAD
        assert store.transcript(user_id)["results"][0]["score"] == 4.999
        engine.dispose()


def test_production_build_migrates_loads_seed_and_never_reloads_silently(capsys):
    with temporary_database() as url:
        counts, code = build_db._production(url, reload=False)
        assert code == 0 and counts["curricula"] == seed_curricula_count()
        assert counts.get("students", 0) == 0, "không nạp dữ liệu giả lập"
        assert current_revision(url) == HEAD
        counts, code = build_db._production(url, reload=False)
        assert (counts, code) == ({}, 1)
        assert "--reload-reference" in capsys.readouterr().err
        counts, code = build_db._production(url, reload=True)
        assert code == 0 and counts["curricula"] == seed_curricula_count()

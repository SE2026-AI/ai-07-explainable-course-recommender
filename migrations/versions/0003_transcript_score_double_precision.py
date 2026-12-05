"""Keep the full precision of scores accepted by the §6.10 API.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "transcript_results",
        "score",
        existing_type=sa.Numeric(precision=4, scale=2),
        type_=postgresql.DOUBLE_PRECISION(),
        existing_nullable=True,
        postgresql_using="score::double precision",
    )


def downgrade() -> None:
    # Do not silently lose valid scores written after this migration.
    has_extra_precision = op.get_bind().execute(
        sa.text("""SELECT EXISTS (
                     SELECT 1 FROM transcript_results
                     WHERE score IS NOT NULL AND score <> round(score::numeric, 2)::double precision
                 )""")
    ).scalar_one()
    if has_extra_precision:
        raise RuntimeError("Cannot downgrade transcript scores: stored scores have more than two decimal places")
    op.alter_column(
        "transcript_results",
        "score",
        existing_type=postgresql.DOUBLE_PRECISION(),
        type_=sa.Numeric(precision=4, scale=2),
        existing_nullable=True,
        postgresql_using="score::numeric(4, 2)",
    )

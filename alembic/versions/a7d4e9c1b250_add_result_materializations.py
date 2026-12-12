"""Record import provenance per committed import unit (docs/PLAN-portable-data.md P6)."""

from alembic import op
import sqlalchemy as sa

revision = "a7d4e9c1b250"
down_revision = "f3a9b6c2d801"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "result_materializations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("result_set_id", sa.Integer(), sa.ForeignKey("result_sets.id"), nullable=False),
        sa.Column("result_set_created_at", sa.DateTime(), nullable=True),
        sa.Column("result_set_name", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.Column("operation", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("sources", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("rps_version", sa.Text(), nullable=False),
        sa.Column("code_commit", sa.String(64), nullable=True),
        sa.Column("code_dirty", sa.Boolean(), nullable=True),
        sa.Column("lock_sha256", sa.String(64), nullable=True),
        sa.Column("python_version", sa.Text(), nullable=False),
        sa.Column("environment_verified", sa.Boolean(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("result_materializations")

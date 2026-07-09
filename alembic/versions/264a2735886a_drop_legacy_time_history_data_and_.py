"""drop legacy time_history_data and elements story_id

Removes schema the models no longer define: the TimeHistoryData model was
replaced by TimeSeriesGlobalCache, and Element.story_id was dropped when
elements became story-independent.

Revision ID: 264a2735886a
Revises: a4c8b2e1d9f0
Create Date: 2026-07-10 09:37:30.363447

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "264a2735886a"
down_revision: Union[str, Sequence[str], None] = "a4c8b2e1d9f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_timehist_element", table_name="time_history_data")
    op.drop_index("ix_timehist_case_result", table_name="time_history_data")
    op.drop_table("time_history_data")

    # Batch mode required: SQLite cannot DROP COLUMN on a column that carries
    # an FK constraint (story_id -> stories.id); batch recreates the table,
    # preserving the projects FK and ix_project_element.
    with op.batch_alter_table("elements") as batch_op:
        batch_op.drop_column("story_id")


def downgrade() -> None:
    # FK to stories.id intentionally omitted: SQLite batch mode cannot re-add
    # an unnamed FK constraint, and this app's engines do not enforce FKs.
    with op.batch_alter_table("elements") as batch_op:
        batch_op.add_column(sa.Column("story_id", sa.Integer(), nullable=True))

    op.create_table(
        "time_history_data",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("load_case_id", sa.Integer(), nullable=False),
        sa.Column("element_id", sa.Integer(), nullable=True),
        sa.Column("story_id", sa.Integer(), nullable=True),
        sa.Column("result_type", sa.String(length=50), nullable=False),
        sa.Column("time_step", sa.Float(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("direction", sa.String(length=10), nullable=True),
        sa.ForeignKeyConstraint(["element_id"], ["elements.id"]),
        sa.ForeignKeyConstraint(["load_case_id"], ["load_cases.id"]),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_timehist_case_result",
        "time_history_data",
        ["load_case_id", "result_type"],
        unique=False,
    )
    op.create_index("ix_timehist_element", "time_history_data", ["element_id"], unique=False)

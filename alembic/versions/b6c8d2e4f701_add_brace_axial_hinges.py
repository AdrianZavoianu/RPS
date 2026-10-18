"""add brace axial hinges

Revision ID: b6c8d2e4f701
Revises: e1f4c7a9b203
Create Date: 2026-08-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b6c8d2e4f701"
down_revision: Union[str, Sequence[str], None] = "e1f4c7a9b203"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "brace_axial_hinges",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("element_id", sa.Integer(), nullable=False),
        sa.Column("story_id", sa.Integer(), nullable=False),
        sa.Column("load_case_id", sa.Integer(), nullable=False),
        sa.Column("result_category_id", sa.Integer(), nullable=True),
        sa.Column("frame_unique_name", sa.String(length=100), nullable=True),
        sa.Column("hinge", sa.String(length=100), nullable=True),
        sa.Column("generated_hinge", sa.String(length=100), nullable=True),
        sa.Column("rel_dist", sa.Float(), nullable=True),
        sa.Column("displacement", sa.Float(), nullable=False),
        sa.Column("max_displacement", sa.Float(), nullable=True),
        sa.Column("min_displacement", sa.Float(), nullable=True),
        sa.Column("story_sort_order", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["element_id"], ["elements.id"]),
        sa.ForeignKeyConstraint(["load_case_id"], ["load_cases.id"]),
        sa.ForeignKeyConstraint(["result_category_id"], ["result_categories.id"]),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_bracehinge_category",
        "brace_axial_hinges",
        ["result_category_id"],
        unique=False,
    )
    op.create_index(
        "ix_bracehinge_element_story_case",
        "brace_axial_hinges",
        ["element_id", "story_id", "load_case_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_bracehinge_element_story_case", table_name="brace_axial_hinges")
    op.drop_index("ix_bracehinge_category", table_name="brace_axial_hinges")
    op.drop_table("brace_axial_hinges")

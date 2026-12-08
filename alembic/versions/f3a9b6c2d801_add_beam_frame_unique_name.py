"""Retain source frame identifiers on beam hinge results."""

from alembic import op
import sqlalchemy as sa

revision = "f3a9b6c2d801"
down_revision = "b6c8d2e4f701"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("beam_rotations", sa.Column("frame_unique_name", sa.String(100), nullable=True))


def downgrade() -> None:
    op.drop_column("beam_rotations", "frame_unique_name")

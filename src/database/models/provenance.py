"""Import provenance: one append-only row per committed import unit (plan §3, P6)."""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text

from ..base import Base


class ResultMaterialization(Base):
    """What one committed import wrote into a result set, from which files, by which code.

    `result_set_created_at` ties the row to the set it was written for: an id reused by a
    later set (SQLite may reuse a deleted id) has another `created_at`, so the event is
    reported as orphaned rather than as that set's history. `scope` and `sources` hold JSON.
    Code identity fields come from `utils.provenance`; None means not known.
    """

    __tablename__ = "result_materializations"

    id = Column(Integer, primary_key=True)
    result_set_id = Column(Integer, ForeignKey("result_sets.id"), nullable=False)
    result_set_created_at = Column(DateTime, nullable=True)
    result_set_name = Column(Text, nullable=False)
    recorded_at = Column(DateTime, nullable=False)
    operation = Column(Text, nullable=False)
    scope = Column(Text, nullable=False)
    sources = Column(Text, nullable=False)
    outcome = Column(Text, nullable=False)
    rps_version = Column(Text, nullable=False)
    code_commit = Column(String(64), nullable=True)
    code_dirty = Column(Boolean, nullable=True)
    lock_sha256 = Column(String(64), nullable=True)
    python_version = Column(Text, nullable=False)
    environment_verified = Column(Boolean, nullable=True)

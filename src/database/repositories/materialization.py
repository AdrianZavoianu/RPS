"""Import provenance events (`result_materializations`): record, read and delete.

Each import writes its event in the transaction that commits its data, so a failed event
write rolls the data back and a rolled-back import leaves no event (docs/PLAN-portable-data.md
P6). Deleting a result set deletes its events in the same transaction; renaming keeps them.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Iterable, List, Mapping

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from utils.provenance import code_identity

from ..models import ResultMaterialization, ResultSet

TABLE = ResultMaterialization.__tablename__
OPERATIONS = frozenset(
    {
        "nltha_import",
        "time_history_import",
        "pushover_curve_import",
        "pushover_global_import",
        "pushover_element_import",
        "pushover_joint_import",
        "package_restore",
    }
)
OUTCOMES = frozenset({"complete", "partial"})


class ProvenanceUnavailable(RuntimeError):
    """The project database has no provenance table and this session may not add it."""


class MaterializationRepository:
    def __init__(self, session: Session):
        self.session = session

    def _has_table(self) -> bool:
        return inspect(self.session.connection()).has_table(TABLE)

    def record(
        self,
        *,
        result_set: ResultSet,
        operation: str,
        scope: Mapping,
        sources: Iterable[Mapping],
        outcome: str,
    ) -> ResultMaterialization:
        """Add the event of an import that is about to commit into `result_set`."""
        if operation not in OPERATIONS:
            raise ValueError(f"Unknown import operation {operation!r}")
        if outcome not in OUTCOMES:
            raise ValueError(f"Unknown import outcome {outcome!r}")
        if not self._has_table():
            # Only an existing-only (SAS) session skips create_all on open.
            raise ProvenanceUnavailable(
                "This project database predates import provenance and this session may not "
                "add tables. Open the project once in standalone RPS, then import again."
            )
        self.session.flush()  # the set's id and created_at exist from here
        identity = code_identity()
        event = ResultMaterialization(
            result_set_id=result_set.id,
            result_set_created_at=result_set.created_at,
            result_set_name=result_set.name,
            recorded_at=datetime.now(timezone.utc).replace(tzinfo=None),
            operation=operation,
            scope=json.dumps(scope, sort_keys=True, ensure_ascii=False),
            sources=json.dumps(list(sources), sort_keys=True, ensure_ascii=False),
            outcome=outcome,
            rps_version=identity.rps_version,
            code_commit=identity.code_commit,
            code_dirty=identity.code_dirty,
            lock_sha256=identity.lock_sha256,
            python_version=identity.python_version,
            environment_verified=identity.environment_verified,
        )
        self.session.add(event)
        self.session.flush()
        return event

    def for_result_set(self, result_set_id: int) -> List[ResultMaterialization]:
        """Events written under this id, oldest first; none when the table does not exist."""
        if not self._has_table():
            return []
        return (
            self.session.query(ResultMaterialization)
            .filter(ResultMaterialization.result_set_id == result_set_id)
            .order_by(ResultMaterialization.id)
            .all()
        )

    def delete_for_result_set(self, result_set_id: int) -> None:
        if self._has_table():
            self.session.query(ResultMaterialization).filter(
                ResultMaterialization.result_set_id == result_set_id
            ).delete(synchronize_session=False)

"""Data deletion helpers for removing specific load cases from the database."""

import logging
from typing import Dict, Iterable, List, Optional, Set

from sqlalchemy import delete
from sqlalchemy.orm import Session

from .import_tasks import DEFAULT_IMPORT_TASKS

logger = logging.getLogger(__name__)


class LoadCaseDataDeleter:
    """Deletes result data rows for specific load cases from all result tables."""

    @staticmethod
    def delete_load_case_data(
        session: Session,
        project_id: int,
        result_set_id: int,
        result_category_id: int,
        load_case_ids: List[int],
        task_labels: Optional[Iterable[str]] = None,
    ) -> Dict[str, int]:
        """Delete all result rows for the given load case IDs.

        The caller owns the transaction: nothing is committed or rolled back here.
        If task_labels is provided, deletion is scoped to those import result
        types only (for example, Story Drifts without Story Forces).

        Returns: dict mapping table_name to rows_deleted
        """
        if not load_case_ids:
            return {}

        stats = {}
        requested_tasks: Optional[Set[str]] = set(task_labels) if task_labels else None

        def task_requested(task_label: str) -> bool:
            return requested_tasks is None or task_label in requested_tasks

        for task in DEFAULT_IMPORT_TASKS:
            model_class = task.table
            if model_class is None or not task_requested(task.label):
                continue
            if "result_set_id" in model_class.__table__.c:
                # Joint and foundation tables are keyed by project and result set
                condition = (model_class.project_id == project_id) & (
                    model_class.result_set_id == result_set_id
                )
            else:
                condition = model_class.result_category_id == result_category_id
            stmt = delete(model_class).where(condition, model_class.load_case_id.in_(load_case_ids))
            stats[model_class.__name__] = session.execute(stmt).rowcount

        logger.info(
            f"Deleted existing data for {len(load_case_ids)} load cases "
            f"({', '.join(sorted(requested_tasks)) if requested_tasks else 'all result types'}): "
            f"{', '.join(f'{k}={v}' for k, v in stats.items() if v > 0)}"
        )

        return stats

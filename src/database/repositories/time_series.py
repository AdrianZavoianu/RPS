"""Time-series cache queries."""

from __future__ import annotations

from typing import List

from sqlalchemy.orm import Session

from database.models import TimeSeriesGlobalCache


class TimeSeriesRepository:
    """Repository for querying time series data."""

    def __init__(self, session: Session):
        self.session = session

    def get_available_load_cases_by_result_set(
        self,
        project_id: int,
        result_set_ids: List[int],
    ) -> dict[int, List[str]]:
        """Get available load cases grouped by result set ID."""
        if not result_set_ids:
            return {}

        rows = (
            self.session.query(
                TimeSeriesGlobalCache.result_set_id,
                TimeSeriesGlobalCache.load_case_name,
            )
            .filter(
                TimeSeriesGlobalCache.project_id == project_id,
                TimeSeriesGlobalCache.result_set_id.in_(result_set_ids),
            )
            .distinct()
            .all()
        )

        result: dict[int, List[str]] = {rs_id: [] for rs_id in result_set_ids}
        for rs_id, load_case_name in rows:
            result.setdefault(rs_id, []).append(load_case_name)
        return result

    def get_available_result_types(
        self,
        project_id: int,
        result_set_id: int,
        load_case_name: str,
    ) -> List[str]:
        """Get all available result types for a load case."""
        result = (
            self.session.query(TimeSeriesGlobalCache.result_type)
            .filter_by(
                project_id=project_id,
                result_set_id=result_set_id,
                load_case_name=load_case_name,
            )
            .distinct()
            .all()
        )

        return [r[0] for r in result]

    def get_time_series(
        self,
        project_id: int,
        result_set_id: int,
        load_case_name: str,
        result_type: str,
        direction: str,
    ) -> List[TimeSeriesGlobalCache]:
        """Get time series data for all stories.

        Returns entries sorted by story_sort_order descending (lowest floor first).
        In ETABS exports, stories appear top-to-bottom, so sort_order=0 is Roof.
        Descending order gives us Ground (highest sort_order) first for plotting.
        """
        return (
            self.session.query(TimeSeriesGlobalCache)
            .filter_by(
                project_id=project_id,
                result_set_id=result_set_id,
                load_case_name=load_case_name,
                result_type=result_type,
                direction=direction,
            )
            .order_by(TimeSeriesGlobalCache.story_sort_order.desc())
            .all()
        )

    def has_time_series(self, project_id: int, result_set_id: int) -> bool:
        """Check if a result set has any time series data."""
        return (
            self.session.query(TimeSeriesGlobalCache)
            .filter_by(
                project_id=project_id,
                result_set_id=result_set_id,
            )
            .first()
            is not None
        )

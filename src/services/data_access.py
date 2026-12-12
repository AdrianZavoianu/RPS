"""Data access service facade for UI layer.

This service provides a clean interface between the UI and data layers,
preventing direct repository access from GUI code.

Architecture:
    GUI Layer → DataAccessService → Repositories → Database

Benefits:
    - Single point of data access for UI
    - Easier testing (mock the service, not 10+ repos)
    - Consistent session management
    - Clear API boundaries

Usage:
    # In GUI code
    data_service = DataAccessService(context.session_factory)

    # Instead of: comparison_repo = ComparisonSetRepository(session)
    comparison_sets = data_service.get_comparison_sets(project_id)
"""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, List, Optional, TYPE_CHECKING

from sqlalchemy.orm import Session

if TYPE_CHECKING:
    from database.models import (
        ComparisonSet,
        Element,
        PushoverCase,
        PushoverCurvePoint,
        ResultSet,
        Story,
    )

logger = logging.getLogger(__name__)


# =============================================================================
# Data Transfer Objects (DTOs)
# =============================================================================


@dataclass(frozen=True)
class AvailableResultTypes:
    """Distinct cache result types held by some result sets, in the order the database gives."""

    global_types: List[str]  # base names: "Drifts", "Forces", ...
    element_types: List[str]  # full keys: "WallShears_V2", "BeamRotations_R3Plastic", ...
    joint_types: List[str]  # full keys: "SoilPressures_Min", "JointDrifts_X", ...


@dataclass(frozen=True)
class ImportEventInfo:
    """One committed import into a result set, as recorded (None: not known)."""

    recorded_at: datetime
    operation: str
    outcome: str
    result_set_name: str  # the set's name when the import ran
    scope: dict
    sources: List[dict]
    rps_version: str
    code_commit: Optional[str]
    code_dirty: Optional[bool]
    lock_sha256: Optional[str]
    python_version: str
    environment_verified: Optional[bool]
    # False when the event predates its set's creation time being recorded with it
    verified_owner: bool = True

    @property
    def code_key(self) -> tuple:
        return (self.rps_version, self.code_commit, self.code_dirty, self.lock_sha256)


@dataclass(frozen=True)
class ResultSetHistory:
    """The import history of one result set.

    `events` empty means not recorded: the results came from imports before provenance
    existed (older RPS), and nothing about them is known. `orphaned` counts events written
    under this id for an earlier, deleted set; they are not this set's history.
    """

    events: List[ImportEventInfo] = field(default_factory=list)
    orphaned: int = 0

    @property
    def mixed_code(self) -> bool:
        return len({event.code_key for event in self.events}) > 1


@dataclass
class ResultSetInfo:
    """Lightweight result set information for UI."""

    id: int
    name: str
    description: Optional[str] = None
    analysis_type: Optional[str] = None
    created_at: Optional[datetime] = None

    @classmethod
    def from_model(cls, model: "ResultSet") -> "ResultSetInfo":
        return cls(
            id=model.id,
            name=model.name,
            description=getattr(model, "description", None),
            analysis_type=getattr(model, "analysis_type", None),
            created_at=getattr(model, "created_at", None),
        )


@dataclass
class ComparisonSetInfo:
    """Lightweight comparison set information for UI."""

    id: int
    name: str
    result_set_ids: List[int]
    result_types: List[str]
    description: Optional[str] = None
    created_at: Optional[datetime] = None

    @classmethod
    def from_model(cls, model: "ComparisonSet") -> "ComparisonSetInfo":
        result_set_ids = list(getattr(model, "result_set_ids", []) or [])
        if not result_set_ids and getattr(model, "result_sets", None):
            result_set_ids = [rs.id for rs in model.result_sets]
        return cls(
            id=model.id,
            name=model.name,
            result_set_ids=result_set_ids,
            result_types=list(getattr(model, "result_types", []) or []),
            description=getattr(model, "description", None),
            created_at=getattr(model, "created_at", None),
        )


@dataclass
class PushoverCaseInfo:
    """Lightweight pushover case information for UI."""

    id: int
    name: str
    direction: Optional[str] = None
    result_set_id: Optional[int] = None

    @classmethod
    def from_model(cls, model: "PushoverCase") -> "PushoverCaseInfo":
        return cls(
            id=model.id,
            name=model.name,
            direction=getattr(model, "direction", None),
            result_set_id=getattr(model, "result_set_id", None),
        )


@dataclass
class PushoverCurvePointInfo:
    """Lightweight pushover curve point for export/display."""

    step_number: int
    base_shear: float
    displacement: float

    @classmethod
    def from_model(cls, model: "PushoverCurvePoint") -> "PushoverCurvePointInfo":
        return cls(
            step_number=model.step_number,
            base_shear=model.base_shear,
            displacement=model.displacement,
        )


@dataclass
class ElementInfo:
    """Lightweight element information for UI."""

    id: int
    name: str
    element_type: str

    @classmethod
    def from_model(cls, model: "Element") -> "ElementInfo":
        return cls(
            id=model.id,
            name=model.name,
            element_type=model.element_type,
        )


@dataclass
class StoryInfo:
    """Lightweight story information for UI."""

    id: int
    name: str
    sort_order: int

    @classmethod
    def from_model(cls, model: "Story") -> "StoryInfo":
        return cls(
            id=model.id,
            name=model.name,
            sort_order=getattr(model, "sort_order", 0),
        )


# =============================================================================
# Data Access Service
# =============================================================================


class DataAccessService:
    """Facade for all data access operations used by GUI layer.

    This service provides a clean interface to the data layer, preventing
    direct repository access from GUI code. All operations use short-lived
    sessions for thread safety.

    Args:
        session_factory: Callable that returns a new SQLAlchemy session
    """

    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    @contextmanager
    def _session_scope(self):
        """Provide a transactional scope around a series of operations.

        Automatically closes the session when done.
        """
        session = self._session_factory()
        try:
            yield session
        finally:
            session.close()

    # =========================================================================
    # Result Sets
    # =========================================================================

    def get_result_sets(self, project_id: int) -> List[ResultSetInfo]:
        """Get all result sets for a project.

        Args:
            project_id: Project ID

        Returns:
            List of ResultSetInfo DTOs
        """
        from database.repositories import ResultSetRepository

        with self._session_scope() as session:
            repo = ResultSetRepository(session)
            result_sets = repo.get_by_project(project_id)
            return [ResultSetInfo.from_model(rs) for rs in result_sets]

    def get_result_set_by_id(self, result_set_id: int) -> Optional[ResultSetInfo]:
        """Get a result set by ID.

        Args:
            result_set_id: Result set ID

        Returns:
            ResultSetInfo or None if not found
        """
        from database.repositories import ResultSetRepository

        with self._session_scope() as session:
            repo = ResultSetRepository(session)
            rs = repo.get_by_id(result_set_id)
            return ResultSetInfo.from_model(rs) if rs else None

    def get_result_set_names(self, result_set_ids: List[int]) -> Dict[int, str]:
        """Get names for multiple result sets.

        Args:
            result_set_ids: List of result set IDs

        Returns:
            Dict mapping ID to name
        """
        from database.repositories import ResultSetRepository

        with self._session_scope() as session:
            repo = ResultSetRepository(session)
            names: Dict[int, str] = {}
            for rs in repo.get_by_ids(result_set_ids):
                names[rs.id] = rs.name
            return names

    def rename_result_set(self, result_set_id: int, new_name: str) -> ResultSetInfo:
        """Rename a result set.

        Args:
            result_set_id: Result set ID
            new_name: New name

        Returns:
            Updated ResultSetInfo DTO
        """
        from database.repositories import ResultSetRepository

        with self._session_scope() as session:
            repo = ResultSetRepository(session)
            rs = repo.rename(result_set_id, new_name)
            return ResultSetInfo.from_model(rs)

    def get_comparison_sets_using_result_set(self, result_set_id: int) -> List[ComparisonSetInfo]:
        """Find all comparison sets that include the given result set ID.

        Args:
            result_set_id: Result set ID

        Returns:
            List of ComparisonSetInfo DTOs referencing this result set
        """
        from database.repositories import ResultSetRepository, ComparisonSetRepository

        with self._session_scope() as session:
            rs_repo = ResultSetRepository(session)
            rs = rs_repo.get_by_id(result_set_id)
            if not rs:
                return []
            cs_repo = ComparisonSetRepository(session)
            all_cs = cs_repo.get_by_project(rs.project_id)
            matching = [
                ComparisonSetInfo.from_model(cs)
                for cs in all_cs
                if cs.result_set_ids and result_set_id in cs.result_set_ids
            ]
            return matching

    def delete_result_set(self, result_set_id: int) -> bool:
        """Delete a result set and all associated data.

        Args:
            result_set_id: Result set ID

        Returns:
            True if deleted successfully
        """
        from database.repositories import ResultSetRepository

        with self._session_scope() as session:
            repo = ResultSetRepository(session)
            return repo.delete(result_set_id)

    def get_result_set_history(self, result_set_id: int) -> ResultSetHistory:
        """The recorded imports of a result set, read-only (docs/PLAN-portable-data.md P6)."""
        from database.models import ResultSet
        from database.repositories import MaterializationRepository

        with self._session_scope() as session:
            result_set = session.get(ResultSet, result_set_id)
            if result_set is None:
                raise ValueError(f"Result set {result_set_id} not found")
            events, orphaned = [], 0
            for row in MaterializationRepository(session).for_result_set(result_set_id):
                owner_known = row.result_set_created_at is not None
                if owner_known and row.result_set_created_at != result_set.created_at:
                    orphaned += 1
                    continue
                events.append(
                    ImportEventInfo(
                        recorded_at=row.recorded_at,
                        operation=row.operation,
                        outcome=row.outcome,
                        result_set_name=row.result_set_name,
                        scope=json.loads(row.scope),
                        sources=json.loads(row.sources),
                        rps_version=row.rps_version,
                        code_commit=row.code_commit,
                        code_dirty=row.code_dirty,
                        lock_sha256=row.lock_sha256,
                        python_version=row.python_version,
                        environment_verified=row.environment_verified,
                        verified_owner=owner_known,
                    )
                )
            return ResultSetHistory(events, orphaned)

    # =========================================================================
    # Projects
    # =========================================================================

    # =========================================================================
    # Comparison Sets
    # =========================================================================

    def get_comparison_sets(self, project_id: int) -> List[ComparisonSetInfo]:
        """Get all comparison sets for a project.

        Args:
            project_id: Project ID

        Returns:
            List of ComparisonSetInfo DTOs
        """
        from database.repositories import ComparisonSetRepository

        with self._session_scope() as session:
            repo = ComparisonSetRepository(session)
            comparison_sets = repo.get_by_project(project_id)
            return [ComparisonSetInfo.from_model(cs) for cs in comparison_sets]

    def get_comparison_set_by_id(self, comparison_set_id: int) -> Optional[ComparisonSetInfo]:
        """Get a comparison set by ID.

        Args:
            comparison_set_id: Comparison set ID

        Returns:
            ComparisonSetInfo or None if not found
        """
        from database.repositories import ComparisonSetRepository

        with self._session_scope() as session:
            repo = ComparisonSetRepository(session)
            cs = repo.get_by_id(comparison_set_id)
            return ComparisonSetInfo.from_model(cs) if cs else None

    def check_comparison_set_duplicate(self, project_id: int, name: str) -> bool:
        """Check if a comparison set name already exists.

        Args:
            project_id: Project ID
            name: Comparison set name to check

        Returns:
            True if duplicate exists
        """
        from database.repositories import ComparisonSetRepository

        with self._session_scope() as session:
            repo = ComparisonSetRepository(session)
            return repo.check_duplicate(project_id, name)

    def create_comparison_set(
        self,
        project_id: int,
        name: str,
        result_set_ids: List[int],
        result_types: List[str],
        description: Optional[str] = None,
    ) -> ComparisonSetInfo:
        """Create a comparison set and return DTO."""
        from database.repositories import ComparisonSetRepository

        with self._session_scope() as session:
            repo = ComparisonSetRepository(session)
            comparison_set = repo.create(
                project_id=project_id,
                name=name,
                result_set_ids=result_set_ids,
                result_types=result_types,
                description=description,
            )
            session.commit()
            return ComparisonSetInfo.from_model(comparison_set)

    def update_comparison_set(
        self,
        comparison_set_id: int,
        name: str,
        result_set_ids: List[int],
        result_types: List[str],
        description: Optional[str] = None,
    ) -> ComparisonSetInfo:
        """Update an existing comparison set."""
        from database.repositories import ComparisonSetRepository

        with self._session_scope() as session:
            repo = ComparisonSetRepository(session)
            cs = repo.update(
                comparison_set_id=comparison_set_id,
                name=name,
                result_set_ids=result_set_ids,
                result_types=result_types,
                description=description,
            )
            return ComparisonSetInfo.from_model(cs)

    def rename_comparison_set(self, comparison_set_id: int, new_name: str) -> ComparisonSetInfo:
        """Rename a comparison set."""
        from database.repositories import ComparisonSetRepository

        with self._session_scope() as session:
            repo = ComparisonSetRepository(session)
            cs = repo.rename(comparison_set_id, new_name)
            return ComparisonSetInfo.from_model(cs)

    def delete_comparison_set(self, comparison_set_id: int) -> bool:
        """Delete a comparison set.

        Args:
            comparison_set_id: Comparison set ID

        Returns:
            True if deleted successfully
        """
        from database.repositories import ComparisonSetRepository

        with self._session_scope() as session:
            repo = ComparisonSetRepository(session)
            return repo.delete(comparison_set_id)

    # =========================================================================
    # Pushover Cases
    # =========================================================================

    def get_pushover_cases(self, result_set_id: int) -> List[PushoverCaseInfo]:
        """Get all pushover cases for a result set.

        Args:
            result_set_id: Result set ID

        Returns:
            List of PushoverCaseInfo DTOs
        """
        from database.repositories import PushoverCaseRepository

        with self._session_scope() as session:
            repo = PushoverCaseRepository(session)
            cases = repo.get_by_result_set(result_set_id)
            return [PushoverCaseInfo.from_model(c) for c in cases]

    def get_pushover_case_by_name(
        self,
        project_id: int,
        result_set_id: int,
        name: str,
    ) -> Optional[PushoverCaseInfo]:
        """Get a pushover case by name within a result set.

        Args:
            project_id: Project ID
            result_set_id: Result set ID
            name: Case name

        Returns:
            PushoverCaseInfo or None if not found
        """
        from database.repositories import PushoverCaseRepository

        with self._session_scope() as session:
            repo = PushoverCaseRepository(session)
            case = repo.get_by_name(project_id, result_set_id, name)
            return PushoverCaseInfo.from_model(case) if case else None

    def get_pushover_cases_by_result_sets(
        self, result_set_ids: List[int]
    ) -> Dict[int, List[PushoverCaseInfo]]:
        """Get pushover cases for multiple result sets.

        Args:
            result_set_ids: List of result set IDs

        Returns:
            Dict mapping result_set_id to list of PushoverCaseInfo
        """
        from database.repositories import PushoverCaseRepository

        with self._session_scope() as session:
            repo = PushoverCaseRepository(session)
            result: Dict[int, List[PushoverCaseInfo]] = {rs_id: [] for rs_id in result_set_ids}
            for case in repo.get_by_result_sets(result_set_ids):
                result.setdefault(case.result_set_id, []).append(PushoverCaseInfo.from_model(case))
            return result

    def get_pushover_curve_data(self, pushover_case_id: int) -> List["PushoverCurvePointInfo"]:
        """Get curve data points for a pushover case.

        Args:
            pushover_case_id: Pushover case ID

        Returns:
            List of PushoverCurvePointInfo DTOs ordered by step number
        """
        from database.repositories import PushoverCaseRepository

        with self._session_scope() as session:
            repo = PushoverCaseRepository(session)
            points = repo.get_curve_data(pushover_case_id)
            return [PushoverCurvePointInfo.from_model(pt) for pt in points]

    # =========================================================================
    # Elements
    # =========================================================================

    def get_element_by_id(self, element_id: int) -> Optional[ElementInfo]:
        """Get an element by ID.

        Args:
            element_id: Element ID

        Returns:
            ElementInfo or None if not found
        """
        from database.repositories import ElementRepository

        with self._session_scope() as session:
            repo = ElementRepository(session)
            element = repo.get_by_id(element_id)
            return ElementInfo.from_model(element) if element else None

    def get_elements(self, project_id: int) -> List[ElementInfo]:
        """Get all elements for a project."""
        from database.repositories import ElementRepository

        with self._session_scope() as session:
            repo = ElementRepository(session)
            elements = repo.get_by_project(project_id)
            return [ElementInfo.from_model(e) for e in elements]

    # =========================================================================
    # Stories
    # =========================================================================

    def get_stories(self, project_id: int) -> List[StoryInfo]:
        """Get all stories for a project.

        Args:
            project_id: Project ID

        Returns:
            List of StoryInfo DTOs ordered by sort_order
        """
        from database.repositories import StoryRepository

        with self._session_scope() as session:
            repo = StoryRepository(session)
            stories = repo.get_by_project(project_id)
            return [StoryInfo.from_model(s) for s in stories]

    # =========================================================================
    # Load Cases
    # =========================================================================

    # =========================================================================
    # Time Series
    # =========================================================================

    def get_time_series_load_cases(
        self, project_id: int, result_set_ids: List[int]
    ) -> Dict[int, List[str]]:
        """Get time series load case names for multiple result sets.

        Args:
            project_id: Project ID
            result_set_ids: List of result set IDs

        Returns:
            Dict mapping result_set_id to list of load case names
        """
        from database.repositories import TimeSeriesRepository

        with self._session_scope() as session:
            repo = TimeSeriesRepository(session)
            return repo.get_available_load_cases_by_result_set(project_id, result_set_ids)

    def get_time_series_entries(
        self,
        project_id: int,
        result_set_id: int,
        load_case_name: str,
        result_type: str,
        direction: str,
    ) -> List[object]:
        """Get raw time series entries for plotting (short-lived session)."""
        from database.repositories import TimeSeriesRepository

        with self._session_scope() as session:
            repo = TimeSeriesRepository(session)
            return repo.get_time_series(
                project_id=project_id,
                result_set_id=result_set_id,
                load_case_name=load_case_name,
                result_type=result_type,
                direction=direction,
            )

    # =========================================================================
    # Projects (Catalog)
    # =========================================================================

    # =========================================================================
    # Cache Type Discovery (for export dialogs, comparison dialogs, etc.)
    # =========================================================================

    def get_global_load_cases(self, project_id: int, result_set_id: int) -> List[str]:
        """Load case keys (``{case}_{direction}``) of the set's global results cache."""
        from database.repositories import CacheRepository

        with self._session_scope() as session:
            return CacheRepository(session).get_distinct_load_cases(project_id, result_set_id)

    def get_available_types(self, result_set_ids: List[int]) -> AvailableResultTypes:
        """The global, element and joint cache result types any of the result sets holds."""
        from database.models import ElementResultsCache, GlobalResultsCache, JointResultsCache

        with self._session_scope() as session:

            def distinct(model) -> List[str]:
                rows = (
                    session.query(model.result_type)
                    .filter(model.result_set_id.in_(result_set_ids))
                    .distinct()
                )
                return [result_type for (result_type,) in rows]

            return AvailableResultTypes(
                global_types=distinct(GlobalResultsCache),
                element_types=distinct(ElementResultsCache),
                joint_types=distinct(JointResultsCache),
            )

    def has_time_series(self, result_set_id: int) -> bool:
        """Check if a result set has time series data.

        Args:
            result_set_id: Result set ID

        Returns:
            True if time series data exists
        """
        from database.models import TimeSeriesGlobalCache

        with self._session_scope() as session:
            exists = (
                session.query(TimeSeriesGlobalCache.id)
                .filter(TimeSeriesGlobalCache.result_set_id == result_set_id)
                .first()
            )
            return exists is not None

    def get_pushover_result_sets(self, project_id: int) -> List[ResultSetInfo]:
        """Get all pushover-type result sets for a project.

        Args:
            project_id: Project ID

        Returns:
            List of ResultSetInfo DTOs for pushover analysis
        """
        from database.models import ResultSet

        with self._session_scope() as session:
            result_sets = (
                session.query(ResultSet)
                .filter(ResultSet.project_id == project_id, ResultSet.analysis_type == "Pushover")
                .all()
            )
            return [ResultSetInfo.from_model(rs) for rs in result_sets]

    def get_global_cache_with_matrix(self, result_set_id: int) -> List[tuple]:
        """Get global cache entries with result matrices for report building.

        Args:
            result_set_id: Result set ID

        Returns:
            List of (result_type, results_matrix) tuples
        """
        from database.models import GlobalResultsCache

        with self._session_scope() as session:
            results = (
                session.query(GlobalResultsCache.result_type, GlobalResultsCache.results_matrix)
                .filter(GlobalResultsCache.result_set_id == result_set_id)
                .all()
            )
            return list(results)

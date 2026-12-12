"""Result set repositories for ResultSet and ComparisonSet operations."""

from typing import Iterable, List, Optional
from sqlalchemy import and_

from ..models import ResultSet, ComparisonSet
from .base import BaseRepository


class ResultSetRepository(BaseRepository[ResultSet]):
    """Repository for ResultSet operations."""

    model = ResultSet

    def create(
        self,
        project_id: int,
        name: str,
        description: Optional[str] = None,
    ) -> ResultSet:
        result_set = super().create(
            project_id=project_id,
            name=name,
            description=description,
        )
        return result_set

    def get_or_create(self, project_id: int, name: str) -> ResultSet:
        result_set = (
            self.session.query(ResultSet)
            .filter(and_(ResultSet.project_id == project_id, ResultSet.name == name))
            .first()
        )
        if not result_set:
            result_set = self.create(project_id, name)
        return result_set

    def check_duplicate(self, project_id: int, name: str) -> bool:
        return (
            self.session.query(ResultSet)
            .filter(and_(ResultSet.project_id == project_id, ResultSet.name == name))
            .first()
        ) is not None

    def get_by_project(self, project_id: int) -> List[ResultSet]:
        """Get all result sets for a project."""
        return (
            self.session.query(ResultSet)
            .filter(ResultSet.project_id == project_id)
            .order_by(ResultSet.name)
            .all()
        )

    def get_by_ids(self, result_set_ids: Iterable[int]) -> List[ResultSet]:
        """Get result sets by ID in a single query."""
        ids = list(result_set_ids)
        if not ids:
            return []
        return self.session.query(ResultSet).filter(ResultSet.id.in_(ids)).all()

    def rename(self, result_set_id: int, new_name: str) -> ResultSet:
        """Rename a result set.

        Raises:
            ValueError: If new_name is empty, result set not found, or name already exists in project.
        """
        stripped = new_name.strip()
        if not stripped:
            raise ValueError("Result set name cannot be empty.")

        result_set = self.get_by_id(result_set_id)
        if not result_set:
            raise ValueError(f"Result set with ID {result_set_id} not found.")

        if result_set.name == stripped:
            return result_set

        duplicate = (
            self.session.query(ResultSet)
            .filter(
                and_(
                    ResultSet.project_id == result_set.project_id,
                    ResultSet.name == stripped,
                    ResultSet.id != result_set_id,
                )
            )
            .first()
        )
        if duplicate:
            raise ValueError(f"A result set named '{stripped}' already exists.")

        result_set.name = stripped
        self.session.commit()
        self.session.refresh(result_set)
        return result_set

    def delete(self, result_set_id: int) -> bool:
        """Delete a result set and all its associated data.

        Also cleans up references in comparison sets: removes the deleted ID,
        and deletes any comparison sets that have fewer than 2 result sets remaining.
        """
        result_set = self.get_by_id(result_set_id)
        if not result_set:
            return False

        project_id = result_set.project_id

        # Delete dependent cache tables that reference result_set_id
        from ..models import (
            AbsoluteMaxMinDrift,
            ElementResultsCache,
            JointResultsCache,
            TimeSeriesGlobalCache,
            SoilPressure,
            VerticalDisplacement,
            JointDrift,
            JointAcceleration,
            JointDisplacement,
            PushoverCase,
        )

        self.session.query(AbsoluteMaxMinDrift).filter(
            AbsoluteMaxMinDrift.result_set_id == result_set_id
        ).delete(synchronize_session=False)

        self.session.query(ElementResultsCache).filter(
            ElementResultsCache.result_set_id == result_set_id
        ).delete(synchronize_session=False)

        self.session.query(JointResultsCache).filter(
            JointResultsCache.result_set_id == result_set_id
        ).delete(synchronize_session=False)

        self.session.query(TimeSeriesGlobalCache).filter(
            TimeSeriesGlobalCache.result_set_id == result_set_id
        ).delete(synchronize_session=False)

        # Delete joint results
        self.session.query(SoilPressure).filter(SoilPressure.result_set_id == result_set_id).delete(
            synchronize_session=False
        )

        self.session.query(VerticalDisplacement).filter(
            VerticalDisplacement.result_set_id == result_set_id
        ).delete(synchronize_session=False)

        self.session.query(JointDrift).filter(JointDrift.result_set_id == result_set_id).delete(
            synchronize_session=False
        )

        self.session.query(JointAcceleration).filter(
            JointAcceleration.result_set_id == result_set_id
        ).delete(synchronize_session=False)

        self.session.query(JointDisplacement).filter(
            JointDisplacement.result_set_id == result_set_id
        ).delete(synchronize_session=False)

        # Delete pushover cases (PushoverCase cascade deletes PushoverCurvePoint)
        pushover_cases = (
            self.session.query(PushoverCase)
            .filter(PushoverCase.result_set_id == result_set_id)
            .all()
        )
        for pc in pushover_cases:
            self.session.delete(pc)

        # Its import history goes with it (a later set may reuse the id)
        from .materialization import MaterializationRepository

        MaterializationRepository(self.session).delete_for_result_set(result_set_id)

        # Update or delete comparison sets referencing this result set
        comparison_sets = (
            self.session.query(ComparisonSet).filter(ComparisonSet.project_id == project_id).all()
        )
        for cs in comparison_sets:
            if cs.result_set_ids and result_set_id in cs.result_set_ids:
                remaining_ids = [rid for rid in cs.result_set_ids if rid != result_set_id]
                if len(remaining_ids) < 2:
                    self.session.delete(cs)
                else:
                    cs.result_set_ids = remaining_ids

        # Delete the result set itself (cascades to ResultCategory and GlobalResultsCache)
        super().delete(result_set)
        return True


class ComparisonSetRepository(BaseRepository[ComparisonSet]):
    """Repository for ComparisonSet operations."""

    model = ComparisonSet

    def create(
        self,
        project_id: int,
        name: str,
        result_set_ids: List[int],
        result_types: List[str],
        description: Optional[str] = None,
    ) -> ComparisonSet:
        """Create a new comparison set."""
        comparison_set = super().create(
            project_id=project_id,
            name=name,
            result_set_ids=result_set_ids,
            result_types=result_types,
            description=description,
        )
        return comparison_set

    def get_by_project(self, project_id: int) -> List[ComparisonSet]:
        """Get all comparison sets for a project."""
        return (
            self.session.query(ComparisonSet)
            .filter(ComparisonSet.project_id == project_id)
            .order_by(ComparisonSet.name)
            .all()
        )

    def check_duplicate(self, project_id: int, name: str) -> bool:
        """Check if a comparison set with this name already exists."""
        return (
            self.session.query(ComparisonSet)
            .filter(and_(ComparisonSet.project_id == project_id, ComparisonSet.name == name))
            .first()
        ) is not None

    def update(
        self,
        comparison_set_id: int,
        name: str,
        result_set_ids: List[int],
        result_types: List[str],
        description: Optional[str] = None,
    ) -> ComparisonSet:
        """Update an existing comparison set."""
        stripped = name.strip()
        if not stripped:
            raise ValueError("Comparison set name cannot be empty.")
        if len(result_set_ids) < 2:
            raise ValueError("Comparison set requires at least 2 result sets.")
        if not result_types:
            raise ValueError("Comparison set requires at least 1 result type.")

        cs = self.get_by_id(comparison_set_id)
        if not cs:
            raise ValueError(f"Comparison set with ID {comparison_set_id} not found.")

        duplicate = (
            self.session.query(ComparisonSet)
            .filter(
                and_(
                    ComparisonSet.project_id == cs.project_id,
                    ComparisonSet.name == stripped,
                    ComparisonSet.id != comparison_set_id,
                )
            )
            .first()
        )
        if duplicate:
            raise ValueError(f"A comparison set named '{stripped}' already exists.")

        cs.name = stripped
        cs.result_set_ids = result_set_ids
        cs.result_types = result_types
        cs.description = description
        self.session.commit()
        self.session.refresh(cs)
        return cs

    def rename(self, comparison_set_id: int, new_name: str) -> ComparisonSet:
        """Rename a comparison set."""
        stripped = new_name.strip()
        if not stripped:
            raise ValueError("Comparison set name cannot be empty.")

        cs = self.get_by_id(comparison_set_id)
        if not cs:
            raise ValueError(f"Comparison set with ID {comparison_set_id} not found.")

        if cs.name == stripped:
            return cs

        duplicate = (
            self.session.query(ComparisonSet)
            .filter(
                and_(
                    ComparisonSet.project_id == cs.project_id,
                    ComparisonSet.name == stripped,
                    ComparisonSet.id != comparison_set_id,
                )
            )
            .first()
        )
        if duplicate:
            raise ValueError(f"A comparison set named '{stripped}' already exists.")

        cs.name = stripped
        self.session.commit()
        self.session.refresh(cs)
        return cs

    def delete(self, comparison_set_id: int) -> bool:
        """Delete a comparison set by ID."""
        cs = self.get_by_id(comparison_set_id)
        if cs:
            super().delete(cs)
            return True
        return False

"""Data importer with load case filtering support."""

from __future__ import annotations

from typing import Dict, Optional, List, Callable, Set, TYPE_CHECKING

from sqlalchemy.orm import Session

from .data_importer import DataImporter

if TYPE_CHECKING:
    from .import_preparation import FilePrescanSummary


class SelectiveDataImporter(DataImporter):
    def __init__(
        self,
        file_path: str,
        project_name: str,
        result_set_name: str,
        allowed_load_cases: Set[str],
        analysis_type: Optional[str] = None,
        result_types: Optional[List[str]] = None,
        session_factory: Optional[Callable[[], Session]] = None,
        foundation_joints: Optional[List[str]] = None,
        file_summary: Optional["FilePrescanSummary"] = None,
        generate_cache: bool = True,
        allowed_load_cases_by_task: Optional[Dict[str, Set[str]]] = None,
    ):
        """
        Initialize selective data importer.

        Args:
            file_path: Path to Excel file
            project_name: Name of the project
            result_set_name: Name for this result set
            allowed_load_cases: Set of load case names to import
            analysis_type: Optional analysis type
            result_types: Optional list of result types to filter
            session_factory: Factory function to create database sessions
            foundation_joints: Optional list of joint names from Fou sheet (for vertical displacements)
        """
        super().__init__(
            file_path=file_path,
            project_name=project_name,
            result_set_name=result_set_name,
            analysis_type=analysis_type,
            result_types=result_types,
            session_factory=session_factory,
            file_summary=file_summary,
            generate_cache=generate_cache,
        )
        self.allowed_load_cases = allowed_load_cases
        self.allowed_load_cases_by_task = allowed_load_cases_by_task or {}
        self.foundation_joints = foundation_joints or []

    def _build_global_importer(
        self,
        session: Session,
        project_id: int,
        allowed_load_cases: Optional[Set[str]] = None,
    ):
        from .global_importer import GlobalImporter

        return GlobalImporter(
            session=session,
            parser=self.parser,
            project_id=project_id,
            result_category_id=self.result_category_id,
            allowed_load_cases=allowed_load_cases or self.allowed_load_cases,
        )

    def _build_element_importer(
        self,
        session: Session,
        project_id: int,
        allowed_load_cases: Optional[Set[str]] = None,
    ):
        from .element_importer import ElementImporter

        return ElementImporter(
            session=session,
            parser=self.parser,
            project_id=project_id,
            result_category_id=self.result_category_id,
            allowed_load_cases=allowed_load_cases or self.allowed_load_cases,
        )

    def _build_foundation_importer(self, session: Session, project_id: int, allowed: Set[str]):
        from .foundation_importer import FoundationImporter

        return FoundationImporter(
            session=session,
            parser=self.parser,
            project_id=project_id,
            result_set_id=self.result_set_id,
            allowed_load_cases=allowed,
            foundation_joints=self.foundation_joints,
        )

    def _task_load_cases(self, task_label: str) -> Set[str]:
        if self.allowed_load_cases_by_task:
            return self.allowed_load_cases_by_task.get(task_label, set())
        return self.allowed_load_cases_by_task.get(task_label, self.allowed_load_cases)

    def _sheet_has_allowed_load_cases(
        self, summary_key: str, allowed_load_cases: Optional[Set[str]] = None
    ) -> bool:
        """
        Determine if a sheet contains any allowed load cases based on prescan data.
        """
        allowed = self.allowed_load_cases if allowed_load_cases is None else allowed_load_cases
        if not allowed or not self.file_summary:
            return True

        sheet_cases = self.file_summary.load_cases_by_sheet.get(summary_key)
        if sheet_cases is None:
            return True  # Fallback to parser if sheet wasn't scanned

        return any(lc in allowed for lc in sheet_cases)

    def _import_story_drifts(self, session, project_id: int) -> dict:
        """Import story drifts with load case filtering."""
        stats = {"load_cases": 0, "stories": 0, "drifts": 0}
        allowed = self._task_load_cases("Story Drifts")
        if not allowed or not self._sheet_has_allowed_load_cases("Story Drifts", allowed):
            return stats
        try:
            importer = self._build_global_importer(session, project_id, allowed)
            return importer.import_story_drifts()
        except Exception as e:
            raise ValueError(f"Error importing story drifts: {e}")

    def _import_story_accelerations(self, session, project_id: int) -> dict:
        """Import story accelerations with load case filtering."""
        stats = {"accelerations": 0}
        allowed = self._task_load_cases("Story Accelerations")
        if not allowed or not self._sheet_has_allowed_load_cases(
            "Diaphragm Accelerations", allowed
        ):
            return stats
        try:
            importer = self._build_global_importer(session, project_id, allowed)
            return importer.import_story_accelerations()
        except Exception as e:
            raise ValueError(f"Error importing story accelerations: {e}")

    def _import_story_forces(self, session, project_id: int) -> dict:
        """Import story forces with load case filtering."""
        stats = {"forces": 0}
        allowed = self._task_load_cases("Story Forces")
        if not allowed or not self._sheet_has_allowed_load_cases("Story Forces", allowed):
            return stats
        try:
            importer = self._build_global_importer(session, project_id, allowed)
            return importer.import_story_forces()
        except Exception as e:
            raise ValueError(f"Error importing story forces: {e}")

    def _import_floor_displacements(self, session, project_id: int) -> dict:
        """Import global floor displacements with load case filtering."""
        stats = {"displacements": 0}
        allowed = self._task_load_cases("Floors Displacements")
        if not allowed or not self._sheet_has_allowed_load_cases("Joint Displacements", allowed):
            return stats
        try:
            importer = self._build_global_importer(session, project_id, allowed)
            return importer.import_joint_displacements()
        except Exception as e:
            raise ValueError(f"Error importing floor displacements: {e}")

    def _import_pier_forces(self, session, project_id: int) -> dict:
        """Import pier forces (wall shears) with load case filtering."""
        stats = {"pier_forces": 0, "piers": 0}
        allowed = self._task_load_cases("Pier Forces")
        if not allowed or not self._sheet_has_allowed_load_cases("Pier Forces", allowed):
            return stats
        try:
            importer = self._build_element_importer(session, project_id, allowed)
            return importer.import_pier_forces()
        except Exception as e:
            raise ValueError(f"Error importing pier forces: {e}")

    def _import_column_forces(self, session, project_id: int) -> dict:
        """Import column forces (shears) with load case filtering."""
        stats = {"column_forces": 0, "columns": 0}
        allowed = self._task_load_cases("Column Forces")
        if not allowed or not self._sheet_has_allowed_load_cases(
            "Element Forces - Columns", allowed
        ):
            return stats
        try:
            importer = self._build_element_importer(session, project_id, allowed)
            return importer.import_column_forces()
        except Exception as e:
            raise ValueError(f"Error importing column forces: {e}")

    def _import_column_axials(self, session, project_id: int) -> dict:
        """Import column axial forces with load case filtering (min and max)."""
        stats = {"column_axials": 0}
        allowed = self._task_load_cases("Column Axials")
        if not allowed or not self._sheet_has_allowed_load_cases(
            "Element Forces - Columns", allowed
        ):
            return stats
        try:
            importer = self._build_element_importer(session, project_id, allowed)
            return importer.import_column_axials()
        except Exception as e:
            raise ValueError(f"Error importing column axial forces: {e}")

    def _import_brace_axials(self, session, project_id: int) -> dict:
        """Import brace axial forces with load case filtering (min and max)."""
        stats = {"brace_axials": 0, "braces": 0}
        allowed = self._task_load_cases("Brace Axials")
        if not allowed or not self._sheet_has_allowed_load_cases(
            "Element Forces - Braces", allowed
        ):
            return stats
        try:
            importer = self._build_element_importer(session, project_id, allowed)
            return importer.import_brace_axials()
        except Exception as e:
            raise ValueError(f"Error importing brace axial forces: {e}")

    def _import_column_rotations(self, session, project_id: int) -> dict:
        """Import column rotations with load case filtering."""
        stats = {"column_rotations": 0}
        allowed = self._task_load_cases("Column Rotations")
        if not allowed or not self._sheet_has_allowed_load_cases("Fiber Hinge States", allowed):
            return stats
        try:
            importer = self._build_element_importer(session, project_id, allowed)
            return importer.import_column_rotations()
        except Exception as e:
            raise ValueError(f"Error importing column rotations: {e}")

    def _import_beam_rotations(self, session, project_id: int) -> dict:
        """Import beam rotations with load case filtering."""
        stats = {"beam_rotations": 0, "beams": 0}
        allowed = self._task_load_cases("Beam Rotations")
        if not allowed or not self._sheet_has_allowed_load_cases("Hinge States", allowed):
            return stats
        try:
            importer = self._build_element_importer(session, project_id, allowed)
            return importer.import_beam_rotations()
        except Exception as e:
            raise ValueError(f"Error importing beam rotations: {e}")

    def _import_wall_shear_hinges(self, session, project_id: int) -> dict:
        """Import wall shear-hinge displacements with load case filtering."""
        stats = {"wall_shear_hinges": 0, "walls": 0}
        allowed = self._task_load_cases("Wall Shear Hinges")
        if not allowed or not self._sheet_has_allowed_load_cases("Hinge States", allowed):
            return stats
        try:
            importer = self._build_element_importer(session, project_id, allowed)
            return importer.import_wall_shear_hinges()
        except Exception as e:
            raise ValueError(f"Error importing wall shear hinges: {e}")

    def _import_brace_axial_hinges(self, session, project_id: int) -> dict:
        """Import brace axial-hinge displacements with load case filtering."""
        stats = {"brace_axial_hinges": 0, "braces": 0}
        allowed = self._task_load_cases("Brace Axial Hinges")
        if not allowed or not self._sheet_has_allowed_load_cases("Hinge States", allowed):
            return stats
        try:
            importer = self._build_element_importer(session, project_id, allowed)
            return importer.import_brace_axial_hinges()
        except Exception as e:
            raise ValueError(f"Error importing brace axial hinges: {e}")

    def _import_quad_rotations(self, session, project_id: int) -> dict:
        """Import quad rotations with load case filtering."""
        stats = {"quad_rotations": 0}
        allowed = self._task_load_cases("Quad Rotations")
        if not allowed or not self._sheet_has_allowed_load_cases(
            "Quad Strain Gauge - Rotation", allowed
        ):
            return stats
        try:
            importer = self._build_element_importer(session, project_id, allowed)
            return importer.import_quad_rotations()
        except Exception as e:
            raise ValueError(f"Error importing quad rotations: {e}")

    def _import_soil_pressures(self, session, project_id: int) -> dict:
        """Import soil pressures with load case filtering."""
        allowed = self._task_load_cases("Soil Pressures")
        if not allowed or not self._sheet_has_allowed_load_cases("Soil Pressures", allowed):
            return {"soil_pressures": 0}
        return self._build_foundation_importer(session, project_id, allowed).import_soil_pressures()

    def _import_joint_reactions(self, session, project_id: int) -> dict:
        """Import joint-reaction FZ envelopes with load case filtering."""
        allowed = self._task_load_cases("Joint Reactions")
        if not allowed or not self._sheet_has_allowed_load_cases("Joint Reactions", allowed):
            return {"joint_reactions": 0}
        return self._build_foundation_importer(
            session, project_id, allowed
        ).import_joint_reactions()

    def _import_vertical_displacements(self, session, project_id: int) -> dict:
        """Import once using local Fou joints, shared joints, or auto-detection."""
        allowed = self._task_load_cases("Vertical Displacements")
        if not allowed or not self._sheet_has_allowed_load_cases("Vertical Displacements", allowed):
            return {"vertical_displacements": 0}
        importer = self._build_foundation_importer(session, project_id, allowed)
        return importer.import_vertical_displacements()

    def _import_joint_displacements(self, session, project_id: int) -> dict:
        """Import per-joint displacements with load case filtering."""
        allowed = self._task_load_cases("Joint Displacements")
        if not allowed or not self._sheet_has_allowed_load_cases("Joint Displacements", allowed):
            return {"joint_displacements": 0}
        importer = self._build_foundation_importer(session, project_id, allowed)
        return importer.import_joint_displacements()

    def _import_joint_accelerations(self, session, project_id: int) -> dict:
        """Import joint accelerations with load case filtering."""
        stats = {"joint_accelerations": 0}
        allowed = self._task_load_cases("Joint Accelerations")
        if not allowed:
            return stats

        sheet = next(
            (
                name
                for name in self.parser.JOINT_ACCELERATION_SHEETS
                if self.parser.validate_sheet_exists(name)
            ),
            None,
        )
        if sheet is None or not self._sheet_has_allowed_load_cases(sheet, allowed):
            return stats

        importer = self._build_foundation_importer(session, project_id, allowed)
        return importer.import_joint_accelerations()

    def _import_joint_drifts(self, session, project_id: int) -> dict:
        """Import joint drifts with load case filtering."""
        allowed = self._task_load_cases("Joint Drifts")
        if not allowed or not self._sheet_has_allowed_load_cases("Joint Drifts", allowed):
            return {"joint_drifts": 0}
        return self._build_foundation_importer(session, project_id, allowed).import_joint_drifts()

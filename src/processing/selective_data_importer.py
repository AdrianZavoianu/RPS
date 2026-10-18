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
        from database.models import SoilPressure
        from database.repositories import ResultCategoryRepository
        from .import_context import ResultImportHelper
        from .import_filtering import filter_cases_and_dataframe

        stats = {"soil_pressures": 0}
        allowed = self._task_load_cases("Soil Pressures")
        if not allowed or not self._sheet_has_allowed_load_cases("Soil Pressures", allowed):
            return stats

        try:
            df, load_cases, _unique_elements = self.parser.get_soil_pressures()
            filtered_load_cases, df = filter_cases_and_dataframe(
                df,
                load_cases,
                allowed,
                column="Output Case",
            )
            if df is None or df.empty or not filtered_load_cases:
                return stats

            helper = ResultImportHelper(session, project_id, [])
            load_case_map = {
                case_name: helper.get_load_case(case_name) for case_name in filtered_load_cases
            }

            load_case_ids = [lc.id for lc in load_case_map.values()]
            if load_case_ids:
                session.query(SoilPressure).filter(
                    SoilPressure.project_id == project_id,
                    SoilPressure.result_set_id == self.result_set_id,
                    SoilPressure.load_case_id.in_(load_case_ids),
                ).delete(synchronize_session=False)

            category_repo = ResultCategoryRepository(session)
            result_category = category_repo.get_or_create(
                result_set_id=self.result_set_id,
                category_name="Envelopes",
                category_type="Joints",
            )

            soil_pressure_objects = []
            for _, row in df.iterrows():
                load_case = load_case_map[row["Output Case"]]
                soil_pressure_objects.append(
                    SoilPressure(
                        project_id=project_id,
                        result_set_id=self.result_set_id,
                        result_category_id=result_category.id,
                        load_case_id=load_case.id,
                        shell_object=row["Shell Object"],
                        unique_name=row["Unique Name"],
                        min_pressure=row["Soil Pressure"],
                    )
                )

            session.bulk_save_objects(soil_pressure_objects)
            session.commit()
            stats["soil_pressures"] += len(soil_pressure_objects)
        except Exception as e:
            raise ValueError(f"Error importing soil pressures: {e}")

        return stats

    def _import_joint_reactions(self, session, project_id: int) -> dict:
        """Import joint-reaction FZ envelopes with load case filtering."""
        stats = {"joint_reactions": 0}
        allowed = self._task_load_cases("Joint Reactions")
        if not allowed or not self._sheet_has_allowed_load_cases("Joint Reactions", allowed):
            return stats

        try:
            from .foundation_importer import FoundationImporter

            importer = FoundationImporter(
                session=session,
                parser=self.parser,
                project_id=project_id,
                result_set_id=self.result_set_id,
            )
            return importer.import_joint_reactions(allowed_load_cases=allowed)
        except Exception as e:
            raise ValueError(f"Error importing joint reactions: {e}")

    def _import_vertical_displacements(self, session, project_id: int) -> dict:
        """Import once using local Fou joints, shared joints, or auto-detection."""
        from database.repositories import ResultCategoryRepository
        from database.models import VerticalDisplacement
        from .import_context import ResultImportHelper
        from .import_filtering import filter_cases_and_dataframe

        stats = {"vertical_displacements": 0}

        allowed = self._task_load_cases("Vertical Displacements")
        if not allowed or not self._sheet_has_allowed_load_cases("Vertical Displacements", allowed):
            return stats

        try:
            with self._phase_timer.measure("vertical_displacements_parse"):
                # Keep a populated local Fou list authoritative while retaining
                # shared lists from folder prescan and standalone auto-detection.
                local_joints = self.parser.get_explicit_foundation_joints()
                foundation_joints = local_joints or self.foundation_joints or None
                df, load_cases, unique_joints = self.parser.get_vertical_displacements(
                    foundation_joints=foundation_joints
                )

            if df.empty:
                return stats

            filtered_load_cases, df = filter_cases_and_dataframe(
                df,
                load_cases,
                allowed,
                column="Output Case",
            )
            if not filtered_load_cases:
                return stats

            helper = ResultImportHelper(
                session, project_id, []
            )  # No stories needed for joint results

            # Create or get load cases
            load_case_map = {}
            for case_name in filtered_load_cases:
                load_case = helper.get_load_case(case_name)
                load_case_map[case_name] = load_case

            # Create result category for Joints
            category_repo = ResultCategoryRepository(session)
            result_category = category_repo.get_or_create(
                result_set_id=self.result_set_id,
                category_name="Envelopes",
                category_type="Joints",
            )

            vert_disp_objects = []

            with self._phase_timer.measure("vertical_displacements_process"):
                for _, row in df.iterrows():
                    load_case = load_case_map[row["Output Case"]]

                    vert_disp = VerticalDisplacement(
                        project_id=project_id,
                        result_set_id=self.result_set_id,
                        result_category_id=result_category.id,
                        load_case_id=load_case.id,
                        story=row["Story"],
                        label=row["Label"],
                        unique_name=row["Unique Name"],
                        min_displacement=row["Min Uz"],
                    )
                    vert_disp_objects.append(vert_disp)

            # Bulk insert
            with self._phase_timer.measure("vertical_displacements_db"):
                session.bulk_save_objects(vert_disp_objects)
                session.commit()
            stats["vertical_displacements"] += len(vert_disp_objects)

        except Exception as e:
            raise ValueError(f"Error importing vertical displacements: {e}")

        return stats

    def _import_joint_displacements(self, session, project_id: int) -> dict:
        """Import per-joint displacements with load case filtering."""
        from database.models import JointDisplacement
        from database.repositories import ResultCategoryRepository
        from .import_context import ResultImportHelper
        from .import_filtering import filter_cases_and_dataframe

        stats = {"joint_displacements": 0}
        allowed = self._task_load_cases("Joint Displacements")
        if not allowed or not self._sheet_has_allowed_load_cases("Joint Displacements", allowed):
            return stats

        try:
            with self._phase_timer.measure("joint_displacements_parse"):
                df, load_cases, _unique_joints = self.parser.get_joint_displacements()

            if df is None or df.empty:
                return stats

            filtered_load_cases, df = filter_cases_and_dataframe(
                df,
                load_cases,
                allowed,
                column="Output Case",
            )
            if not filtered_load_cases or df.empty:
                return stats

            helper = ResultImportHelper(session, project_id, [])

            load_case_map = {
                case_name: helper.get_load_case(case_name) for case_name in filtered_load_cases
            }

            category_repo = ResultCategoryRepository(session)
            result_category = category_repo.get_or_create(
                result_set_id=self.result_set_id,
                category_name="Envelopes",
                category_type="Joints",
            )

            load_case_ids = [lc.id for lc in load_case_map.values()]
            if load_case_ids:
                session.query(JointDisplacement).filter(
                    JointDisplacement.project_id == project_id,
                    JointDisplacement.result_set_id == self.result_set_id,
                    JointDisplacement.load_case_id.in_(load_case_ids),
                ).delete(synchronize_session=False)

            joint_displacement_objects = []

            with self._phase_timer.measure("joint_displacements_process"):
                for _, row in df.iterrows():
                    load_case = load_case_map[row["Output Case"]]
                    joint_displacement_objects.append(
                        JointDisplacement(
                            project_id=project_id,
                            result_set_id=self.result_set_id,
                            result_category_id=result_category.id,
                            load_case_id=load_case.id,
                            story=str(row["Story"]),
                            label=str(row["Label"]),
                            unique_name=str(row["Unique Name"]),
                            max_disp_x=float(row["Max Disp X"]),
                            max_disp_y=float(row["Max Disp Y"]),
                        )
                    )

            with self._phase_timer.measure("joint_displacements_db"):
                session.bulk_save_objects(joint_displacement_objects)
                session.commit()
            stats["joint_displacements"] += len(joint_displacement_objects)

        except Exception as e:
            raise ValueError(f"Error importing joint displacements: {e}")

        return stats

    def _import_joint_accelerations(self, session, project_id: int) -> dict:
        """Import joint accelerations with load case filtering."""
        from database.models import JointAcceleration
        from database.repositories import ResultCategoryRepository
        from .import_context import ResultImportHelper
        from .import_filtering import filter_cases_and_dataframe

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

        try:
            with self._phase_timer.measure("joint_accelerations_parse"):
                df, load_cases, _unique_joints = self.parser.get_joint_accelerations()

            if df is None or df.empty:
                return stats

            filtered_load_cases, df = filter_cases_and_dataframe(
                df,
                load_cases,
                allowed,
                column="Output Case",
            )
            if not filtered_load_cases or df.empty:
                return stats

            helper = ResultImportHelper(session, project_id, [])

            load_case_map = {
                case_name: helper.get_load_case(case_name) for case_name in filtered_load_cases
            }

            category_repo = ResultCategoryRepository(session)
            result_category = category_repo.get_or_create(
                result_set_id=self.result_set_id,
                category_name="Envelopes",
                category_type="Joints",
            )

            load_case_ids = [lc.id for lc in load_case_map.values()]
            if load_case_ids:
                session.query(JointAcceleration).filter(
                    JointAcceleration.project_id == project_id,
                    JointAcceleration.result_set_id == self.result_set_id,
                    JointAcceleration.load_case_id.in_(load_case_ids),
                ).delete(synchronize_session=False)

            joint_acceleration_objects = []

            with self._phase_timer.measure("joint_accelerations_process"):
                for _, row in df.iterrows():
                    load_case = load_case_map[row["Output Case"]]
                    joint_acceleration_objects.append(
                        JointAcceleration(
                            project_id=project_id,
                            result_set_id=self.result_set_id,
                            result_category_id=result_category.id,
                            load_case_id=load_case.id,
                            story=str(row["Story"]),
                            label=str(row["Label"]),
                            unique_name=str(row["Unique Name"]),
                            max_accel_x=float(row["Max Accel X"]),
                            max_accel_y=float(row["Max Accel Y"]),
                        )
                    )

            with self._phase_timer.measure("joint_accelerations_db"):
                session.bulk_save_objects(joint_acceleration_objects)
                session.commit()
            stats["joint_accelerations"] += len(joint_acceleration_objects)

        except Exception as e:
            raise ValueError(f"Error importing joint accelerations: {e}")

        return stats

    def _import_joint_drifts(self, session, project_id: int) -> dict:
        """Import joint drifts with load case filtering."""
        from database.models import JointDrift
        from database.repositories import ResultCategoryRepository
        from .import_context import ResultImportHelper
        from .import_filtering import filter_cases_and_dataframe
        import pandas as pd

        stats = {"joint_drifts": 0}
        allowed = self._task_load_cases("Joint Drifts")
        if not allowed or not self._sheet_has_allowed_load_cases("Joint Drifts", allowed):
            return stats

        try:
            with self._phase_timer.measure("joint_drifts_parse"):
                df, load_cases, _unique_joints = self.parser.get_joint_drifts()

            if df is None or df.empty:
                return stats

            filtered_load_cases, df = filter_cases_and_dataframe(
                df,
                load_cases,
                allowed,
                column="Output Case",
            )
            if not filtered_load_cases or df.empty:
                return stats

            helper = ResultImportHelper(session, project_id, [])

            load_case_map = {
                case_name: helper.get_load_case(case_name) for case_name in filtered_load_cases
            }

            category_repo = ResultCategoryRepository(session)
            result_category = category_repo.get_or_create(
                result_set_id=self.result_set_id,
                category_name="Envelopes",
                category_type="Joints",
            )

            load_case_ids = [lc.id for lc in load_case_map.values()]
            if load_case_ids:
                session.query(JointDrift).filter(
                    JointDrift.project_id == project_id,
                    JointDrift.result_set_id == self.result_set_id,
                    JointDrift.load_case_id.in_(load_case_ids),
                ).delete(synchronize_session=False)

            joint_drift_objects = []

            with self._phase_timer.measure("joint_drifts_process"):
                for _, row in df.iterrows():
                    load_case = load_case_map[row["Output Case"]]
                    joint_drift = JointDrift(
                        project_id=project_id,
                        result_set_id=self.result_set_id,
                        result_category_id=result_category.id,
                        load_case_id=load_case.id,
                        story=str(row["Story"]),
                        label=str(row["Label"]),
                        unique_name=str(row["Unique Name"]),
                        max_drift_x=float(row["Max Drift X"]),
                        max_drift_y=float(row["Max Drift Y"]),
                        max_drift=float(row["Max Drift"]),
                        disp_x=float(row["Disp X"]) if pd.notna(row.get("Disp X")) else None,
                        disp_y=float(row["Disp Y"]) if pd.notna(row.get("Disp Y")) else None,
                    )
                    joint_drift_objects.append(joint_drift)

            with self._phase_timer.measure("joint_drifts_db"):
                session.bulk_save_objects(joint_drift_objects)
                session.commit()
            stats["joint_drifts"] += len(joint_drift_objects)

        except Exception as e:
            raise ValueError(f"Error importing joint drifts: {e}")

        return stats

"""Foundation and joint imports: soil pressures, vertical displacements and the joint tables."""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Set, Tuple

from sqlalchemy.orm import Session

from database.models import (
    SoilPressure,
    VerticalDisplacement,
    JointDrift,
    JointAcceleration,
    JointDisplacement,
    JointResultsCache,
)
from database.repositories import ResultCategoryRepository
from .import_context import ResultImportHelper
from .import_filtering import filter_cases_and_dataframe
import pandas as pd


class FoundationImporter:
    """Handles foundation/joint imports that share load-case handling.

    ``allowed_load_cases`` limits every import to those load cases (None imports all of them).
    ``foundation_joints`` is the folder's shared joint list for vertical displacements; a
    workbook's own populated Fou list still wins over it.
    """

    def __init__(
        self,
        *,
        session: Session,
        parser,
        project_id: int,
        result_set_id: int,
        allowed_load_cases: Optional[Set[str]] = None,
        foundation_joints: Optional[List[str]] = None,
    ) -> None:
        self.session = session
        self.parser = parser
        self.project_id = project_id
        self.result_set_id = result_set_id
        self.allowed_load_cases = allowed_load_cases
        self.foundation_joints = foundation_joints
        self._category_repo = ResultCategoryRepository(session)
        self._joint_category_id_value: Optional[int] = None

    def _joint_category_id(self) -> int:
        if self._joint_category_id_value is None:
            category = self._category_repo.get_or_create(
                result_set_id=self.result_set_id,
                category_name="Envelopes",
                category_type="Joints",
            )
            self._joint_category_id_value = category.id
        return self._joint_category_id_value

    def _keep_allowed(
        self, df: Optional[pd.DataFrame], load_cases: Sequence[str]
    ) -> Tuple[Optional[pd.DataFrame], List[str]]:
        """The rows and load cases of the allowed load cases (all when none are set)."""
        if self.allowed_load_cases is None or df is None:
            return df, list(load_cases)
        if not self.allowed_load_cases:
            return df.head(0).copy(), []
        cases, df = filter_cases_and_dataframe(
            df, load_cases, self.allowed_load_cases, column="Output Case"
        )
        return df, cases

    def import_soil_pressures(self) -> Dict[str, int]:
        """Import minimum soil pressures from the Soil Pressures sheet."""
        stats: Dict[str, int] = {"soil_pressures": 0}
        try:
            df, load_cases, _unique_elements = self.parser.get_soil_pressures()
            df, load_cases = self._keep_allowed(df, load_cases)
            if df is None or df.empty or not load_cases:
                return stats

            helper = ResultImportHelper(self.session, self.project_id, [])  # No stories needed

            load_case_map = {case_name: helper.get_load_case(case_name) for case_name in load_cases}

            # Remove only rows for load cases being re-imported so multiple files can merge
            load_case_ids = [lc.id for lc in load_case_map.values()]
            if load_case_ids:
                self.session.query(SoilPressure).filter(
                    SoilPressure.project_id == self.project_id,
                    SoilPressure.result_set_id == self.result_set_id,
                    SoilPressure.load_case_id.in_(load_case_ids),
                ).delete(synchronize_session=False)

            soil_pressure_objects = []
            category_id = self._joint_category_id()

            for _, row in df.iterrows():
                load_case = load_case_map[row["Output Case"]]
                soil_pressure = SoilPressure(
                    project_id=self.project_id,
                    result_set_id=self.result_set_id,
                    result_category_id=category_id,
                    load_case_id=load_case.id,
                    shell_object=row["Shell Object"],
                    unique_name=row["Unique Name"],
                    min_pressure=row["Soil Pressure"],
                )
                soil_pressure_objects.append(soil_pressure)

            self.session.bulk_save_objects(soil_pressure_objects)
            self.session.flush()
            stats["soil_pressures"] += len(soil_pressure_objects)
            return stats
        except Exception as e:
            raise ValueError(f"Error importing soil pressures: {e}")

    def import_vertical_displacements(self) -> Dict[str, int]:
        """Import minimum vertical displacements (Uz) for foundation joints."""
        stats: Dict[str, int] = {"vertical_displacements": 0}
        try:
            # A shared list never overrides the workbook's own populated Fou list; without one,
            # the parser resolves the Fou list or auto-detects the joints itself.
            joints = None
            if self.foundation_joints:
                joints = self.parser.get_explicit_foundation_joints() or self.foundation_joints
            df, load_cases, _unique_joints = self.parser.get_vertical_displacements(
                foundation_joints=joints
            )
            df, load_cases = self._keep_allowed(df, load_cases)
            if df.empty or not load_cases:
                return stats

            helper = ResultImportHelper(self.session, self.project_id, [])  # No stories needed

            load_case_map = {case_name: helper.get_load_case(case_name) for case_name in load_cases}

            load_case_ids = [lc.id for lc in load_case_map.values()]
            if load_case_ids:
                self.session.query(VerticalDisplacement).filter(
                    VerticalDisplacement.project_id == self.project_id,
                    VerticalDisplacement.result_set_id == self.result_set_id,
                    VerticalDisplacement.load_case_id.in_(load_case_ids),
                ).delete(synchronize_session=False)

            vert_disp_objects = []
            category_id = self._joint_category_id()

            for _, row in df.iterrows():
                load_case = load_case_map[row["Output Case"]]
                vert_disp = VerticalDisplacement(
                    project_id=self.project_id,
                    result_set_id=self.result_set_id,
                    result_category_id=category_id,
                    load_case_id=load_case.id,
                    story=row["Story"],
                    label=row["Label"],
                    unique_name=row["Unique Name"],
                    min_displacement=row["Min Uz"],
                )
                vert_disp_objects.append(vert_disp)

            self.session.bulk_save_objects(vert_disp_objects)
            self.session.flush()
            stats["vertical_displacements"] += len(vert_disp_objects)
            return stats
        except Exception as e:
            raise ValueError(f"Error importing vertical displacements: {e}")

    def import_joint_reactions(self) -> Dict[str, int]:
        """Import FZ compression/tension envelopes directly into joint cache.

        Joint reactions intentionally remain cache-only because the existing
        plot/table consumers use ``JointReactions_Max`` and
        ``JointReactions_Min`` matrices directly. Re-importing selected cases
        replaces only those case keys and preserves unrelated cases.
        """
        stats: Dict[str, int] = {"joint_reactions": 0}
        try:
            df, load_cases, _unique_joints = self.parser.get_joint_reactions()
            if df is None or df.empty or not load_cases:
                return stats

            if self.allowed_load_cases is not None:
                allowed = {str(case) for case in self.allowed_load_cases}
                df = df[df["Output Case"].astype(str).isin(allowed)].copy()
                load_cases = [case for case in load_cases if str(case) in allowed]
            if df.empty or not load_cases:
                return stats

            helper = ResultImportHelper(self.session, self.project_id, [])
            for load_case in load_cases:
                helper.get_load_case(str(load_case))

            replacement_cases = {str(case) for case in load_cases}
            result_types = ("JointReactions_Max", "JointReactions_Min")
            merged: Dict[str, Dict[str, dict]] = {result_type: {} for result_type in result_types}

            existing = (
                self.session.query(JointResultsCache)
                .filter(JointResultsCache.project_id == self.project_id)
                .filter(JointResultsCache.result_set_id == self.result_set_id)
                .filter(JointResultsCache.result_type.in_(result_types))
                .all()
            )
            for entry in existing:
                preserved = {
                    str(case): value
                    for case, value in (entry.results_matrix or {}).items()
                    if str(case) not in replacement_cases
                }
                if preserved:
                    merged[entry.result_type][str(entry.unique_name)] = {
                        "shell_object": entry.shell_object,
                        "results_matrix": preserved,
                    }

            value_columns = {
                "JointReactions_Max": "Max FZ",
                "JointReactions_Min": "Min FZ",
            }
            for _, row in df.iterrows():
                unique_name = str(row["Unique Name"])
                shell_object = f"{row['Story']}-{row['Label']}"
                load_case = str(row["Output Case"])
                for result_type, value_column in value_columns.items():
                    value = row.get(value_column)
                    if pd.isna(value):
                        continue
                    target = merged[result_type].setdefault(
                        unique_name,
                        {"shell_object": shell_object, "results_matrix": {}},
                    )
                    target["shell_object"] = shell_object
                    target["results_matrix"][load_case] = float(value)
                    stats["joint_reactions"] += 1

            self.session.query(JointResultsCache).filter(
                JointResultsCache.project_id == self.project_id,
                JointResultsCache.result_set_id == self.result_set_id,
                JointResultsCache.result_type.in_(result_types),
            ).delete(synchronize_session=False)

            cache_rows = []
            for result_type, joint_data in merged.items():
                for unique_name, entry in joint_data.items():
                    if not entry["results_matrix"]:
                        continue
                    cache_rows.append(
                        JointResultsCache(
                            project_id=self.project_id,
                            result_set_id=self.result_set_id,
                            result_type=result_type,
                            shell_object=entry["shell_object"],
                            unique_name=unique_name,
                            results_matrix=dict(sorted(entry["results_matrix"].items())),
                        )
                    )

            self.session.bulk_save_objects(cache_rows)
            self.session.flush()
            return stats
        except Exception as e:
            raise ValueError(f"Error importing joint reactions: {e}")

    def import_joint_displacements(self) -> Dict[str, int]:
        """Import maximum joint displacements (mm) from the Joint Displacements sheet."""
        stats: Dict[str, int] = {"joint_displacements": 0}
        try:
            df, load_cases, _unique_joints = self.parser.get_joint_displacements()
            df, load_cases = self._keep_allowed(df, load_cases)
            if df is None or df.empty or not load_cases:
                return stats

            helper = ResultImportHelper(self.session, self.project_id, [])  # No stories needed

            load_case_map = {case_name: helper.get_load_case(case_name) for case_name in load_cases}

            load_case_ids = [lc.id for lc in load_case_map.values()]
            if load_case_ids:
                self.session.query(JointDisplacement).filter(
                    JointDisplacement.project_id == self.project_id,
                    JointDisplacement.result_set_id == self.result_set_id,
                    JointDisplacement.load_case_id.in_(load_case_ids),
                ).delete(synchronize_session=False)

            joint_displacement_objects = []
            category_id = self._joint_category_id()

            for _, row in df.iterrows():
                load_case = load_case_map[row["Output Case"]]
                joint_displacement_objects.append(
                    JointDisplacement(
                        project_id=self.project_id,
                        result_set_id=self.result_set_id,
                        result_category_id=category_id,
                        load_case_id=load_case.id,
                        story=str(row["Story"]),
                        label=str(row["Label"]),
                        unique_name=str(row["Unique Name"]),
                        max_disp_x=float(row["Max Disp X"]),
                        max_disp_y=float(row["Max Disp Y"]),
                    )
                )

            self.session.bulk_save_objects(joint_displacement_objects)
            self.session.flush()
            stats["joint_displacements"] += len(joint_displacement_objects)
            return stats
        except Exception as e:
            raise ValueError(f"Error importing joint displacements: {e}")

    def import_joint_accelerations(self) -> Dict[str, int]:
        """Import maximum joint accelerations (g) from the Joint Accelerations sheet."""
        stats: Dict[str, int] = {"joint_accelerations": 0}
        try:
            df, load_cases, _unique_joints = self.parser.get_joint_accelerations()
            df, load_cases = self._keep_allowed(df, load_cases)
            if df is None or df.empty or not load_cases:
                return stats

            helper = ResultImportHelper(self.session, self.project_id, [])  # No stories needed

            load_case_map = {case_name: helper.get_load_case(case_name) for case_name in load_cases}

            load_case_ids = [lc.id for lc in load_case_map.values()]
            if load_case_ids:
                self.session.query(JointAcceleration).filter(
                    JointAcceleration.project_id == self.project_id,
                    JointAcceleration.result_set_id == self.result_set_id,
                    JointAcceleration.load_case_id.in_(load_case_ids),
                ).delete(synchronize_session=False)

            joint_acceleration_objects = []
            category_id = self._joint_category_id()

            for _, row in df.iterrows():
                load_case = load_case_map[row["Output Case"]]
                joint_acceleration_objects.append(
                    JointAcceleration(
                        project_id=self.project_id,
                        result_set_id=self.result_set_id,
                        result_category_id=category_id,
                        load_case_id=load_case.id,
                        story=str(row["Story"]),
                        label=str(row["Label"]),
                        unique_name=str(row["Unique Name"]),
                        max_accel_x=float(row["Max Accel X"]),
                        max_accel_y=float(row["Max Accel Y"]),
                    )
                )

            self.session.bulk_save_objects(joint_acceleration_objects)
            self.session.flush()
            stats["joint_accelerations"] += len(joint_acceleration_objects)
            return stats
        except Exception as e:
            raise ValueError(f"Error importing joint accelerations: {e}")

    def import_joint_drifts(self) -> Dict[str, int]:
        """Import maximum joint drifts from the Joint Drifts sheet."""
        stats: Dict[str, int] = {"joint_drifts": 0}
        try:
            df, load_cases, _unique_joints = self.parser.get_joint_drifts()
            df, load_cases = self._keep_allowed(df, load_cases)
            if df is None or df.empty or not load_cases:
                return stats

            helper = ResultImportHelper(self.session, self.project_id, [])  # No stories needed

            load_case_map = {case_name: helper.get_load_case(case_name) for case_name in load_cases}

            load_case_ids = [lc.id for lc in load_case_map.values()]
            if load_case_ids:
                self.session.query(JointDrift).filter(
                    JointDrift.project_id == self.project_id,
                    JointDrift.result_set_id == self.result_set_id,
                    JointDrift.load_case_id.in_(load_case_ids),
                ).delete(synchronize_session=False)

            joint_drift_objects = []
            category_id = self._joint_category_id()

            for _, row in df.iterrows():
                load_case = load_case_map[row["Output Case"]]
                joint_drift = JointDrift(
                    project_id=self.project_id,
                    result_set_id=self.result_set_id,
                    result_category_id=category_id,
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

            self.session.bulk_save_objects(joint_drift_objects)
            self.session.flush()
            stats["joint_drifts"] += len(joint_drift_objects)
            return stats
        except Exception as e:
            raise ValueError(f"Error importing joint drifts: {e}")

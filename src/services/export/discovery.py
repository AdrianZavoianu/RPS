"""Result discovery/query helpers for export."""

from __future__ import annotations

from typing import Dict, List

import pandas as pd
from sqlalchemy.orm import Session
from types import SimpleNamespace
from database.repositories import ProjectRepository, ResultSetRepository
from database.models import GlobalResultsCache, ElementResultsCache, JointResultsCache, PushoverCase
from .utils import unique_excel_sheet_name


class ExportDiscovery:
    """Discovers available result types and builds DataFrames for export."""

    def __init__(self, session_factory, context):
        self._session_factory = session_factory
        self.context = context

    def discover_and_write(
        self,
        writer,
        result_set_id: int,
        result_sets: list,
        progress_callback,
    ) -> Dict[str, List[str]]:
        result_sheets: Dict[str, List[str]] = {
            "global": [],
            "element": [],
            "joint": [],
        }
        selected_set = next(
            (result_set for result_set in result_sets if result_set.id == result_set_id),
            None,
        )
        sheet_prefix = (
            f"{selected_set.name}_" if selected_set is not None and len(result_sets) > 1 else ""
        )

        with self.context.session() as session:
            self._export_global_tables(
                session,
                writer,
                result_set_id,
                result_sheets,
                progress_callback,
                sheet_prefix,
            )
            self._export_element_tables(
                session,
                writer,
                result_set_id,
                result_sheets,
                progress_callback,
                sheet_prefix,
            )
            self._export_joint_tables(
                session,
                writer,
                result_set_id,
                result_sheets,
                progress_callback,
                sheet_prefix,
            )

        return result_sheets

    @staticmethod
    def _write_dataframe(writer, df: pd.DataFrame, requested_name: str) -> str:
        """Write a frame using a valid, unique Excel worksheet name."""
        candidate = unique_excel_sheet_name(writer, requested_name)
        df.to_excel(writer, sheet_name=candidate, index=False)
        return candidate

    def _export_global_tables(
        self,
        session: Session,
        writer,
        result_set_id: int,
        result_sheets: Dict[str, List[str]],
        progress_callback,
        sheet_prefix: str = "",
    ) -> None:
        from sqlalchemy import or_
        from services.result_service.rotation_builder import result_set_scope
        from database.models import (
            LoadCase,
            ResultCategory,
            ResultSet,
            Story,
            StoryAcceleration,
            StoryDisplacement,
            StoryDrift,
            StoryForce,
        )

        rs = session.query(ResultSet).filter(ResultSet.id == result_set_id).first()
        is_pushover = bool(rs and rs.analysis_type == "Pushover")
        pushover_case_names = []
        if is_pushover:
            pushover_cases = (
                session.query(PushoverCase.name)
                .filter(PushoverCase.result_set_id == result_set_id)
                .all()
            )
            pushover_case_names = [name for (name,) in pushover_cases]

        specs = [
            ("Drifts", StoryDrift, StoryDrift.drift),
            ("Accelerations", StoryAcceleration, StoryAcceleration.acceleration),
            ("Forces", StoryForce, StoryForce.force),
            ("Displacements", StoryDisplacement, StoryDisplacement.displacement),
        ]

        for prefix, model, value_column in specs:
            # One query per result type; rows arrive grouped by direction with
            # source Excel row order preserved within each direction.
            query = (
                session.query(
                    model.direction,
                    Story.name,
                    LoadCase.name,
                    value_column,
                )
                .join(Story, model.story_id == Story.id)
                .join(LoadCase, model.load_case_id == LoadCase.id)
                .outerjoin(ResultCategory, model.result_category_id == ResultCategory.id)
            )

            if is_pushover and pushover_case_names:
                # Another pushover set's scoped rows can share these case names
                query = query.filter(
                    result_set_scope(model, result_set_id, LoadCase.name.in_(pushover_case_names))
                )
            else:
                has_categories = (
                    session.query(ResultCategory.id)
                    .filter(ResultCategory.result_set_id == result_set_id)
                    .first()
                    is not None
                )
                if has_categories:
                    query = query.filter(ResultCategory.result_set_id == result_set_id)
                else:
                    query = query.filter(
                        or_(
                            ResultCategory.result_set_id == result_set_id,
                            ResultCategory.result_set_id.is_(None),
                        )
                    )

            rows = query.order_by(model.direction, model.story_sort_order, LoadCase.name).all()

            by_direction: Dict[str, Dict[str, dict]] = {}
            for direction, story, load_case, value in rows:
                data = by_direction.setdefault(direction, {})
                data.setdefault(story, {"Story": story})[load_case] = value

            for direction, data in by_direction.items():
                df = pd.DataFrame(list(data.values()))
                if df.empty:
                    continue
                config_key = f"{prefix}_{direction}"
                sheet_name = self._write_dataframe(writer, df, f"{sheet_prefix}{config_key}")
                result_sheets["global"].append(sheet_name)
                if progress_callback:
                    progress_callback(f"Exported {config_key}", 0, 1)

    def _export_element_tables(
        self,
        session: Session,
        writer,
        result_set_id: int,
        result_sheets: Dict[str, List[str]],
        progress_callback,
        sheet_prefix: str = "",
    ) -> None:
        from database.models import ElementResultsCache, Element, Story, ResultSet

        # Check if this is a Pushover result set
        result_set = session.query(ResultSet).filter(ResultSet.id == result_set_id).first()
        is_pushover = result_set and result_set.analysis_type == "Pushover"

        # Export BeamRotations with special wide-format handling
        beam_rotations_written = self._export_beam_rotations_wide(
            session,
            writer,
            result_set_id,
            result_sheets,
            is_pushover,
            progress_callback,
            sheet_prefix,
        )

        element_types = (
            session.query(ElementResultsCache.result_type)
            .filter(ElementResultsCache.result_set_id == result_set_id)
            .distinct()
            .all()
        )

        for (result_type,) in element_types:
            # Skip BeamRotations - already exported above
            if result_type.startswith("BeamRotations") and beam_rotations_written:
                continue

            # Query all cache entries for this result type
            # Order by cache entry id to preserve source Excel order
            entries = (
                session.query(ElementResultsCache, Element, Story)
                .join(Element, ElementResultsCache.element_id == Element.id)
                .join(Story, ElementResultsCache.story_id == Story.id)
                .filter(
                    ElementResultsCache.result_set_id == result_set_id,
                    ElementResultsCache.result_type == result_type,
                )
                .order_by(ElementResultsCache.id)
                .all()
            )

            if not entries:
                continue

            rows = []
            for cache_entry, element, story in entries:
                row = {"Element": element.name, "Story": story.name}
                if cache_entry.results_matrix:
                    row.update(cache_entry.results_matrix)
                rows.append(row)

            df = pd.DataFrame(rows)

            # Add summary columns (Average, Maximum, Minimum) - only for NLTHA, not Pushover
            if not df.empty and not is_pushover:
                non_data_cols = ["Element", "Story"]
                load_case_columns = [col for col in df.columns if col not in non_data_cols]

                if load_case_columns:
                    df["Average"] = df[load_case_columns].mean(axis=1)
                    df["Maximum"] = df[load_case_columns].max(axis=1)
                    df["Minimum"] = df[load_case_columns].min(axis=1)

            sheet_name = self._write_dataframe(writer, df, f"{sheet_prefix}{result_type}")
            result_sheets["element"].append(sheet_name)
            if progress_callback:
                progress_callback(f"Exported {result_type}", 0, 1)

    def _export_joint_tables(
        self,
        session: Session,
        writer,
        result_set_id: int,
        result_sheets: Dict[str, List[str]],
        progress_callback,
        sheet_prefix: str = "",
    ) -> None:
        """Export every exact joint-cache result type to its own worksheet."""
        from database.models import ResultSet

        result_set = session.query(ResultSet).filter(ResultSet.id == result_set_id).first()
        is_pushover = bool(result_set and result_set.analysis_type == "Pushover")
        joint_types = (
            session.query(JointResultsCache.result_type)
            .filter(JointResultsCache.result_set_id == result_set_id)
            .distinct()
            .all()
        )

        for (result_type,) in joint_types:
            entries = (
                session.query(JointResultsCache)
                .filter(
                    JointResultsCache.result_set_id == result_set_id,
                    JointResultsCache.result_type == result_type,
                )
                .order_by(JointResultsCache.id)
                .all()
            )
            if not entries:
                continue

            rows = []
            for entry in entries:
                row = {
                    "Shell Object": entry.shell_object,
                    "Unique Name": entry.unique_name,
                }
                if entry.results_matrix:
                    row.update(entry.results_matrix)
                rows.append(row)

            df = pd.DataFrame(rows)
            if not df.empty and not is_pushover:
                identity_columns = {"Shell Object", "Unique Name"}
                load_case_columns = [
                    column for column in df.columns if column not in identity_columns
                ]
                if load_case_columns:
                    df["Average"] = df[load_case_columns].mean(axis=1)
                    df["Maximum"] = df[load_case_columns].max(axis=1)
                    df["Minimum"] = df[load_case_columns].min(axis=1)

            sheet_name = self._write_dataframe(writer, df, f"{sheet_prefix}{result_type}")
            result_sheets["joint"].append(sheet_name)
            if progress_callback:
                progress_callback(f"Exported {result_type}", 0, 1)

    def _export_beam_rotations_wide(
        self,
        session: Session,
        writer,
        result_set_id: int,
        result_sheets: Dict[str, List[str]],
        is_pushover: bool,
        progress_callback,
        sheet_prefix: str = "",
    ) -> bool:
        """Export beam rotations in wide format matching ETDB_Functions.get_beams_plastic_hinges.

        Format: Story | Frame/Wall | Unique Name | Step Type | Hinge | Generated Hinge | Rel Dist | <LC1> | <LC2> | ... | Avg | Max | Min
        Preserves all source rows including both Max/Min step types and both Rel Dist 0/1.
        """
        from sqlalchemy import or_
        from services.result_service.rotation_builder import result_set_scope
        from database.models import (
            BeamRotation,
            Element,
            Story,
            LoadCase,
            ResultCategory,
            ResultSet,
            PushoverCase,
        )

        if not is_pushover:
            rs = session.query(ResultSet).filter(ResultSet.id == result_set_id).first()
            if rs and rs.analysis_type == "Pushover":
                is_pushover = True

        query = (
            session.query(BeamRotation, Element, Story, LoadCase)
            .join(Element, BeamRotation.element_id == Element.id)
            .join(Story, BeamRotation.story_id == Story.id)
            .join(LoadCase, BeamRotation.load_case_id == LoadCase.id)
            .outerjoin(ResultCategory, BeamRotation.result_category_id == ResultCategory.id)
        )

        if is_pushover:
            pushover_cases = (
                session.query(PushoverCase.name)
                .filter(PushoverCase.result_set_id == result_set_id)
                .all()
            )
            pushover_case_names = [name for (name,) in pushover_cases]
            if pushover_case_names:
                query = query.filter(
                    or_(
                        ResultCategory.result_set_id == result_set_id,
                        LoadCase.name.in_(pushover_case_names),
                    )
                )
            else:
                query = query.filter(
                    or_(
                        ResultCategory.result_set_id == result_set_id,
                        ResultCategory.result_set_id.is_(None),
                    )
                )
        else:
            has_categories = (
                session.query(ResultCategory.id)
                .filter(ResultCategory.result_set_id == result_set_id)
                .first()
                is not None
            )
            if has_categories:
                query = query.filter(ResultCategory.result_set_id == result_set_id)
            else:
                query = query.filter(
                    or_(
                        ResultCategory.result_set_id == result_set_id,
                        ResultCategory.result_set_id.is_(None),
                    )
                )

        query = query.filter(result_set_scope(BeamRotation, result_set_id)).order_by(
            BeamRotation.story_sort_order, BeamRotation.id
        )

        results = query.all()
        if not results:
            return False

        # Get unique load cases in order
        load_cases = []
        seen_lc = set()
        for br, elem, story, lc in results:
            if lc.name not in seen_lc:
                load_cases.append(lc.name)
                seen_lc.add(lc.name)

        if not load_cases:
            return False

        row_data = {}  # {row_key: {lc_name: value, ...}}
        row_order = []

        for br, elem, story, lc in results:
            step_type_val = getattr(br, "step_type", None) or ""
            row_key = (
                elem.id,
                story.id,
                br.frame_unique_name or "",
                br.hinge or "",
                br.generated_hinge or "",
                br.rel_dist,
                step_type_val,
            )

            if row_key not in row_data:
                row_order.append(row_key)
                row_data[row_key] = {
                    "Story": story.name,
                    "Frame/Wall": elem.name,
                    "Unique Name": br.frame_unique_name or "",
                    "Step Type": step_type_val,
                    "Hinge": br.hinge or "",
                    "Generated Hinge": br.generated_hinge or "",
                    "Rel Dist": br.rel_dist,
                }

            row_data[row_key][lc.name] = br.r3_plastic

        if not row_data:
            return False

        # Build DataFrame in order of first appearance
        rows = [row_data[k] for k in row_order]
        df = pd.DataFrame(rows)

        # Reorder columns: metadata first, then load cases, then summary
        meta_cols = [
            "Story",
            "Frame/Wall",
            "Unique Name",
            "Step Type",
            "Hinge",
            "Generated Hinge",
            "Rel Dist",
        ]
        lc_cols = [c for c in load_cases if c in df.columns]
        df = df[[c for c in meta_cols if c in df.columns] + lc_cols]

        # Add summary columns - only for NLTHA, not Pushover
        if lc_cols and not is_pushover:
            df["Avg"] = df[lc_cols].mean(axis=1)
            df["Max"] = df[lc_cols].max(axis=1)
            df["Min"] = df[lc_cols].min(axis=1)

        sheet_name = self._write_dataframe(writer, df, f"{sheet_prefix}BeamRotations_R3Plastic")
        result_sheets["element"].append(sheet_name)
        if progress_callback:
            progress_callback("Exported BeamRotations_R3Plastic", 0, 1)
        return True


__all__ = ["ExportDiscovery", "ExportDiscoveryService"]


class ExportDiscoveryService:
    """Lightweight discovery of available result sets/types for export dialogs."""

    def __init__(self, session_factory):
        self.session_factory = session_factory

    def discover_result_sets(self, project_name: str, analysis_context: str):
        session = self.session_factory()
        try:
            project_repo = ProjectRepository(session)
            result_set_repo = ResultSetRepository(session)
            project = project_repo.get_by_name(project_name)
            if not project:
                return []
            sets = result_set_repo.get_by_project(project.id)
            return [rs for rs in sets if (rs.analysis_type or "NLTHA") == analysis_context]
        finally:
            session.close()

    def discover_result_types(self, result_set_ids: List[int], analysis_context: str):
        session = self.session_factory()
        try:
            global_types = set(
                rt
                for (rt,) in session.query(GlobalResultsCache.result_type)
                .filter(GlobalResultsCache.result_set_id.in_(result_set_ids))
                .distinct()
                .all()
            )

            element_types_raw = set(
                rt
                for (rt,) in session.query(ElementResultsCache.result_type)
                .filter(ElementResultsCache.result_set_id.in_(result_set_ids))
                .distinct()
                .all()
            )
            element_types = {rt.split("_")[0] for rt in element_types_raw}

            joint_types_raw = set(
                rt
                for (rt,) in session.query(JointResultsCache.result_type)
                .filter(JointResultsCache.result_set_id.in_(result_set_ids))
                .distinct()
                .all()
            )
            joint_types = {rt.split("_")[0] for rt in joint_types_raw}

            if analysis_context == "Pushover":
                # If pushover cases exist, add Curves to global types
                has_curves = (
                    session.query(PushoverCase.id)
                    .filter(PushoverCase.result_set_id.in_(result_set_ids))
                    .first()
                )
                if has_curves:
                    global_types.add("Curves")

            return SimpleNamespace(
                global_types=sorted(global_types),
                element_types=sorted(element_types),
                joint_types=sorted(joint_types),
            )
        finally:
            session.close()

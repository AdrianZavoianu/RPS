"""Export service for RPS projects.

Provides export functionality for result data in Excel and CSV formats.
"""

import logging
from typing import Callable, List, Optional, Tuple
from pathlib import Path
from dataclasses import dataclass
import pandas as pd

from utils.timing import PhaseTimer
from utils.timing import timed
from .utils import (
    classify_result_scope,
    extract_direction,
    extract_base_type,
    get_result_config,
)
from .writer import ExportWriter
from .excel_writer import ProjectExcelExporter
from .curve_exporter import CurveExporter

logger = logging.getLogger(__name__)


@dataclass
class ExportOptions:
    """Options for exporting result data (MVP: single result type)."""

    result_set_id: int
    result_type: str  # e.g., "Drifts_X", "QuadRotations"
    output_path: Path
    format: str = "excel"  # "excel" or "csv"
    # Pushover datasets carry no Avg/Max/Min columns (global drifts, forces and displacements
    # keep a Max), as in the Excel exports
    is_pushover: bool = False


@dataclass
class ProjectExportExcelOptions:
    """Options for Excel project export."""

    output_path: Path
    result_set_ids: Optional[list[int]] = None  # None = all sets


class ExportService:
    """Service for exporting result data.

    MVP Implementation: Exports single result type to Excel or CSV.

    Args:
        project_context: ProjectContext instance with session access
        result_service: ResultDataService instance for data retrieval
    """

    APP_VERSION = "2.7"

    def __init__(self, project_context, result_service):
        """Initialize export service.

        Args:
            project_context: ProjectContext with session() and session_factory()
            result_service: ResultDataService for retrieving datasets
        """
        self.context = project_context
        self.result_service = result_service
        self._raw_value_types = {"Drifts", "QuadRotations", "ColumnRotations", "BeamRotations"}

    def prepare_dataset_for_export(self, dataset, result_type: str):
        """Return a copy of dataset data with percentage multipliers removed for export."""
        if dataset is None or dataset.data is None:
            return None

        base_type = extract_base_type(result_type)
        if base_type not in self._raw_value_types:
            return dataset.data

        multiplier = getattr(getattr(dataset, "config", None), "multiplier", 1.0) or 1.0
        if multiplier in (0, 1.0):
            return dataset.data

        df = dataset.data.copy(deep=True)
        numeric_cols = df.select_dtypes(include="number").columns
        if len(numeric_cols) > 0:
            df[numeric_cols] = df[numeric_cols] / multiplier
        return df

    def get_export_frame(
        self, result_set_id: int, result_type: str, is_pushover: bool = False
    ) -> Optional[pd.DataFrame]:
        """The table exported for one result type of one result set, or None without data.

        `result_type` is a full key (`Drifts_X`, `WallShears_V2`, `SoilPressures_Min`); an
        unknown global type raises ValueError. Curves have one table per case: see
        `get_curve_frames`.
        """
        scope = classify_result_scope(result_type)
        if scope == "curves":
            raise ValueError("Pushover curves export one table per case: use get_curve_frames")
        if scope == "element":
            frame = self.get_element_export_dataframe(
                result_type=result_type, result_set_id=result_set_id, is_pushover=is_pushover
            )
        elif scope == "joint":
            dataset = self.result_service.get_joint_dataset(
                result_type=result_type, result_set_id=result_set_id, is_pushover=is_pushover
            )
            frame = dataset.data if dataset is not None else None
        else:
            config = get_result_config(result_type)
            dataset = self.result_service.get_standard_dataset(
                result_type=extract_base_type(result_type),
                direction=extract_direction(result_type, config),
                result_set_id=result_set_id,
                is_pushover=is_pushover,
            )
            frame = self.prepare_dataset_for_export(dataset, result_type)
        if frame is None or frame.empty:
            return None
        return frame

    def get_curve_frames(self, result_set_id: int) -> List[Tuple[str, pd.DataFrame]]:
        """(case name, curve table) for each pushover case of the result set that has points."""
        from services.data_access import DataAccessService

        data_service = DataAccessService(self.context.session)
        frames = []
        for case in data_service.get_pushover_cases(result_set_id):
            points = data_service.get_pushover_curve_data(case.id)
            if not points:
                continue
            frames.append(
                (
                    case.name,
                    pd.DataFrame(
                        {
                            "Step Number": [pt.step_number for pt in points],
                            "Base Shear (kN)": [pt.base_shear for pt in points],
                            "Displacement (mm)": [pt.displacement for pt in points],
                        }
                    ),
                )
            )
        return frames

    @timed
    def export_result_type(
        self,
        options: ExportOptions,
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
    ) -> None:
        """Export single result type to file.

        Args:
            options: Export options specifying what and where to export
            progress_callback: Optional callback(message, current, total) for progress updates

        Raises:
            ValueError: If result_type is unknown
            IOError: If file cannot be written
        """
        timer = PhaseTimer(
            {"result_type": options.result_type, "result_set_id": options.result_set_id}
        )
        writer = ExportWriter(progress_callback)

        writer.progress_callback("Loading data...", 1, 3)
        scope = classify_result_scope(options.result_type)

        if scope == "curves":
            if options.format == "excel":
                self.export_pushover_curves(
                    options.result_set_id,
                    options.output_path,
                    progress_callback,
                )
            else:
                df_to_write = self._get_pushover_curves_dataframe(options.result_set_id)
                writer.write_dataset(df_to_write, options.output_path, options.format)
            return

        with timer.measure("load_dataset"):
            df_to_write = self.get_export_frame(
                options.result_set_id, options.result_type, options.is_pushover
            )

        if df_to_write is None or df_to_write.empty:
            raise ValueError(
                f"No {options.result_type} data found for result set " f"{options.result_set_id}"
            )

        with timer.measure("write_output"):
            writer.write_dataset(df_to_write, options.output_path, options.format)

        logger.info(
            "export_result_type.complete",
            extra={
                "output_path": str(options.output_path),
                "timings": timer.as_list(),
            },
        )

    def _get_pushover_curves_dataframe(self, result_set_id: int) -> pd.DataFrame:
        """Build a single CSV-friendly table containing every pushover curve."""
        from database.repositories import PushoverCaseRepository

        rows = []
        with self.context.session() as session:
            repo = PushoverCaseRepository(session)
            for case in repo.get_by_result_set(result_set_id):
                for point in repo.get_curve_data(case.id):
                    rows.append(
                        {
                            "Case": case.name,
                            "Step Number": point.step_number,
                            "Base Shear (kN)": point.base_shear,
                            "Displacement (mm)": point.displacement,
                        }
                    )

        if not rows:
            raise ValueError(f"No pushover curves found for result set {result_set_id}")
        return pd.DataFrame(rows)

    def get_element_export_dataframe(
        self, result_type: str, result_set_id: int, is_pushover: bool = False
    ):
        """Get combined DataFrame for all elements of a result type.

        Args:
            result_type: Full result type (e.g., "WallShears_V2", "QuadRotations", "BeamRotations")
            result_set_id: Result set ID
            is_pushover: If True, skip summary columns (Average, Maximum, Minimum)

        Returns:
            pd.DataFrame with all elements combined, or None if no data
        """
        import pandas as pd
        from database.models import ElementResultsCache, Element, Story

        # Special handling for BeamRotations - use wide format with all source rows
        if result_type.startswith("BeamRotations"):
            df = self._get_beam_rotations_wide_dataframe(result_set_id, is_pushover)
            if df is not None and not df.empty:
                return df
            # If wide format dataframe is None/empty, fall through to cache-based export

        # Get all elements with data for this result type
        with self.context.session() as session:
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
                return None

            # Build rows
            rows = []
            for cache_entry, element, story in entries:
                row = {"Element": element.name, "Story": story.name}
                # Merge results_matrix (load case columns)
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

            return df

    def _get_beam_rotations_wide_dataframe(self, result_set_id: int, is_pushover: bool = False):
        """Get beam rotations in wide format matching ETDB_Functions.get_beams_plastic_hinges.

        Format: Story | Frame/Wall | Unique Name | Step Type | Hinge | Generated Hinge | Rel Dist | <LC1> | <LC2> | ... | Avg | Max | Min
        Preserves all source rows including both Max/Min step types and both Rel Dist 0/1.
        """
        import pandas as pd
        from sqlalchemy import text, or_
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

        with self.context.session() as session:
            # Check if step_type column exists (for backward compatibility with old DBs)
            try:
                has_step_type = True
                session.execute(text("SELECT step_type FROM beam_rotations LIMIT 1"))
            except Exception:
                has_step_type = False

            # Auto-detect if this is a Pushover result set
            if not is_pushover:
                rs = session.query(ResultSet).filter(ResultSet.id == result_set_id).first()
                if rs and rs.analysis_type == "Pushover":
                    is_pushover = True

            # Query all beam rotations for this result set, ordered by BeamRotation.id to preserve source order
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
                BeamRotation.id
            )

            results = query.all()
            if not results:
                return None

            # Get unique load cases in lexicographical order (TH01, TH02, ...)
            load_cases = sorted({lc.name for br, elem, story, lc in results})

            if not load_cases:
                return None

            # Build row data using composite key (element, story, hinge, rel_dist, step_type)
            # This groups by unique hinge location
            row_data = {}  # {row_key: {col_name: value, ...}}
            row_order = []  # Track order of first appearance

            for br, elem, story, lc in results:
                step_type_val = ""
                if has_step_type:
                    try:
                        step_type_val = br.step_type or ""
                    except Exception:
                        pass

                # Create composite key for unique row identification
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
                return None

            # Build DataFrame in order of first appearance
            rows = []
            for key in row_order:
                rows.append(row_data[key])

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

            return df

    # ===== PROJECT EXPORT TO EXCEL =====

    @timed
    def export_project_excel(
        self,
        options: ProjectExportExcelOptions,
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
    ) -> None:
        """Export complete project to Excel workbook with metadata."""
        exporter = ProjectExcelExporter(self.context, self.result_service, self.APP_VERSION)
        exporter.export_project_excel(options, progress_callback)

    # ===== PUSHOVER CURVES EXPORT =====

    def export_pushover_curves(
        self,
        result_set_id: int,
        output_path: Path,
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
    ) -> None:
        """Export all pushover curves for a result set to Excel."""
        CurveExporter(self.context).export_pushover_curves(
            result_set_id, output_path, progress_callback
        )

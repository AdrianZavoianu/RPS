"""Element point-scatter and element table view loaders for ProjectDetailWindow."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from config.result_config import RESULT_CONFIGS, get_config
from gui.controllers.table_builder import (
    apply_headers,
    populate_beam_rotations_table,
    populate_foundation_table,
)
from utils.error_handling import log_exception
from .common import _is_pushover_context, is_empty, set_empty_table

if TYPE_CHECKING:
    from ..window import ProjectDetailWindow
    from ..content import ContentArea


@dataclass(frozen=True)
class PointView:
    """A scatter of every element's Max and Min envelope points."""

    getter: str  # result service method taking (result_set_id, "Max" | "Min")
    title: str
    x_label: str
    noun: str  # "No {noun} data available"


# Keyed by the tree's result type; comparisons.py compares the same views across sets.
POINT_VIEWS = {
    "AllQuadRotations": PointView(
        "get_all_quad_rotations_dataset",
        "All Quad Rotations",
        "Quad Rotation (%)",
        "quad rotation",
    ),
    "AllWallShearHingeDisplacements": PointView(
        "get_all_wall_shear_hinge_displacements_dataset",
        "All Wall Shear Hinge Displacements",
        "Wall Shear Hinge U2 Plastic Displacement (mm)",
        "wall shear-hinge displacement",
    ),
    "AllBraceAxialHingeDisplacements": PointView(
        "get_all_brace_axial_hinge_displacements_dataset",
        "All Brace Axial Hinge Displacements",
        "Brace Axial Hinge U1 Plastic Displacement (mm)",
        "brace axial-hinge displacement",
    ),
    "AllColumnRotations": PointView(
        "get_all_column_rotations_dataset",
        "All Column Rotations",
        "Column Rotation (%)",
        "column rotation",
    ),
    "AllBeamRotations": PointView(
        "get_all_beam_rotations_dataset",
        "All Beam Rotations",
        "R3 Plastic Rotation (%)",
        "beam rotation",
    ),
    "AllBraceAxials": PointView(
        "get_all_brace_axials_dataset",
        "All Brace Axial Forces",
        "Brace Axial Force (kN)",
        "brace axial",
    ),
}


def load_point_view(
    window: "ProjectDetailWindow", result_set_id: int, area: "ContentArea", tree_type: str
) -> None:
    """Scatter one result set's points; pushover sets show raw points without averages."""
    view = POINT_VIEWS[tree_type]
    widget = area.all_rotations_widget
    try:
        get = getattr(window.result_service, view.getter)
        df_max, df_min = get(result_set_id, "Max"), get(result_set_id, "Min")

        if is_empty(df_max) and is_empty(df_min):
            widget.clear_data()
            area.content_title.setText(view.title)
            area.show_message(f"No {view.noun} data available")
            return

        widget.set_x_label(view.x_label)
        widget.load_dataset(df_max, df_min, show_averages=not _is_pushover_context(window))
        area.content_title.setText(view.title)

    except Exception as exc:
        widget.clear_data()
        area.show_message(f"Error loading {view.title.lower()}: {exc}", error=True)
        log_exception(exc, "Error loading data")


def load_beam_rotations_table(
    window: "ProjectDetailWindow", result_set_id: int, area: "ContentArea"
) -> None:
    """Load and display beam rotations table in wide format."""
    table = area.beam_rotations_table
    try:
        df = window.result_service.get_beam_rotations_table_dataset(result_set_id)

        if is_empty(df):
            set_empty_table(area, "Beam Rotations - R3 Plastic", "No beam rotation data available")
            area.show_message("No beam rotation data available")
            return

        table.clear()
        area.content_title.setText("Beam Rotations - R3 Plastic (%)")
        display_names = window.view_controller.apply_mapping_to_headers(
            df.columns.tolist(), result_set_id
        )
        apply_headers(table, display_names)

        config = RESULT_CONFIGS.get("BeamRotations_R3Plastic")
        color_scheme = config.color_scheme if config else "blue_orange"
        populate_beam_rotations_table(table, df, color_scheme)

    except Exception as exc:
        table.clear()
        area.show_message(f"Error loading beam rotations table: {exc}", error=True)
        log_exception(exc, "Error loading data")


def load_brace_axials_table(
    window: "ProjectDetailWindow", result_set_id: int, area: "ContentArea"
) -> None:
    """Load and display brace axial envelopes in wide table format."""
    table = area.beam_rotations_table
    try:
        df = window.result_service.get_brace_axials_table_dataset(result_set_id)

        if is_empty(df):
            set_empty_table(area, "Brace Axial Forces", "No brace axial data available")
            area.show_message("No brace axial data available")
            return

        table.clear()
        area.content_title.setText("Brace Axial Forces (kN)")
        display_names = window.view_controller.apply_mapping_to_headers(
            df.columns.tolist(), result_set_id
        )
        apply_headers(table, display_names)

        # Per-envelope summaries from get_brace_axials_table_dataset
        summary_cols = [col for col in ("Avg Max", "Avg Min", "Max", "Min") if col in df.columns]
        load_case_cols = [
            col for col in df.columns if col not in {"Story", "Brace"} and col not in summary_cols
        ]
        config = get_config("BraceAxials")
        populate_foundation_table(
            table,
            df,
            load_case_cols,
            summary_cols,
            config.color_scheme,
            decimals=config.decimal_places,
        )

    except Exception as exc:
        table.clear()
        area.show_message(f"Error loading brace axial table: {exc}", error=True)
        log_exception(exc, "Error loading data")

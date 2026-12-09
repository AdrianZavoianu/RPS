"""Comparison view loaders for ProjectDetailWindow."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from utils.error_handling import log_exception
from .common import _is_pushover_context, is_empty
from .rotations import POINT_VIEWS

if TYPE_CHECKING:
    from ..window import ProjectDetailWindow
    from ..content import ContentArea


# (direction, result type) of a comparison tree item -> the point view it compares
COMPARISON_POINT_VIEWS = {
    ("All", "QuadRotations"): "AllQuadRotations",
    ("AllWallShearHinges", "WallShearHinges"): "AllWallShearHingeDisplacements",
    ("AllBraceAxialHinges", "BraceAxialHinges"): "AllBraceAxialHingeDisplacements",
    ("AllColumns", "ColumnRotations"): "AllColumnRotations",
    ("AllBeams", "BeamRotations"): "AllBeamRotations",
}


def load_comparison_point_view(
    window: "ProjectDetailWindow", comparison_set, area: "ContentArea", tree_type: str
) -> None:
    """Scatter a point view's Max and Min points for each result set of a comparison."""
    view = POINT_VIEWS[tree_type]
    widget = area.comparison_all_rotations_widget
    try:
        area.show_comparison_rotations()
        get = getattr(window.result_service, view.getter)
        datasets = []
        for result_set_id in comparison_set.result_set_ids:
            result_set = window.data_service.get_result_set_by_id(result_set_id)
            if not result_set:
                continue
            frames = [
                frame
                for frame in (get(result_set_id, "Max"), get(result_set_id, "Min"))
                if not is_empty(frame)
            ]
            if frames:
                datasets.append((result_set.name, pd.concat(frames, ignore_index=True)))

        if not datasets:
            widget.clear_data()
            area.content_title.setText(f"{view.title} Comparison")
            area.show_message(f"No {view.noun} data available for comparison")
            return

        widget.set_x_label(view.x_label)
        widget.load_comparison_datasets(datasets)
        names = " vs ".join(name for name, _ in datasets)
        area.content_title.setText(f"{view.title} - {names} Comparison")

    except Exception as exc:
        widget.clear_data()
        area.show_message(f"Error loading {view.title.lower()} comparison: {exc}", error=True)
        log_exception(exc, "Error loading data")


def load_comparison_joint_scatter(
    window: "ProjectDetailWindow",
    comparison_set,
    result_type: str,
    area: "ContentArea",
) -> None:
    """Load and display joint results comparison scatter plot across multiple result sets."""
    from services.result_service.comparison_builder import build_all_joints_comparison
    from config.result_config import RESULT_CONFIGS

    # Cache suffix differs per joint result type (drifts are per-direction)
    cache_suffix = {
        "SoilPressures": "SoilPressures_Min",
        "VerticalDisplacements": "VerticalDisplacements_Min",
        "JointDrifts": "JointDrifts_X",
        "JointAccelerations": "JointAccelerations_X",
        "JointDisplacements": "JointDisplacements_X",
    }

    try:
        result_type_cache = (
            result_type
            if result_type in RESULT_CONFIGS
            else cache_suffix.get(result_type, f"{result_type}_Min")
        )
        config = RESULT_CONFIGS.get(result_type_cache)

        if not config:
            area.show_message(f"Unknown result type: {result_type}", error=True)
            return

        area.show_comparison_scatter()

        data_service = window.data_service

        class _ResultSetLookup:
            def __init__(self, service):
                self._service = service

            def get_by_id(self, result_set_id):
                return self._service.get_result_set_by_id(result_set_id)

        result_set_repo = _ResultSetLookup(data_service)
        datasets = build_all_joints_comparison(
            result_type=result_type_cache,
            result_set_ids=comparison_set.result_set_ids,
            config=config,
            get_dataset_func=lambda rt, rs_id: window.result_service.get_joint_dataset(
                rt, rs_id, is_pushover=_is_pushover_context(window)
            ),
            result_set_repo=result_set_repo,
        )

        if not datasets:
            area.comparison_joint_scatter_widget.clear_data()
            area.content_title.setText(f"{result_type} Comparison")
            area.show_message(f"No {result_type} data available for comparison")
            return

        area.comparison_joint_scatter_widget.load_comparison_datasets(datasets, result_type)

        result_set_names = [name for name, _, _ in datasets]
        comparison_title = f"All {result_type} - {' vs '.join(result_set_names)} Comparison"
        area.content_title.setText(f"{comparison_title}")

    except Exception as exc:
        area.comparison_joint_scatter_widget.clear_data()
        area.show_message(f"Error loading comparison joint scatter: {str(exc)}", error=True)
        log_exception(exc, "Error loading data")

"""Pushover curve view loaders."""

from __future__ import annotations

from typing import TYPE_CHECKING

from utils.error_handling import log_exception

if TYPE_CHECKING:
    from ..window import ProjectDetailWindow
    from ..content import ContentArea


def load_pushover_curve(window: "ProjectDetailWindow", case_name: str, area: "ContentArea") -> None:
    """Load and display a pushover curve."""
    try:
        # Hide other views and show the pushover curve area
        area.show_pushover_curve()

        data_service = window.data_service

        case = data_service.get_pushover_case_by_name(
            window.project_id,
            window.controller.selection.result_set_id,
            case_name,
        )

        if not case:
            area.show_message(f"Pushover case '{case_name}' not found", error=True)
            return

        curve_points = data_service.get_pushover_curve_data(case.id)

        if not curve_points:
            area.show_message(f"No data points found for '{case_name}'")
            return

        step_numbers = [pt.step_number for pt in curve_points]
        displacements = [pt.displacement for pt in curve_points]
        base_shears = [pt.base_shear for pt in curve_points]

        area.pushover_curve_view.display_curve(
            case_name=case_name,
            step_numbers=step_numbers,
            displacements=displacements,
            base_shears=base_shears,
        )

        area.content_title.setText(f"Pushover Curve: {case_name}")

    except Exception as exc:
        area.show_message(f"Error loading pushover curve: {str(exc)}", error=True)
        log_exception(exc, "Error loading data")


def load_all_pushover_curves(
    window: "ProjectDetailWindow", direction: str, area: "ContentArea"
) -> None:
    """Load and display all pushover curves for a given direction."""
    try:
        # Hide other views and show the pushover curve area
        area.show_pushover_curve()

        data_service = window.data_service

        all_cases = data_service.get_pushover_cases(window.controller.selection.result_set_id)

        direction_cases = [c for c in all_cases if c.direction == direction]

        if not direction_cases:
            area.show_message(f"No {direction} direction curves found")
            return

        curves_data = []
        for case in direction_cases:
            curve_points = data_service.get_pushover_curve_data(case.id)

            if curve_points:
                curves_data.append(
                    {
                        "case_name": case.name,
                        "displacements": [pt.displacement for pt in curve_points],
                        "base_shears": [pt.base_shear for pt in curve_points],
                    }
                )

        if not curves_data:
            area.show_message(f"No curve data found for {direction} direction")
            return

        area.pushover_curve_view.display_all_curves(curves_data)

        area.content_title.setText(f"All Pushover Curves - {direction} Direction")

    except Exception as exc:
        area.show_message(f"Error loading all pushover curves: {str(exc)}", error=True)
        log_exception(exc, "Error loading data")

"""Event handlers for ProjectDetailWindow.

This module contains handlers for browser selection changes,
comparison selection, and element comparison selection.
"""

import logging
from typing import TYPE_CHECKING

from config.result_config import format_result_type_with_unit
from utils.error_handling import log_exception

if TYPE_CHECKING:
    from .window import ProjectDetailWindow

logger = logging.getLogger(__name__)


def on_browser_selection_changed(
    window: "ProjectDetailWindow",
    result_set_id: int,
    category: str,
    result_type: str,
    direction: str,
    element_id: int = 0,
) -> None:
    """Handle browser selection changes.

    Args:
        window: ProjectDetailWindow instance
        result_set_id: ID of the selected result set
        category: Category name (e.g., "Envelopes", "Pushover")
        result_type: Result type (e.g., "Drifts", "Accelerations", "WallShears", "Curves")
        direction: Direction ('X', 'Y', 'V22', 'V33', case name for pushover)
        element_id: Element ID for element-specific results (0 for global results, -1 for all elements)
    """
    from . import view_loaders

    logger.debug(
        "on_browser_selection_changed: category=%s, result_type=%s, result_set_id=%s",
        category,
        result_type,
        result_set_id,
    )

    # Automatically switch context based on result set's analysis type
    data_service = window.data_service

    result_set = data_service.get_result_set_by_id(result_set_id) if result_set_id else None
    if result_set:
        analysis_type = getattr(result_set, "analysis_type", None)
        logger.debug("Result set %s analysis_type: %s", result_set_id, analysis_type)

        if analysis_type == "Pushover":
            logger.debug("Result set is Pushover, auto-switching to Pushover context")
            window._switch_context("Pushover")
        else:
            logger.debug("Result set is not Pushover, auto-switching to NLTHA context")
            window._switch_context("NLTHA")
    elif category == "Pushover":
        logger.debug("No result set but category is Pushover, switching to Pushover context")
        window._switch_context("Pushover")
    else:
        logger.debug("Defaulting to NLTHA context")
        window._switch_context("NLTHA")

    window.controller.update_selection(
        result_type=result_type,
        result_set_id=result_set_id,
        direction=direction,
        element_id=element_id,
    )

    # Special handling for pushover curves
    if category == "Pushover" and result_type == "Curves":
        case_name = direction  # Direction field contains the case name
        view_loaders.load_pushover_curve(window, case_name, window.content_area)
        return

    # Special handling for all pushover curves
    if category == "Pushover" and result_type == "AllCurves":
        curve_direction = direction  # Direction field contains X or Y
        view_loaders.load_all_pushover_curves(window, curve_direction, window.content_area)
        return

    if result_type and result_set_id:
        route = view_loaders.SELECTION_VIEWS.get(result_type)
        if route:
            show, load = route
            getattr(window.content_area, show)()
            load(window, result_set_id, window.content_area)
        elif result_type.startswith("MaxMin") and element_id > 0:
            window.content_area.show_maxmin()
            base_type = window._extract_base_result_type(result_type)
            view_loaders.load_element_maxmin_dataset(
                window,
                element_id,
                result_set_id,
                window.content_area,
                base_type,
            )
        elif result_type.startswith("MaxMin"):
            window.content_area.show_maxmin()
            base_type = window._extract_base_result_type(result_type)
            view_loaders.load_maxmin_dataset(window, result_set_id, window.content_area, base_type)
        elif result_type == "TimeSeriesGlobal":
            # Time series animated view with 4 plots
            # Direction is encoded as "direction:load_case_name"
            if ":" in direction:
                actual_direction, load_case_name = direction.split(":", 1)
            else:
                actual_direction = direction
                load_case_name = None
            window.controller.update_selection(load_case_name=load_case_name)
            view_loaders.load_time_series_global(
                window, actual_direction, load_case_name, window.content_area
            )
        elif element_id > 0:
            window.content_area.show_standard()
            view_loaders.load_element_dataset(
                window, element_id, result_type, direction, result_set_id, window.content_area
            )
        else:
            window.content_area.show_standard()
            view_loaders.load_standard_dataset(
                window, result_type, direction, result_set_id, window.content_area
            )
    else:
        window.content_area.content_title.setText("Select a result type")
        window.content_area.show_standard()
        window.standard_view.clear()


def on_story_selection_changed(window: "ProjectDetailWindow", story: str | None) -> None:
    """Handle the content-header story selector changing.

    The selected story is shared by the story-scoped joint plot and table views
    (drifts, accelerations), so switching between them keeps the story that was
    last picked.
    """
    from . import view_loaders

    if not story:
        return

    window.current_joint_story = story
    view_loaders.reload_story_joint_view(window, window.content_area)


def on_comparison_selected(
    window: "ProjectDetailWindow",
    comparison_set_id: int,
    result_type: str,
    direction: str,
) -> None:
    """Handle comparison set selection.

    Args:
        window: ProjectDetailWindow instance
        comparison_set_id: ID of the selected comparison set
        result_type: Result type (e.g., "Drifts", "Forces", "QuadRotations")
        direction: Direction ("X", "Y", or "All" for all rotations view)
    """
    from . import view_loaders

    try:
        data_service = window.data_service

        comparison_set = data_service.get_comparison_set_by_id(comparison_set_id)

        if not comparison_set:
            window.content_area.show_message("Error: Comparison set not found", error=True)
            return

        tree_type = view_loaders.COMPARISON_POINT_VIEWS.get((direction, result_type))
        if tree_type:
            view_loaders.load_comparison_point_view(
                window, comparison_set, window.content_area, tree_type
            )
            return

        # Check if this is "All Joints" view (soil pressures, vertical displacements, joint drifts)
        if direction == "AllJoints" and result_type in [
            "SoilPressures",
            "VerticalDisplacements",
            "JointReactions_Max",
            "JointReactions_Min",
            "JointDrifts",
            "JointAccelerations",
            "JointDisplacements",
        ]:
            view_loaders.load_comparison_joint_scatter(
                window, comparison_set, result_type, window.content_area
            )
            return

        # Load comparison dataset
        dataset = window.result_service.get_comparison_dataset(
            result_type=result_type,
            direction=direction,
            result_set_ids=comparison_set.result_set_ids,
            metric="Avg",
        )

        if not dataset:
            window.content_title.setText(f"Comparison: {result_type} {direction}")
            window.content_area.hide_story_selector()
            window.content_area.show_message("No comparison data available")
            return

        # Per-load-case breakdown for the supplementary view mode
        load_case_dataset = window.result_service.get_load_case_comparison(
            result_type=result_type,
            direction=direction,
            result_set_ids=comparison_set.result_set_ids,
        )

        # Show comparison view
        window.content_area.show_comparison()

        # Load data into comparison view
        window.comparison_view.set_dataset(dataset, load_case_dataset)

        # Build readable title with result set names and units
        result_set_names = [series.result_set_name for series in dataset.series if series.has_data]
        result_type_with_unit = format_result_type_with_unit(result_type, direction)

        if len(result_set_names) >= 2:
            comparison_title = (
                f"{result_type_with_unit} - {' vs '.join(result_set_names)} Comparison"
            )
        else:
            comparison_title = f"{result_type_with_unit} Comparison"

        window.content_title.setText(f"{comparison_title}")

        # Show status with warnings if any

    except Exception as exc:
        window.content_area.show_message(f"Error loading comparison: {str(exc)}", error=True)
        log_exception(exc, "Error loading comparison")


def on_comparison_element_selected(
    window: "ProjectDetailWindow",
    comparison_set_id: int,
    result_type: str,
    element_id: int,
    direction: str,
) -> None:
    """Handle comparison element selection.

    Args:
        window: ProjectDetailWindow instance
        comparison_set_id: ID of the selected comparison set
        result_type: Result type (e.g., "WallShears", "QuadRotations")
        element_id: ID of the element to compare
        direction: Direction (e.g., "V2", "V3") or None
    """
    try:
        data_service = window.data_service

        comparison_set = data_service.get_comparison_set_by_id(comparison_set_id)

        if not comparison_set:
            window.content_area.show_message("Error: Comparison set not found", error=True)
            return

        element = data_service.get_element_by_id(element_id)

        if not element:
            window.content_area.show_message("Error: Element not found", error=True)
            return

        # Load comparison dataset for this element
        dataset = window.result_service.get_comparison_dataset(
            result_type=result_type,
            direction=direction,
            result_set_ids=comparison_set.result_set_ids,
            metric="Avg",
            element_id=element_id,
        )

        if not dataset:
            window.content_title.setText(f"Comparison: {element.name} - {result_type}")
            window.content_area.hide_story_selector()
            window.content_area.show_message("No comparison data available")
            return

        # Per-load-case breakdown for the supplementary view mode
        load_case_dataset = window.result_service.get_load_case_comparison(
            result_type=result_type,
            direction=direction,
            result_set_ids=comparison_set.result_set_ids,
            element_id=element_id,
        )

        # Show comparison view
        window.content_area.show_comparison()

        # Load data into comparison view
        window.comparison_view.set_dataset(dataset, load_case_dataset)

        # Build readable title with result set names and units
        result_set_names = [series.result_set_name for series in dataset.series if series.has_data]
        result_type_with_unit = format_result_type_with_unit(result_type, direction)

        if len(result_set_names) >= 2:
            comparison_title = f"{element.name} - {result_type_with_unit} - {' vs '.join(result_set_names)} Comparison"
        else:
            comparison_title = f"{element.name} - {result_type_with_unit} Comparison"

        window.content_title.setText(f"{comparison_title}")

        # Show status with warnings if any

    except Exception as exc:
        window.content_area.show_message(
            f"Error loading element comparison: {str(exc)}", error=True
        )
        log_exception(exc, "Error loading comparison")

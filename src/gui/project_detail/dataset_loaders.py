"""Project detail dataset loaders and comparison handlers."""

from __future__ import annotations

from PyQt6.QtWidgets import QDialog

from . import view_loaders


def load_standard_dataset(window, result_type: str, direction: str, result_set_id: int) -> None:
    """Load and display directional results for the selected type."""
    view_loaders.load_standard_dataset(
        window, result_type, direction, result_set_id, window.content_area
    )


def load_element_dataset(
    window, element_id: int, result_type: str, direction: str, result_set_id: int
) -> None:
    """Load and display element-specific results."""
    view_loaders.load_element_dataset(
        window, element_id, result_type, direction, result_set_id, window.content_area
    )


def load_maxmin_dataset(window, result_set_id: int, base_result_type: str = "Drifts"):
    """Load and display absolute Max/Min drift results."""
    view_loaders.load_maxmin_dataset(window, result_set_id, window.content_area, base_result_type)


# -------------------------------------------------------------------------
# Project data management
# -------------------------------------------------------------------------


def create_comparison_set(window):
    """Open dialog to create a new comparison set."""
    from gui.dialogs.comparison.comparison_set_dialog import ComparisonSetDialog
    from PyQt6.QtWidgets import QMessageBox

    data_service = window.data_service
    result_sets = data_service.get_result_sets(window.project_id)

    if len(result_sets) < 2:
        QMessageBox.warning(
            window,
            "Insufficient Result Sets",
            "You need at least 2 result sets to create a comparison.\n\n"
            "Please import more result sets first.",
        )
        return

    from gui.ui_helpers import show_dialog_with_blur

    # Pass session_factory for DataAccessService usage
    dialog = ComparisonSetDialog(window.project_id, result_sets, window.context.session, window)
    if show_dialog_with_blur(dialog, window) == QDialog.DialogCode.Accepted:
        data = dialog.get_comparison_data()

        if data_service.check_comparison_set_duplicate(window.project_id, data["name"]):
            QMessageBox.warning(
                window,
                "Duplicate Name",
                f"A comparison set named '{data['name']}' already exists.\n"
                "Please choose a different name.",
            )
            return

        try:
            data_service.create_comparison_set(
                project_id=window.project_id,
                name=data["name"],
                result_set_ids=data["result_set_ids"],
                result_types=data["result_types"],
                description=data["description"],
            )

            window.session.expire_all()
            if hasattr(window, "result_service") and window.result_service:
                window.result_service.invalidate_comparison_cache()

            QMessageBox.information(
                window,
                "Comparison Set Created",
                f"Comparison set '{data['name']}' has been created successfully!",
            )

            window.load_project_data()

        except Exception as e:
            QMessageBox.critical(window, "Error", f"Failed to create comparison set:\n{str(e)}")


def get_available_result_types(window, result_sets):
    """Check which result types have data for each result set."""
    available_types = {}
    data_service = window.data_service

    for result_set in result_sets:
        types_for_set = set()

        global_types = data_service.get_available_global_types([result_set.id])
        types_for_set.update(global_types)

        element_types = data_service.get_available_element_types([result_set.id])
        for result_type in element_types:
            base_type = result_type.split("_")[0]
            types_for_set.add(base_type)

        joint_types = data_service.get_available_joint_types([result_set.id])
        for result_type in joint_types:
            types_for_set.add(result_type)
            base_type = result_type.split("_")[0]
            types_for_set.add(base_type)

        if data_service.has_time_series(result_set.id):
            types_for_set.add("TimeSeriesGlobal")

        available_types[result_set.id] = types_for_set

    return available_types


__all__ = [
    "load_standard_dataset",
    "load_element_dataset",
    "load_maxmin_dataset",
    "create_comparison_set",
    "get_available_result_types",
]

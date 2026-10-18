"""Project detail actions for managing, editing, renaming, and deleting result sets and comparison sets."""

from __future__ import annotations

import logging
from PyQt6.QtWidgets import QDialog, QMessageBox

from gui.dialogs.comparison.comparison_set_dialog import ComparisonSetDialog
from gui.dialogs.manage_results_dialog import ManageResultsDialog
from gui.dialogs.rename_dialog import RenameDialog
from gui.ui_helpers import show_dialog_with_blur

logger = logging.getLogger(__name__)


def open_manage_results(window, initial_tab: int = 0) -> None:
    """Open the comprehensive results and comparisons management dialog."""
    dialog = ManageResultsDialog(
        project_id=window.project_id,
        session_factory=window.context.session,
        parent=window,
        initial_tab=initial_tab,
    )
    show_dialog_with_blur(dialog, window)
    if dialog.has_changes:
        window.session.expire_all()
        window.result_service.invalidate_all()
        window.load_project_data()


def rename_result_set(window, result_set_id: int, current_name: str = "") -> None:
    """Prompt user to rename a result set."""
    if not current_name:
        rs = window.data_service.get_result_set_by_id(result_set_id)
        current_name = rs.name if rs else ""

    dialog = RenameDialog(
        title="Rename Result Set",
        prompt=f"Enter a new name for '{current_name}':",
        current_name=current_name,
        parent=window,
    )
    if show_dialog_with_blur(dialog, window) == QDialog.DialogCode.Accepted:
        new_name = dialog.get_new_name()
        if new_name == current_name:
            return
        try:
            window.data_service.rename_result_set(result_set_id, new_name)
            window.session.expire_all()
            window.result_service.invalidate_result_set(result_set_id)
            window.result_service.invalidate_comparison_cache()
            window.load_project_data()
        except ValueError as e:
            QMessageBox.warning(window, "Rename Failed", str(e))
        except Exception as e:
            logger.error("Failed to rename result set: %s", e)
            QMessageBox.critical(window, "Error", f"Failed to rename result set:\n{str(e)}")


def delete_result_set(window, result_set_id: int, name: str = "") -> None:
    """Prompt user and delete a result set."""
    if not name:
        rs = window.data_service.get_result_set_by_id(result_set_id)
        name = rs.name if rs else f"ID {result_set_id}"

    affected_cs = window.data_service.get_comparison_sets_using_result_set(result_set_id)

    msg = (
        f"Are you sure you want to delete result set '{name}'?\n\n"
        "This will permanently delete all associated envelopes, time-series data, and caches."
    )
    if affected_cs:
        msg += "\n\nThe following comparison set(s) will also be affected:\n"
        for cs in affected_cs:
            remaining = len(cs.result_set_ids or []) - 1
            if remaining < 2:
                msg += f"• '{cs.name}' will be DELETED (needs at least 2 result sets)\n"
            else:
                msg += f"• '{cs.name}' will be updated to remove '{name}'\n"

    confirm = QMessageBox.question(
        window,
        "Confirm Deletion",
        msg,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if confirm == QMessageBox.StandardButton.Yes:
        try:
            success = window.data_service.delete_result_set(result_set_id)
            if success:
                window.session.expire_all()
                window.result_service.invalidate_all()
                window.load_project_data()
            else:
                QMessageBox.warning(window, "Delete Failed", "Result set could not be found.")
        except Exception as e:
            logger.error("Failed to delete result set: %s", e)
            QMessageBox.critical(window, "Error", f"Failed to delete result set:\n{str(e)}")


def edit_comparison_set(window, comparison_set_id: int) -> None:
    """Open dialog to edit an existing comparison set."""
    cs = window.data_service.get_comparison_set_by_id(comparison_set_id)
    if not cs:
        QMessageBox.warning(window, "Not Found", "Comparison set could not be found.")
        return

    result_sets = window.data_service.get_result_sets(window.project_id)
    dialog = ComparisonSetDialog(
        window.project_id, result_sets, window.context.session, window, comparison_set=cs
    )
    if show_dialog_with_blur(dialog, window) == QDialog.DialogCode.Accepted:
        data = dialog.get_comparison_data()
        try:
            window.data_service.update_comparison_set(
                comparison_set_id=cs.id,
                name=data["name"],
                result_set_ids=data["result_set_ids"],
                result_types=data["result_types"],
                description=data["description"],
            )
            window.session.expire_all()
            window.result_service.invalidate_comparison_cache()
            window.load_project_data()
        except Exception as e:
            logger.error("Failed to update comparison set: %s", e)
            QMessageBox.critical(window, "Error", f"Failed to update comparison set:\n{str(e)}")


def rename_comparison_set(window, comparison_set_id: int, current_name: str = "") -> None:
    """Prompt user to rename a comparison set."""
    if not current_name:
        cs = window.data_service.get_comparison_set_by_id(comparison_set_id)
        current_name = cs.name if cs else ""

    dialog = RenameDialog(
        title="Rename Comparison Set",
        prompt=f"Enter a new name for '{current_name}':",
        current_name=current_name,
        parent=window,
    )
    if show_dialog_with_blur(dialog, window) == QDialog.DialogCode.Accepted:
        new_name = dialog.get_new_name()
        if new_name == current_name:
            return
        try:
            window.data_service.rename_comparison_set(comparison_set_id, new_name)
            window.session.expire_all()
            window.result_service.invalidate_comparison_cache()
            window.load_project_data()
        except ValueError as e:
            QMessageBox.warning(window, "Rename Failed", str(e))
        except Exception as e:
            logger.error("Failed to rename comparison set: %s", e)
            QMessageBox.critical(window, "Error", f"Failed to rename comparison set:\n{str(e)}")


def delete_comparison_set(window, comparison_set_id: int, name: str = "") -> None:
    """Prompt user and delete a comparison set."""
    if not name:
        cs = window.data_service.get_comparison_set_by_id(comparison_set_id)
        name = cs.name if cs else f"ID {comparison_set_id}"

    confirm = QMessageBox.question(
        window,
        "Confirm Deletion",
        f"Are you sure you want to delete comparison set '{name}'?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if confirm == QMessageBox.StandardButton.Yes:
        try:
            window.data_service.delete_comparison_set(comparison_set_id)
            window.session.expire_all()
            window.result_service.invalidate_comparison_cache()
            window.load_project_data()
        except Exception as e:
            logger.error("Failed to delete comparison set: %s", e)
            QMessageBox.critical(window, "Error", f"Failed to delete comparison set:\n{str(e)}")

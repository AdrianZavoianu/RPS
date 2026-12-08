"""Dialog for managing result sets and comparison sets."""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gui.design_tokens import FormStyles, PALETTE
from gui.dialogs.comparison.comparison_set_dialog import ComparisonSetDialog
from gui.dialogs.rename_dialog import RenameDialog
from gui.ui_helpers import apply_button_style, create_styled_button, show_dialog_with_blur
from services.data_access import DataAccessService, ResultSetInfo, ComparisonSetInfo

logger = logging.getLogger(__name__)


ACTION_ROW_HEIGHT = 42


def _confirm_delete(parent: QWidget, title: str, text: str) -> bool:
    """Ask before a permanent delete; Cancel is the default so Enter never deletes."""
    box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=parent)
    delete_btn = box.addButton("Delete", QMessageBox.ButtonRole.DestructiveRole)
    apply_button_style(delete_btn, "danger")
    cancel_btn = box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(cancel_btn)
    box.setEscapeButton(cancel_btn)
    box.exec()
    return box.clickedButton() is delete_btn


def _actions_cell() -> tuple[QWidget, QHBoxLayout]:
    """Transparent, right-aligned container for a row's action buttons."""
    widget = QWidget()
    widget.setObjectName("actionsCell")
    widget.setStyleSheet("QWidget#actionsCell { background: transparent; }")
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(6, 0, 6, 0)
    layout.setSpacing(6)
    layout.addStretch()
    return widget, layout


class ManageResultsDialog(QDialog):
    """Dialog to manage, edit, rename, and delete result sets and comparison sets."""

    def __init__(
        self,
        project_id: int,
        session_factory,
        parent=None,
        initial_tab: int = 0,
    ):
        super().__init__(parent)
        self.project_id = project_id
        self.session_factory = session_factory
        self.data_service = DataAccessService(session_factory)
        self.has_changes = False

        self.setWindowTitle("Manage Results & Comparisons")
        self.setModal(True)
        self.setMinimumSize(820, 520)
        self.resize(900, 580)
        self.setStyleSheet(self._dialog_stylesheet())

        self._setup_ui(initial_tab)
        self._load_all_data()

    def _dialog_stylesheet(self) -> str:
        return f"""
            {FormStyles.dialog()}

            /* The tab bar heads the page; the table is the only framed surface */
            QTabWidget::pane {{
                border: none;
                border-top: 1px solid {PALETTE['border_default']};
                border-radius: 0px;
                background-color: transparent;
                padding: 0px;
                top: -1px;
            }}
            QTabWidget > QStackedWidget, QWidget#manageTabPage {{
                background-color: transparent;
            }}
            QTabBar::tab {{
                background-color: {PALETTE['bg_tertiary']};
                color: {PALETTE['text_secondary']};
                border: 1px solid {PALETTE['border_default']};
                padding: 8px 20px;
                margin-right: 4px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-size: 13px;
                font-weight: 500;
            }}
            QTabBar::tab:selected {{
                background-color: {PALETTE['bg_secondary']};
                color: {PALETTE['accent_primary']};
                border-bottom-color: {PALETTE['bg_secondary']};
                font-weight: 600;
            }}
            QTabBar::tab:hover:!selected {{
                background-color: {PALETTE['bg_hover']};
                color: {PALETTE['text_primary']};
            }}

            QTableWidget {{
                background-color: {PALETTE['bg_secondary']};
                border: 1px solid {PALETTE['border_default']};
                border-radius: 4px;
                gridline-color: rgba(255, 255, 255, 0.05);
                font-size: 13px;
                color: {PALETTE['text_primary']};
                selection-background-color: transparent;
            }}
            QTableWidget::item {{
                padding: 6px 10px;
                border: none;
            }}
            QHeaderView::section {{
                background-color: {PALETTE['bg_tertiary']};
                color: {PALETTE['text_secondary']};
                padding: 6px 10px;
                border: none;
                border-bottom: 1px solid {PALETTE['border_default']};
                font-weight: 600;
                font-size: 12px;
            }}
        """

    def _setup_ui(self, initial_tab: int):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 16, 20, 16)
        main_layout.setSpacing(12)

        # Tabs
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs, stretch=1)

        # Tab 1: Result Sets
        self.rs_tab = QWidget()
        self.rs_tab.setObjectName("manageTabPage")
        self._setup_result_sets_tab(self.rs_tab)
        self.tabs.addTab(self.rs_tab, "Result Sets")

        # Tab 2: Comparison Sets
        self.cs_tab = QWidget()
        self.cs_tab.setObjectName("manageTabPage")
        self._setup_comparison_sets_tab(self.cs_tab)
        self.tabs.addTab(self.cs_tab, "Comparison Sets")

        self.tabs.setCurrentIndex(initial_tab)

        # Bottom buttons
        bottom_layout = QHBoxLayout()
        bottom_layout.addStretch()

        close_btn = create_styled_button("Done", "primary", "md")
        close_btn.clicked.connect(self.accept)
        bottom_layout.addWidget(close_btn)

        main_layout.addLayout(bottom_layout)

    def _setup_result_sets_tab(self, parent: QWidget):
        layout = QVBoxLayout(parent)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(8)

        # Helper info
        info_label = QLabel(
            "Result sets contain analysis results imported from ETABS. Deleting a result set permanently removes its raw data and cache."
        )
        info_label.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 12px;")
        layout.addWidget(info_label)

        # Table
        self.rs_table = QTableWidget()
        self.rs_table.setColumnCount(4)
        self.rs_table.setHorizontalHeaderLabels(["Name", "Type", "Created", "Actions"])
        self.rs_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.rs_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.rs_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self.rs_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.rs_table.setColumnWidth(3, 190)
        self.rs_table.verticalHeader().setVisible(False)
        # Rows tall enough for the small action buttons in the last column
        self.rs_table.verticalHeader().setDefaultSectionSize(ACTION_ROW_HEIGHT)
        self.rs_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        layout.addWidget(self.rs_table)

    def _setup_comparison_sets_tab(self, parent: QWidget):
        layout = QVBoxLayout(parent)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(8)

        # Action bar
        top_bar = QHBoxLayout()
        info_label = QLabel(
            "Comparison sets show combined plots comparing two or more result sets side-by-side."
        )
        info_label.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 12px;")
        top_bar.addWidget(info_label)
        top_bar.addStretch()

        create_cs_btn = create_styled_button("+ Create Comparison", "primary", "sm")
        create_cs_btn.clicked.connect(self._create_comparison_set)
        top_bar.addWidget(create_cs_btn)
        layout.addLayout(top_bar)

        # Table
        self.cs_table = QTableWidget()
        self.cs_table.setColumnCount(5)
        self.cs_table.setHorizontalHeaderLabels(
            ["Name", "Compared Sets", "Result Types", "Description", "Actions"]
        )
        self.cs_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.cs_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.cs_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self.cs_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.cs_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.cs_table.setColumnWidth(4, 250)
        self.cs_table.verticalHeader().setVisible(False)
        self.cs_table.verticalHeader().setDefaultSectionSize(ACTION_ROW_HEIGHT)
        self.cs_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        layout.addWidget(self.cs_table)

    def _load_all_data(self):
        self._load_result_sets()
        self._load_comparison_sets()

    def _load_result_sets(self):
        result_sets = self.data_service.get_result_sets(self.project_id)
        self.tabs.setTabText(0, f"Result Sets ({len(result_sets)})")
        self.rs_table.setRowCount(len(result_sets))

        for row, rs in enumerate(result_sets):
            # Name
            name_item = QTableWidgetItem(rs.name)
            name_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            name_item.setForeground(Qt.GlobalColor.white)
            self.rs_table.setItem(row, 0, name_item)

            # Analysis Type
            type_item = QTableWidgetItem(getattr(rs, "analysis_type", "NLTHA") or "NLTHA")
            type_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.rs_table.setItem(row, 1, type_item)

            # Created date
            created_str = (
                rs.created_at.strftime("%Y-%m-%d %H:%M")
                if hasattr(rs, "created_at") and rs.created_at
                else "—"
            )
            created_item = QTableWidgetItem(created_str)
            created_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.rs_table.setItem(row, 2, created_item)

            # Actions
            actions_widget, actions_layout = _actions_cell()

            rename_btn = create_styled_button("Rename", "ghost", "sm")
            rename_btn.clicked.connect(lambda _, r=rs: self._rename_result_set(r))
            actions_layout.addWidget(rename_btn)

            delete_btn = create_styled_button("Delete", "danger_outline", "sm")
            delete_btn.clicked.connect(lambda _, r=rs: self._delete_result_set(r))
            actions_layout.addWidget(delete_btn)

            self.rs_table.setCellWidget(row, 3, actions_widget)

    def _load_comparison_sets(self):
        comparison_sets = self.data_service.get_comparison_sets(self.project_id)
        result_sets = self.data_service.get_result_sets(self.project_id)
        rs_names = {rs.id: rs.name for rs in result_sets}

        self.tabs.setTabText(1, f"Comparison Sets ({len(comparison_sets)})")
        self.cs_table.setRowCount(len(comparison_sets))

        for row, cs in enumerate(comparison_sets):
            # Name
            name_item = QTableWidgetItem(cs.name)
            name_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            name_item.setForeground(Qt.GlobalColor.white)
            self.cs_table.setItem(row, 0, name_item)

            # Compared sets
            compared_names = [
                rs_names.get(rs_id, f"ID {rs_id}") for rs_id in (cs.result_set_ids or [])
            ]
            compared_item = QTableWidgetItem(", ".join(compared_names) if compared_names else "—")
            compared_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.cs_table.setItem(row, 1, compared_item)

            # Result types
            types_list = cs.result_types or []
            if len(types_list) <= 3:
                types_str = ", ".join(types_list)
            else:
                types_str = f"{', '.join(types_list[:3])} (+{len(types_list) - 3} more)"
            types_item = QTableWidgetItem(types_str if types_list else "—")
            types_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.cs_table.setItem(row, 2, types_item)

            # Description
            desc_item = QTableWidgetItem(cs.description or "—")
            desc_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.cs_table.setItem(row, 3, desc_item)

            # Actions
            actions_widget, actions_layout = _actions_cell()

            edit_btn = create_styled_button("Edit", "ghost", "sm")
            edit_btn.clicked.connect(lambda _, c=cs: self._edit_comparison_set(c))
            actions_layout.addWidget(edit_btn)

            rename_btn = create_styled_button("Rename", "ghost", "sm")
            rename_btn.clicked.connect(lambda _, c=cs: self._rename_comparison_set(c))
            actions_layout.addWidget(rename_btn)

            delete_btn = create_styled_button("Delete", "danger_outline", "sm")
            delete_btn.clicked.connect(lambda _, c=cs: self._delete_comparison_set(c))
            actions_layout.addWidget(delete_btn)

            self.cs_table.setCellWidget(row, 4, actions_widget)

    # =========================================================================
    # Result Set Actions
    # =========================================================================

    def _rename_result_set(self, rs: ResultSetInfo):
        dialog = RenameDialog(
            title="Rename Result Set",
            prompt=f"Enter a new name for '{rs.name}':",
            current_name=rs.name,
            parent=self,
        )
        if show_dialog_with_blur(dialog, self) == QDialog.DialogCode.Accepted:
            new_name = dialog.get_new_name()
            if new_name == rs.name:
                return
            try:
                self.data_service.rename_result_set(rs.id, new_name)
                self._invalidate_caches(rs.id)
                self.has_changes = True
                self._load_all_data()
            except ValueError as e:
                QMessageBox.warning(self, "Rename Failed", str(e))
            except Exception as e:
                logger.error("Failed to rename result set: %s", e)
                QMessageBox.critical(self, "Error", f"Failed to rename result set:\n{str(e)}")

    def _delete_result_set(self, rs: ResultSetInfo):
        affected_cs = self.data_service.get_comparison_sets_using_result_set(rs.id)

        msg = (
            f"Are you sure you want to delete result set '{rs.name}'?\n\n"
            "This will permanently delete all associated envelopes, time-series data, and caches."
        )

        if affected_cs:
            msg += "\n\nThe following comparison set(s) will also be affected:\n"
            for cs in affected_cs:
                remaining_count = len(cs.result_set_ids or []) - 1
                if remaining_count < 2:
                    msg += f"• '{cs.name}' will be DELETED (needs at least 2 result sets)\n"
                else:
                    msg += f"• '{cs.name}' will be updated to remove '{rs.name}'\n"

        if _confirm_delete(self, "Delete Result Set", msg):
            try:
                success = self.data_service.delete_result_set(rs.id)
                if success:
                    self._invalidate_caches(rs.id)
                    self.has_changes = True
                    self._load_all_data()
                else:
                    QMessageBox.warning(self, "Delete Failed", "Result set could not be found.")
            except Exception as e:
                logger.error("Failed to delete result set: %s", e)
                QMessageBox.critical(self, "Error", f"Failed to delete result set:\n{str(e)}")

    # =========================================================================
    # Comparison Set Actions
    # =========================================================================

    def _create_comparison_set(self):
        result_sets = self.data_service.get_result_sets(self.project_id)
        if len(result_sets) < 2:
            QMessageBox.warning(
                self,
                "Insufficient Result Sets",
                "You need at least 2 result sets to create a comparison.\n\n"
                "Please import more result sets first.",
            )
            return

        dialog = ComparisonSetDialog(self.project_id, result_sets, self.session_factory, self)
        if show_dialog_with_blur(dialog, self) == QDialog.DialogCode.Accepted:
            data = dialog.get_comparison_data()
            try:
                self.data_service.create_comparison_set(
                    project_id=self.project_id,
                    name=data["name"],
                    result_set_ids=data["result_set_ids"],
                    result_types=data["result_types"],
                    description=data["description"],
                )
                self._invalidate_comparison_caches()
                self.has_changes = True
                self._load_comparison_sets()
            except Exception as e:
                logger.error("Failed to create comparison set: %s", e)
                QMessageBox.critical(self, "Error", f"Failed to create comparison set:\n{str(e)}")

    def _edit_comparison_set(self, cs: ComparisonSetInfo):
        result_sets = self.data_service.get_result_sets(self.project_id)
        dialog = ComparisonSetDialog(
            self.project_id, result_sets, self.session_factory, self, comparison_set=cs
        )
        if show_dialog_with_blur(dialog, self) == QDialog.DialogCode.Accepted:
            data = dialog.get_comparison_data()
            try:
                self.data_service.update_comparison_set(
                    comparison_set_id=cs.id,
                    name=data["name"],
                    result_set_ids=data["result_set_ids"],
                    result_types=data["result_types"],
                    description=data["description"],
                )
                self._invalidate_comparison_caches()
                self.has_changes = True
                self._load_comparison_sets()
            except Exception as e:
                logger.error("Failed to update comparison set: %s", e)
                QMessageBox.critical(self, "Error", f"Failed to update comparison set:\n{str(e)}")

    def _rename_comparison_set(self, cs: ComparisonSetInfo):
        dialog = RenameDialog(
            title="Rename Comparison Set",
            prompt=f"Enter a new name for '{cs.name}':",
            current_name=cs.name,
            parent=self,
        )
        if show_dialog_with_blur(dialog, self) == QDialog.DialogCode.Accepted:
            new_name = dialog.get_new_name()
            if new_name == cs.name:
                return
            try:
                self.data_service.rename_comparison_set(cs.id, new_name)
                self._invalidate_comparison_caches()
                self.has_changes = True
                self._load_comparison_sets()
            except ValueError as e:
                QMessageBox.warning(self, "Rename Failed", str(e))
            except Exception as e:
                logger.error("Failed to rename comparison set: %s", e)
                QMessageBox.critical(self, "Error", f"Failed to rename comparison set:\n{str(e)}")

    def _delete_comparison_set(self, cs: ComparisonSetInfo):
        if _confirm_delete(
            self,
            "Delete Comparison Set",
            f"Are you sure you want to delete comparison set '{cs.name}'?",
        ):
            try:
                self.data_service.delete_comparison_set(cs.id)
                self._invalidate_comparison_caches()
                self.has_changes = True
                self._load_comparison_sets()
            except Exception as e:
                logger.error("Failed to delete comparison set: %s", e)
                QMessageBox.critical(self, "Error", f"Failed to delete comparison set:\n{str(e)}")

    # =========================================================================
    # Cache Invalidation Helpers
    # =========================================================================

    def _invalidate_caches(self, result_set_id: int):
        parent = self.parent()
        if parent and hasattr(parent, "result_service") and parent.result_service:
            try:
                parent.result_service.invalidate_result_set(result_set_id)
                parent.result_service.invalidate_comparison_cache()
            except Exception as e:
                logger.debug("Error invalidating cache: %s", e)

    def _invalidate_comparison_caches(self):
        parent = self.parent()
        if parent and hasattr(parent, "result_service") and parent.result_service:
            try:
                parent.result_service.invalidate_comparison_cache()
            except Exception as e:
                logger.debug("Error invalidating comparison cache: %s", e)

"""Comprehensive export dialog."""

from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QGroupBox,
    QCheckBox,
    QFileDialog,
    QMessageBox,
    QProgressBar,
    QApplication,
)
from PyQt6.QtCore import QStandardPaths
from pathlib import Path
from datetime import datetime
from typing import Dict, List

from gui.components.export_selectors import ResultSetSelector, ResultTypeSelector
from services.export.discovery import ExportDiscoveryService
from services.data_access import DataAccessService
from gui.design_tokens import FormStyles
from gui.ui_helpers import create_styled_button
from gui.styles import COLORS
from utils.error_handling import format_failures

from .comprehensive_worker import ComprehensiveExportWorker


class ComprehensiveExportDialog(QDialog):
    """Comprehensive export dialog for exporting multiple result types.

    Exports all results by default with ability to filter specific types.
    Works independently of current browser selection.

    Args:
        context: ProjectContext instance
        result_service: ResultDataService instance
        current_result_set_id: ID of current result set
        project_name: Project name for filename
        analysis_context: 'NLTHA' or 'Pushover' - filters what result types to show
        parent: Parent widget
    """

    def __init__(
        self,
        context,
        result_service,
        current_result_set_id,
        project_name,
        analysis_context="NLTHA",
        parent=None,
    ):
        super().__init__(parent)

        self.context = context
        self.result_service = result_service
        self.current_result_set_id = current_result_set_id
        self.project_name = project_name
        self.analysis_context = analysis_context  # 'NLTHA' or 'Pushover'
        self.discovery_service = ExportDiscoveryService(self.context.session)

        # Discovered result types (populated on init)
        self.available_types: Dict[str, List[str]] = {
            "global": [],  # ['Drifts_X', 'Drifts_Y', 'Accelerations_X', ...]
            "element": [],  # ['WallShears_V2', 'QuadRotations', ...]
            "joint": [],  # ['SoilPressures', 'VerticalDisplacements']
        }

        # Available result sets (populated on init)
        self.available_result_sets = []  # List of (id, name) tuples

        # Set window title based on context
        title = (
            f"Export {self.analysis_context} Results" if self.analysis_context else "Export Results"
        )
        self.setWindowTitle(title)
        self.setMinimumSize(750, 400)
        self.setStyleSheet(FormStyles.dialog())

        # Default output folder
        self.output_folder = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        )

        # Discover available result sets and types from cache
        self._discover_result_sets()
        self._discover_result_types()

        # Check if we have any result sets for this context
        if not self.available_result_sets:
            from PyQt6.QtWidgets import QMessageBox

            context_name = self.analysis_context if self.analysis_context else "analysis"
            QMessageBox.warning(
                parent,
                f"No {context_name} Data",
                f"No {context_name} result sets found in this project.\n\n"
                f"Please import {context_name} data first.",
            )
            # Set a flag to close immediately
            self._no_data = True
        else:
            self._no_data = False

        self._setup_ui()
        self._apply_styling()

        # Auto-fit window height to content after UI is built
        self._auto_fit_height()

    def exec(self):
        """Override exec to reject immediately if no data."""
        if self._no_data:
            return QDialog.DialogCode.Rejected
        return super().exec()

    def _discover_result_sets(self):
        """Query database to find result sets matching the analysis context.

        - NLTHA context: Only shows result sets where analysis_type != 'Pushover'
        - Pushover context: Only shows result sets where analysis_type == 'Pushover'
        """
        discovered_sets = self.discovery_service.discover_result_sets(
            project_name=self.context.name, analysis_context=self.analysis_context
        )
        self.available_result_sets = [(rs.id, rs.name) for rs in discovered_sets]

    def _discover_result_types(self):
        """Query cache to find all result types with data across ALL result sets of this analysis type.

        Note: Cache stores base types (e.g., "Drifts"). We'll show only base types
        in the UI, and export will automatically include all directions for each type.

        Filters result types based on analysis_context:
        - NLTHA: Shows only cache-based results (Drifts, Forces, etc.) from NLTHA result sets
        - Pushover: Shows Curves + pushover global/element/joint results from Pushover result sets
        """
        result_set_ids = [rs_id for rs_id, _ in self.available_result_sets]
        types = self.discovery_service.discover_result_types(
            result_set_ids=result_set_ids, analysis_context=self.analysis_context
        )

        self.available_types["global"] = types.global_types
        self.available_types["element"] = types.element_types
        self.available_types["joint"] = types.joint_types

    def _setup_ui(self):
        """Build dialog UI with vertical layout."""
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        # Info label
        total_types = (
            len(self.available_types["global"])
            + len(self.available_types["element"])
            + len(self.available_types["joint"])
        )
        total_sets = len(self.available_result_sets)

        context_name = self.analysis_context if self.analysis_context else "analysis"
        info_label = QLabel(
            f"{total_sets} {context_name} result set(s) with {total_types} result type(s)."
        )
        info_label.setWordWrap(True)
        info_label.setStyleSheet(f"color: {COLORS['muted']}; font-size: 13px; margin-bottom: 8px;")
        layout.addWidget(info_label)

        # Two-column layout: Result Types (left, full height) | Right column (stacked sections)
        columns_layout = QHBoxLayout()
        columns_layout.setSpacing(12)

        # LEFT COLUMN: Result Types (full height)
        left_column = QVBoxLayout()
        left_column.setSpacing(0)

        result_types_group = QGroupBox("Result Types to Export")
        result_types_layout = QVBoxLayout()
        result_types_layout.setContentsMargins(0, 4, 0, 0)
        result_types_layout.setSpacing(6)

        rt_actions = QHBoxLayout()
        rt_all_btn = create_styled_button("All", "secondary", "sm")
        rt_all_btn.clicked.connect(lambda: self._set_result_types_checked(True))
        rt_none_btn = create_styled_button("None", "secondary", "sm")
        rt_none_btn.clicked.connect(lambda: self._set_result_types_checked(False))
        rt_actions.addWidget(rt_all_btn)
        rt_actions.addWidget(rt_none_btn)
        rt_actions.addStretch()
        result_types_layout.addLayout(rt_actions)

        self.type_selector = ResultTypeSelector(self.available_types)
        result_types_layout.addWidget(self.type_selector)

        result_types_group.setLayout(result_types_layout)
        left_column.addWidget(result_types_group)

        columns_layout.addLayout(left_column, 40)  # 40% width for result types

        # RIGHT COLUMN: Result Sets + Export Options + Output (stacked vertically)
        right_column = QVBoxLayout()
        right_column.setSpacing(12)

        # Result Sets selector (compact)
        result_sets_group = QGroupBox("Result Sets to Export")
        result_sets_layout = QVBoxLayout()
        result_sets_layout.setContentsMargins(0, 4, 0, 0)
        result_sets_layout.setSpacing(4)

        # Quick actions for result sets
        rs_actions = QHBoxLayout()
        rs_all_btn = create_styled_button("All", "secondary", "sm")
        rs_all_btn.clicked.connect(lambda: self._set_result_sets_checked(True))
        rs_none_btn = create_styled_button("None", "secondary", "sm")
        rs_none_btn.clicked.connect(lambda: self._set_result_sets_checked(False))
        rs_actions.addWidget(rs_all_btn)
        rs_actions.addWidget(rs_none_btn)
        rs_actions.addStretch()
        result_sets_layout.addLayout(rs_actions)

        self.result_set_selector = ResultSetSelector(self.available_result_sets)
        result_sets_layout.addWidget(self.result_set_selector)

        result_sets_group.setLayout(result_sets_layout)
        right_column.addWidget(result_sets_group)

        # Export format options
        format_group = QGroupBox("Export Options")
        format_group.setObjectName("exportOptionsGroup")
        format_layout = QVBoxLayout()
        format_layout.setContentsMargins(0, 4, 0, 0)
        format_layout.setSpacing(8)

        # Excel format
        excel_row = QHBoxLayout()
        self.excel_radio = QRadioButton("Excel (.xlsx)")
        self.excel_radio.setChecked(True)
        self.excel_radio.toggled.connect(self._on_format_changed)
        excel_row.addWidget(self.excel_radio)
        excel_row.addStretch()
        format_layout.addLayout(excel_row)

        # CSV format
        csv_row = QHBoxLayout()
        self.csv_radio = QRadioButton("CSV (.csv)")
        csv_row.addWidget(self.csv_radio)
        csv_row.addStretch()
        format_layout.addLayout(csv_row)

        # Combine mode (Excel only)
        self.combine_check = QCheckBox("Combine all into single Excel file")
        self.combine_check.setChecked(False)
        self.combine_check.setToolTip(
            "Create one .xlsx workbook with all result sets combined (Excel only)"
        )
        format_layout.addWidget(self.combine_check)

        # Info label about default behavior
        per_set_info = QLabel("Default: One Excel file per result set (each with multiple sheets)")
        per_set_info.setStyleSheet(f"color: {COLORS['muted']}; font-size: 11px; margin-left: 20px;")
        format_layout.addWidget(per_set_info)

        format_group.setLayout(format_layout)
        right_column.addWidget(format_group)

        # Output location
        output_group = QGroupBox("Output Location")
        output_layout = QVBoxLayout()
        output_layout.setContentsMargins(0, 4, 0, 0)
        output_layout.setSpacing(8)

        # Folder selection
        folder_layout = QHBoxLayout()
        folder_layout.setSpacing(8)

        self.folder_edit = QLineEdit()
        self.folder_edit.setText(str(self.output_folder))
        self.folder_edit.setReadOnly(True)
        folder_layout.addWidget(self.folder_edit)

        browse_btn = create_styled_button("Browse...", "secondary", "sm")
        browse_btn.clicked.connect(self._browse_folder)
        folder_layout.addWidget(browse_btn)

        output_layout.addLayout(folder_layout)

        # Filename preview
        self.filename_preview = QLabel()
        self.filename_preview.setStyleSheet(
            f"color: {COLORS['text']}; font-size: 13px; font-weight: 600; margin-top: 8px;"
        )
        self.filename_preview.setWordWrap(True)
        output_layout.addWidget(self.filename_preview)

        output_group.setLayout(output_layout)
        right_column.addWidget(output_group)

        right_column.addStretch()  # Push content to top

        columns_layout.addLayout(right_column, 60)  # 60% width for options

        layout.addLayout(columns_layout)

        # Update filename preview when options change
        self.excel_radio.toggled.connect(self._update_filename_preview)
        self.combine_check.toggled.connect(self._update_filename_preview)
        self._update_filename_preview()

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"color: {COLORS['muted']}; font-size: 13px;")
        self.status_label.setVisible(False)
        layout.addWidget(self.status_label)

        # Buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        cancel_btn = create_styled_button("Cancel", "secondary", "md")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)

        export_btn = create_styled_button("Export", "primary", "md")
        export_btn.clicked.connect(self._start_export)
        button_layout.addWidget(export_btn)

        layout.addLayout(button_layout)

    def _set_result_types_checked(self, checked: bool):
        self.type_selector.set_all(checked)

    def _set_result_sets_checked(self, checked: bool):
        self.result_set_selector.set_all(checked)

    def _get_selected_result_set_ids(self) -> List[int]:
        return self.result_set_selector.selected_ids()

    def _get_selected_result_types(self) -> List[str]:
        """Get list of checked result types from checkbox groups.

        Expands base types (e.g., "Drifts") to include all directions
        (e.g., "Drifts_X", "Drifts_Y") for export service.

        Special handling for "Curves" which doesn't need expansion.
        """
        from config.result_config import RESULT_CONFIGS

        selected_base_types = self.type_selector.selected_base_types()

        # Expand base types to include all directions
        expanded_types = []
        for base_type in selected_base_types:
            # Special case: "Curves" doesn't need expansion
            if base_type == "Curves":
                expanded_types.append(base_type)
                continue

            # Check if this is a global result type that needs direction expansion
            if base_type in self.available_types["global"]:
                # Find all directional variants in RESULT_CONFIGS
                found_variant = False
                for config_key in RESULT_CONFIGS.keys():
                    # Match base_type_X, base_type_Y patterns
                    if config_key.startswith(f"{base_type}_"):
                        expanded_types.append(config_key)
                        found_variant = True

                # If no directional variants found, use base type as-is
                if not found_variant:
                    expanded_types.append(base_type)
            elif base_type in self.available_types["element"]:
                # Element type - need to expand with directions if applicable
                # Use DataAccessService to get full type names
                result_set_ids = [rs_id for rs_id, _ in self.available_result_sets]
                data_service = DataAccessService(self.context.session)
                element_full_types = data_service.get_available_types(result_set_ids).element_types

                # Find all variants of this base type
                for full_type in element_full_types:
                    if full_type.startswith(base_type):
                        expanded_types.append(full_type)
            elif base_type in self.available_types["joint"]:
                # Joint type - need to expand with suffix (_Min, _Ux, _Uy, _Uz)
                # Use DataAccessService to get full type names
                result_set_ids = [rs_id for rs_id, _ in self.available_result_sets]
                data_service = DataAccessService(self.context.session)
                joint_full_types = data_service.get_available_types(result_set_ids).joint_types

                # Find all variants of this base type
                for full_type in joint_full_types:
                    if full_type.startswith(base_type):
                        expanded_types.append(full_type)

        return expanded_types

    def _on_format_changed(self):
        """Handle format radio button change."""
        is_excel = self.excel_radio.isChecked()
        self.combine_check.setEnabled(is_excel)
        if not is_excel:
            self.combine_check.setChecked(False)

    def _browse_folder(self):
        """Open folder browser to select output location."""
        folder = QFileDialog.getExistingDirectory(
            self, "Select Output Folder", str(self.output_folder), QFileDialog.Option.ShowDirsOnly
        )

        if folder:
            self.output_folder = Path(folder)
            self.folder_edit.setText(str(self.output_folder))
            self._update_filename_preview()

    def _update_filename_preview(self):
        """Update filename preview based on current options."""
        is_combined = self.combine_check.isChecked() and self.excel_radio.isChecked()
        is_excel = self.excel_radio.isChecked()

        if is_combined:
            # Single file with all result sets combined
            filename = self._build_combined_filename()
            self.filename_preview.setText(f"File: {filename}")
        elif is_excel:
            # One Excel file per result set (default)
            num_sets = len(self._get_selected_result_set_ids())
            self.filename_preview.setText(
                f"{num_sets} files: <ResultSet>_{self.analysis_context}_Results_<timestamp>.xlsx"
            )
        else:
            # CSV: One file per result type per result set
            selected_count = len(self._get_selected_result_types()) * len(
                self._get_selected_result_set_ids()
            )
            self.filename_preview.setText(
                f"{selected_count} files: <ResultSet>_{self.analysis_context}_<ResultType>_<timestamp>.csv"
            )

    def _build_combined_filename(self) -> str:
        """Build filename for combined export."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{self.project_name}_{self.analysis_context}_AllResults_{timestamp}.xlsx"

    def _start_export(self):
        """Start comprehensive export process."""
        selected_types = self._get_selected_result_types()

        if not selected_types:
            QMessageBox.warning(
                self, "No Results Selected", "Please select at least one result type to export."
            )
            return

        # Get selected result sets
        selected_result_set_ids = self._get_selected_result_set_ids()

        if not selected_result_set_ids:
            QMessageBox.warning(
                self, "No Result Sets Selected", "Please select at least one result set to export."
            )
            return

        # Show progress
        self.progress_bar.setVisible(True)
        self.status_label.setVisible(True)

        # Determine export mode
        is_combined = self.combine_check.isChecked() and self.excel_radio.isChecked()
        format_type = "excel" if self.excel_radio.isChecked() else "csv"

        # Build output paths using selected folder
        if is_combined:
            output_file = self.output_folder / self._build_combined_filename()
            output_folder = None
        else:
            output_folder = (
                self.output_folder
                / f"{self.project_name}_{self.analysis_context}_Export_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            )
            output_file = None

        # Start worker with multiple result sets
        self.worker = ComprehensiveExportWorker(
            context=self.context,
            result_service=self.result_service,
            result_set_ids=selected_result_set_ids,
            result_types=selected_types,
            format_type=format_type,
            is_combined=is_combined,
            output_file=output_file,
            output_folder=output_folder,
            analysis_context=self.analysis_context,
        )

        self.worker.progress.connect(self._on_progress)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()

    def _on_progress(self, message: str, current: int, total: int):
        """Handle progress update."""
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(current)
        self.status_label.setText(message)

    def _on_finished(self, success: bool, message: str, output_path: str, errors: list):
        """Handle export completion; failed items keep the dialog open."""
        self.progress_bar.setVisible(False)
        self.status_label.setVisible(False)

        failures = format_failures(errors)
        if success and not errors:
            QMessageBox.information(
                self, "Export Complete", f"{message}\n\nSaved to:\n{output_path}"
            )
            self.accept()
        elif success:
            QMessageBox.warning(
                self,
                "Export Finished with Errors",
                f"{message}\n\nSaved to:\n{output_path}\n\n{failures}",
            )
        else:
            QMessageBox.critical(self, "Export Failed", f"{message}\n\n{failures}".rstrip())

    def _apply_styling(self):
        """Apply GMP design system styling matching folder import dialog."""
        # Apply group box styling
        for widget in self.findChildren(QGroupBox):
            widget.setStyleSheet(self._groupbox_style())

        # Apply checkbox styling for standalone options
        checkbox_style = self._checkbox_style()
        for widget in self.findChildren(QCheckBox):
            widget.setStyleSheet(checkbox_style)
        # The standalone option lines up with the format radios, not with list rows
        self.combine_check.setStyleSheet(
            checkbox_style + "QCheckBox::indicator { margin-left: 0px; }"
        )

        # Apply progress bar styling
        self.progress_bar.setStyleSheet(FormStyles.progress_bar())

    @staticmethod
    def _groupbox_style() -> str:
        """GroupBox style matching folder import dialog."""
        base = FormStyles.group_box()
        extras = """
            /* Remove black background for Export Options group */
            QGroupBox#exportOptionsGroup {
                background-color: transparent;
                border: none;
            }
            QGroupBox#exportOptionsGroup QRadioButton,
            QGroupBox#exportOptionsGroup QCheckBox {
                background-color: transparent;
            }
        """
        return base + extras

    @staticmethod
    def _checkbox_style() -> str:
        return FormStyles.checkbox(indent=False)

    def _auto_fit_height(self):
        """Set a reasonable default height for the scroll layouts."""
        screen = QApplication.primaryScreen()
        default_height = 720
        if screen:
            max_height = int(screen.availableGeometry().height() * 0.85)
            default_height = min(default_height, max_height)
        self.resize(self.width(), default_height)

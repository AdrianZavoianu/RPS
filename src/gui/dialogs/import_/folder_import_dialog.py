"""Folder import dialog with progress tracking."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set

from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QComboBox,
    QRadioButton,
    QButtonGroup,
)

from gui.dialogs.import_.close_guard import CloseGuard
from gui.styles import COLORS
from gui.design_tokens import FormStyles
from gui.ui_helpers import create_styled_button
from gui.components.load_case_checklist import LoadCaseChecklist
from processing.import_preparation import PrescanResult
from processing.import_stats import FolderImportResult, ImportIssue, ImportOutcome, SkipReason
from services.project_service import (
    ProjectContext,
    ensure_project_context,
    get_project_context,
    result_set_exists,
    get_result_sets_for_project,
)
from .folder_import_workers import LoadCaseScanWorker, FolderImportWorker

EXCEL_PATTERNS: Sequence[str] = ("*.xlsx", "*.xls")


logger = logging.getLogger(__name__)

# Record counts of a folder import (DataImporter stats keys), in reading order
COUNT_LABELS: Dict[str, str] = {
    "drifts": "Story drifts",
    "accelerations": "Story accelerations",
    "forces": "Story forces",
    "displacements": "Floor displacements",
    "pier_forces": "Pier forces",
    "column_forces": "Column forces",
    "column_axials": "Column axials",
    "brace_axials": "Brace axials",
    "column_rotations": "Column rotations",
    "beam_rotations": "Beam rotations",
    "wall_shear_hinges": "Wall shear hinges",
    "brace_axial_hinges": "Brace axial hinges",
    "quad_rotations": "Quad rotations",
    "soil_pressures": "Soil pressures",
    "vertical_displacements": "Vertical displacements",
    "joint_reactions": "Joint reactions",
    "joint_drifts": "Joint drifts",
    "joint_displacements": "Joint displacements",
    "joint_accelerations": "Joint accelerations",
}

SKIP_REASON_TEXT: Dict[SkipReason, str] = {
    SkipReason.UNREADABLE: "the workbook could not be read (see the errors below)",
    SkipReason.NO_RECOGNISED_SHEET: "no sheet RPS imports",
    SkipReason.NO_LOAD_CASES: "no load case could be read from its importable sheets",
    SkipReason.NO_SELECTED_LOAD_CASES: (
        "none of its load cases was ticked, or each one was taken from another workbook "
        "or kept from the existing data"
    ),
}

OUTCOME_COLORS: Dict[ImportOutcome, str] = {
    ImportOutcome.COMPLETED: COLORS["success"],
    ImportOutcome.COMPLETED_WITH_ERRORS: COLORS["warning"],
    ImportOutcome.NOTHING_IMPORTED: COLORS["danger"],
}


def format_issue(issue: ImportIssue) -> str:
    """One error in full: workbook, sheet when known, message."""
    where = f"{issue.file} / {issue.sheet}" if issue.sheet else issue.file
    return f"{where}: {issue.message}"


def import_outcome_heading(result: FolderImportResult) -> str:
    if result.outcome is ImportOutcome.COMPLETED:
        return "Import completed."
    if result.outcome is ImportOutcome.COMPLETED_WITH_ERRORS:
        return f"Import completed with {len(result.errors)} error(s)."
    return "Nothing was imported."


def format_import_summary(result: FolderImportResult, result_set_name: Optional[str]) -> str:
    """The completion message: outcome, every non-zero count, skipped workbooks, errors."""
    lines = [import_outcome_heading(result)]
    if result.project is not None:
        lines.append(f"Project: {result.project}, result set: {result_set_name}")
    lines.append(f"Workbooks imported: {result.files_processed} of {result.files_total}")
    if result.project_id is not None:
        lines.append(
            f"The project now holds {result.project_load_cases} load case(s) "
            f"and {result.project_stories} story(ies)."
        )

    counts = [(key, value) for key, value in result.record_counts.items() if value]
    if counts:
        order = list(COUNT_LABELS)
        counts.sort(
            key=lambda item: order.index(item[0]) if item[0] in COUNT_LABELS else len(order)
        )
        lines.append("Records imported:")
        # A key without a label is shown by its name rather than hidden
        lines.extend(f"  {COUNT_LABELS.get(key, key)}: {value:,}" for key, value in counts)

    if result.skipped:
        lines.append(f"Workbooks skipped ({len(result.skipped)}):")
        for skip in result.skipped:
            reason = SKIP_REASON_TEXT[skip.reason]
            sheets = f"; sheets: {', '.join(skip.sheets)}" if skip.sheets else ""
            lines.append(f"  {skip.file}: {reason}{sheets}")

    if result.unrecognised_sheets:
        lines.append("Sheets no importer reads (not imported):")
        for file_name, sheets in result.unrecognised_sheets.items():
            lines.append(f"  {file_name}: {', '.join(sheets)}")

    if result.errors:
        lines.append(f"Errors ({len(result.errors)}):")
        lines.extend(f"  {format_issue(issue)}" for issue in result.errors)
    return "\n".join(lines)


def show_import_outcome(
    parent: QWidget,
    result: FolderImportResult,
    result_set_name: Optional[str],
    closing_line: str,
) -> None:
    """Tell the window that opened the import how it ended.

    The icon follows the outcome, so a run with errors never reads as a success; the full
    summary is under "Show Details".
    """
    box = QMessageBox(parent)
    box.setWindowTitle("Folder Import")
    box.setIcon(
        QMessageBox.Icon.Information
        if result.outcome is ImportOutcome.COMPLETED
        else QMessageBox.Icon.Warning
    )
    box.setText(import_outcome_heading(result))
    box.setInformativeText(
        f"Workbooks imported: {result.files_processed} of {result.files_total}\n\n{closing_line}"
    )
    box.setDetailedText(format_import_summary(result, result_set_name))
    box.exec()


class FolderImportDialog(CloseGuard, QDialog):
    """Dialog for batch importing Excel files from a folder."""

    worker_attributes = ("scan_worker", "import_worker")

    def __init__(
        self,
        parent=None,
        context: Optional[ProjectContext] = None,
        result_types: Optional[Sequence[str]] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import Project Data")
        # Much wider, less tall - horizontal layout optimization
        self.setMinimumSize(960, 640)
        self.resize(1120, 720)

        self.context: Optional[ProjectContext] = context
        self.result_types = list(result_types) if result_types else None

        self.folder_path: Optional[Path] = None
        self.project_name: Optional[str] = context.name if context else None
        self.result_set_name: Optional[str] = None
        self.import_result: Optional[FolderImportResult] = None
        self._excel_files: List[Path] = []
        self._lock_project_name = context is not None
        self._prescan_result: Optional[PrescanResult] = None

        self.scan_worker: Optional[LoadCaseScanWorker] = None
        self.import_worker: Optional[FolderImportWorker] = None

        self._build_ui()
        self._apply_defaults()

    # ------------------------------------------------------------------ #
    # UI setup
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 8, 16, 16)  # Reduced top margin from 24 to 8
        main_layout.setSpacing(12)  # Reduced from 16 to 12

        # ============ TOP ROW: All Configuration in Horizontal Layout ============
        config_row = QHBoxLayout()
        config_row.setSpacing(8)  # Reduced from 12 to 8

        # Folder selection (reduced vertical padding)
        folder_group = QGroupBox("Folder Selection")
        folder_group.setStyleSheet(self._groupbox_style())
        folder_layout = QVBoxLayout(folder_group)
        folder_layout.setContentsMargins(0, 4, 0, 0)

        folder_input_layout = QHBoxLayout()
        self.folder_input = QLineEdit()
        self.folder_input.setReadOnly(True)
        self.folder_input.setPlaceholderText("Select folder...")
        self.folder_input.setStyleSheet(self._entry_style(required=True))
        self.folder_input.setProperty("empty", "true")  # Initially empty
        self.folder_input.textChanged.connect(lambda: self._update_empty_state(self.folder_input))
        folder_input_layout.addWidget(self.folder_input)

        self.browse_btn = create_styled_button("Browse", "secondary", "sm")
        self.browse_btn.clicked.connect(self.browse_folder)
        folder_input_layout.addWidget(self.browse_btn)

        folder_layout.addLayout(folder_input_layout)
        config_row.addWidget(folder_group, stretch=2)

        # Project information (reduced vertical padding, normal border)
        project_group = QGroupBox("Project")
        project_group.setStyleSheet(self._groupbox_style())
        project_layout = QVBoxLayout(project_group)
        project_layout.setContentsMargins(0, 4, 0, 0)

        self.project_input = QLineEdit()
        self.project_input.setPlaceholderText("Project name...")
        self.project_input.setStyleSheet(self._entry_style(required=False))  # Normal border
        self.project_input.textChanged.connect(self.update_import_button)
        project_layout.addWidget(self.project_input)
        config_row.addWidget(project_group, stretch=1)

        # Result set information (reduced vertical padding, orange border, NO validation label)
        result_group = QGroupBox("Result Set")
        result_group.setStyleSheet(self._groupbox_style())
        result_layout = QVBoxLayout(result_group)
        result_layout.setContentsMargins(0, 4, 0, 0)

        # Mode Toggle
        mode_layout = QHBoxLayout()
        mode_layout.setSpacing(16)
        self.mode_group = QButtonGroup(self)

        self.rb_new = QRadioButton("Create New")
        self.rb_new.setChecked(True)
        self.mode_group.addButton(self.rb_new)
        mode_layout.addWidget(self.rb_new)

        self.rb_existing = QRadioButton("Add to Existing")
        self.mode_group.addButton(self.rb_existing)
        mode_layout.addWidget(self.rb_existing)

        mode_layout.addStretch()
        result_layout.addLayout(mode_layout)

        # Input stack (Line edit for new, Combo box for existing)
        self.result_set_input = QLineEdit()
        self.result_set_input.setPlaceholderText("e.g., DES, MCE, SLE...")
        self.result_set_input.setStyleSheet(self._entry_style(required=True))
        self.result_set_input.setProperty("empty", "true")  # Initially empty
        self.result_set_input.textChanged.connect(self.update_import_button)
        self.result_set_input.textChanged.connect(
            lambda: self._update_empty_state(self.result_set_input)
        )
        result_layout.addWidget(self.result_set_input)

        self.result_set_combo = QComboBox()
        self.result_set_combo.setStyleSheet(self._entry_style(required=True))
        self.result_set_combo.hide()
        self.result_set_combo.currentTextChanged.connect(self.update_import_button)
        result_layout.addWidget(self.result_set_combo)

        self.mode_group.buttonClicked.connect(self._on_mode_changed)

        config_row.addWidget(result_group, stretch=1)

        main_layout.addLayout(config_row)

        # ============ MIDDLE ROW: Files | Load Cases | Progress ============
        # Alignment strategy:
        # Top row: Folder(2) + Project(1) + ResultSet(1) = 4 total
        # Bottom row: Files + LoadCases(3) should align right edge with Folder
        # Progress should align left edge with Project
        # Adjusting Files and Progress only, keeping LoadCases at 3
        # Using higher numbers for finer control: multiply all by 10 for precision

        data_row = QHBoxLayout()
        data_row.setSpacing(8)  # Reduced from 12 to 8

        # Files to process - Was 5, reduce by tiny amount (50 → 49)
        files_group = QGroupBox("Files to Process")
        files_group.setStyleSheet(self._groupbox_style())
        files_layout = QVBoxLayout(files_group)
        files_layout.setContentsMargins(0, 4, 0, 0)

        self.file_list = QListWidget()
        self.file_list.setStyleSheet(self._list_style())
        files_layout.addWidget(self.file_list)
        data_row.addWidget(files_group, stretch=49)

        # Load Cases Selection - Narrow (stretch=2), with reduced margins
        loadcases_group = QGroupBox("Load Cases")
        loadcases_group.setStyleSheet(self._groupbox_style())
        loadcases_layout = QVBoxLayout(loadcases_group)
        loadcases_layout.setContentsMargins(0, 4, 0, 0)

        self.load_case_list = LoadCaseChecklist("No load cases detected.\nSelect files to scan.")
        self.load_case_list.changed.connect(self.update_import_button)
        loadcases_layout.addWidget(self.load_case_list)

        # Load cases - Keep at 3, multiply by 10 for precision (30)
        data_row.addWidget(loadcases_group, stretch=30)

        self.load_case_sources = {}  # load_case_name → [(file, sheet), ...]
        self.all_load_cases = set()

        # Progress - Was 8, increase by tiny amount (80 → 81)
        # Files(49) + LoadCases(30) = 79, Progress = 81
        # Fine 1px adjustment for perfect alignment
        progress_group = QGroupBox("Import Progress")
        progress_group.setStyleSheet(self._groupbox_style())
        progress_layout = QVBoxLayout(progress_group)
        progress_layout.setContentsMargins(0, 4, 0, 0)

        self.progress_label = QLabel("Ready to import")
        self.progress_label.setStyleSheet(f"color: {COLORS['muted']};")
        progress_layout.addWidget(self.progress_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setStyleSheet(FormStyles.progress_bar())
        progress_layout.addWidget(self.progress_bar)

        self.log_output = QTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setStyleSheet(self._log_style())
        progress_layout.addWidget(self.log_output)
        data_row.addWidget(progress_group, stretch=81)  # 1px fine adjustment

        main_layout.addLayout(data_row, stretch=1)

        # ============ BOTTOM ROW: Buttons ============
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(12)

        bottom_row.addStretch()

        # Buttons on right
        cancel_btn = create_styled_button("Cancel", "secondary")
        cancel_btn.clicked.connect(self.reject)
        bottom_row.addWidget(cancel_btn)

        self.import_btn = create_styled_button("Start Import", "primary")
        self.import_btn.clicked.connect(self.start_import)
        self.import_btn.setEnabled(False)
        bottom_row.addWidget(self.import_btn)

        main_layout.addLayout(bottom_row)

    def _apply_defaults(self) -> None:
        if self.context:
            self.project_input.setText(self.context.name)
            self.project_input.setEnabled(False)
            self.project_name = self.context.name
            self._populate_result_sets_combo()
        self.update_import_button()

    def _on_mode_changed(self) -> None:
        """Handle toggling between Create New and Add to Existing."""
        is_new = self.rb_new.isChecked()
        self.result_set_input.setVisible(is_new)
        self.result_set_combo.setVisible(not is_new)

        if not is_new and self.project_input.text().strip():
            self._populate_result_sets_combo()

        self.update_import_button()

    def _populate_result_sets_combo(self) -> None:
        """Populate the combo box with existing result sets for the project."""
        project_name = self.project_input.text().strip()
        if not project_name:
            self.result_set_combo.clear()
            return

        context = self._get_validation_context(project_name)
        if not context:
            self.result_set_combo.clear()
            return

        result_sets = get_result_sets_for_project(context)

        current_text = self.result_set_combo.currentText()
        self.result_set_combo.clear()

        for _, name in result_sets:
            self.result_set_combo.addItem(name)

        if current_text:
            idx = self.result_set_combo.findText(current_text)
            if idx >= 0:
                self.result_set_combo.setCurrentIndex(idx)

    # ------------------------------------------------------------------ #
    # Styling helpers (centralized in gui.design_tokens.FormStyles)
    # ------------------------------------------------------------------ #

    @staticmethod
    def _groupbox_style() -> str:
        return FormStyles.group_box()

    @staticmethod
    def _entry_style(required: bool = False) -> str:
        return FormStyles.line_edit()

    @staticmethod
    def _list_style() -> str:
        return FormStyles.list_widget()

    @staticmethod
    def _log_style() -> str:
        return FormStyles.text_log()

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    def _update_empty_state(self, line_edit: QLineEdit) -> None:
        """Update the 'empty' property based on whether the field has text."""
        is_empty = not line_edit.text().strip()
        line_edit.setProperty("empty", "true" if is_empty else "false")
        line_edit.style().unpolish(line_edit)
        line_edit.style().polish(line_edit)

    def browse_folder(self) -> None:
        """Prompt the user to select a folder of Excel files."""
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Folder with Excel Files",
            str(Path.home()),
        )
        if not folder:
            return

        self.folder_path = Path(folder)
        self.folder_input.setText(folder)

        if not self.project_input.text():
            self.project_input.setText(self.folder_path.name)

        self._preview_files()
        self.update_import_button()

    def _preview_files(self) -> None:
        """Populate preview list with Excel files and scan for load cases."""
        self.file_list.clear()
        self._excel_files = []
        self._prescan_result = None

        if not self.folder_path:
            return

        files: List[Path] = []
        for pattern in EXCEL_PATTERNS:
            files.extend(sorted(self.folder_path.glob(pattern)))

        self._excel_files = [f for f in files if not f.name.startswith("~$")]

        if not self._excel_files:
            self.log_output.append("- No Excel files found in folder.")
            return

        for file in self._excel_files:
            self.file_list.addItem(file.name)
        self.log_output.append(f"- Found {len(self._excel_files)} Excel file(s).")

        # Scan for load cases
        self._scan_load_cases()

    def _scan_load_cases(self) -> None:
        """Scan Excel files for load cases in background thread."""
        # Clear previous load cases
        self._clear_load_case_list()
        self._prescan_result = None

        if not self.folder_path or not self._excel_files:
            return

        # Disable controls during scan
        self._set_scan_controls_enabled(False)
        self.log_output.append("- Scanning files for load cases...")
        self.progress_label.setText("Scanning files...")

        # Start background scan
        self.scan_worker = LoadCaseScanWorker(
            folder_path=self.folder_path,
            result_types=self.result_types,
        )
        self.scan_worker.progress.connect(self._on_scan_progress)
        self.scan_worker.finished.connect(self._on_scan_finished)
        self.scan_worker.error.connect(self._on_scan_error)
        self.scan_worker.start()

        # Update button state (will be disabled during scan)
        self.update_import_button()

    def _on_scan_progress(self, message: str, current: int, total: int) -> None:
        """Update UI with scan progress."""
        self.progress_label.setText(message)
        if total > 0:
            percent = int((current / total) * 100)
            self.progress_bar.setValue(percent)
        # Also log scan progress to output
        self.log_output.append(f"  {message} ({current}/{total})")

    def _on_scan_finished(self, prescan: PrescanResult) -> None:
        """Handle scan completion."""
        self.scan_worker = None
        self.progress_label.setText("Ready to import")
        self.progress_bar.setValue(0)
        self._prescan_result = prescan

        file_load_cases = prescan.file_load_cases
        errors = prescan.errors

        if errors:
            # Shown before the import starts: these sheets' load cases will not be imported
            self.progress_label.setText(f"Scan found {len(errors)} problem(s)")
            self.log_output.append(
                f"- Scan could not read {len(errors)} sheet(s) or workbook(s); "
                "their load cases will not be imported:"
            )
            for issue in errors:
                self.log_output.append(f"  ! {format_issue(issue)}")

        if not file_load_cases:
            self.log_output.append("- No load cases found")
            self._set_scan_controls_enabled(True)
            self.update_import_button()  # Re-enable button now that scan is complete
            return

        # Collect all unique load cases
        all_load_cases = set()
        load_case_sources = {}  # load_case → [(file, sheet), ...]

        for file_name, sheets in file_load_cases.items():
            for sheet_name, load_cases in sheets.items():
                for lc in load_cases:
                    all_load_cases.add(lc)
                    if lc not in load_case_sources:
                        load_case_sources[lc] = []
                    load_case_sources[lc].append((file_name, sheet_name))

        self.all_load_cases = all_load_cases
        self.load_case_sources = load_case_sources

        # Debug: Log load cases with multiple sources
        multi_source_lcs = [
            (lc, sources) for lc, sources in load_case_sources.items() if len(sources) > 1
        ]
        if multi_source_lcs:
            self.log_output.append(f"- Load cases in multiple files ({len(multi_source_lcs)}):")
            for lc, sources in sorted(multi_source_lcs)[:5]:  # Show first 5
                file_list = ", ".join(set(f for f, s in sources))
                self.log_output.append(f"  {lc}: {len(sources)} occurrences in {file_list}")
            if len(multi_source_lcs) > 5:
                self.log_output.append(f"  ... and {len(multi_source_lcs) - 5} more")

        # Populate UI
        self.load_case_list.set_load_cases(sorted(all_load_cases))

        self.log_output.append(f"- Found {len(all_load_cases)} unique load case(s)")
        self._set_scan_controls_enabled(True)
        self.update_import_button()  # Re-enable button now that scan is complete

    def _on_scan_error(self, error_message: str) -> None:
        """Handle scan error."""
        self.scan_worker = None
        self.progress_label.setText("Scan failed")
        self.progress_bar.setValue(0)
        self.log_output.append(f"- Error scanning load cases: {error_message}")
        self._set_scan_controls_enabled(True)
        self.update_import_button()  # Re-enable button even after error

    def _set_scan_controls_enabled(self, enabled: bool) -> None:
        """Enable/disable controls during scan."""
        self.browse_btn.setEnabled(enabled)
        self.load_case_list.set_buttons_enabled(enabled)

    def _clear_load_case_list(self) -> None:
        """Forget the scanned load cases and show the placeholder."""
        self.load_case_list.clear()
        self.all_load_cases = set()
        self.load_case_sources = {}

    def _get_selected_load_cases(self) -> Set[str]:
        """The ticked load cases."""
        return set(self.load_case_list.selected())

    def update_import_button(self) -> None:
        """Enable/disable the import button based on current inputs."""
        if self.import_worker is not None or self.import_result is not None:
            return  # importing, or the button has become Close
        project_name = self.project_input.text().strip()

        is_new_mode = self.rb_new.isChecked()
        if is_new_mode:
            result_set_name = self.result_set_input.text().strip()
        else:
            result_set_name = self.result_set_combo.currentText().strip()

        has_folder = self.folder_path is not None
        has_files = bool(self._excel_files)
        has_project = bool(project_name)
        has_result_set = bool(result_set_name)
        scan_complete = self.scan_worker is None  # Scanning is not in progress
        has_load_cases = bool(self._get_selected_load_cases())

        is_valid = True

        # Check for duplicate result set if creating new
        if has_project and has_result_set and is_new_mode:
            context = self._get_validation_context(project_name)
            if context and result_set_exists(context, result_set_name):
                is_valid = False

        self.import_btn.setEnabled(
            has_folder
            and has_files
            and has_project
            and has_result_set
            and has_load_cases
            and is_valid
            and scan_complete
        )

    def _get_validation_context(self, project_name: str) -> Optional[ProjectContext]:
        if self.context and self.context.name == project_name:
            return self.context
        return get_project_context(project_name)

    # ------------------------------------------------------------------ #
    # Import execution
    # ------------------------------------------------------------------ #

    def start_import(self) -> None:
        """Kick off the background import."""
        # Immediate visual feedback
        self.progress_label.setText("Preparing import...")
        self.import_btn.setEnabled(False)
        QApplication.processEvents()  # Force UI update

        if not self.folder_path:
            self.log_output.append("- Select a folder before importing.")
            self.import_btn.setEnabled(True)
            self.progress_label.setText("Ready to import")
            return

        project_name = self.project_input.text().strip()
        is_new_mode = self.rb_new.isChecked()
        if is_new_mode:
            result_set_name = self.result_set_input.text().strip()
        else:
            result_set_name = self.result_set_combo.currentText().strip()

        if not project_name:
            self.log_output.append("- Enter a project name before importing.")
            self.import_btn.setEnabled(True)
            self.progress_label.setText("Ready to import")
            return

        if not result_set_name:
            self.log_output.append("- Enter a result set name before importing.")
            self.import_btn.setEnabled(True)
            self.progress_label.setText("Ready to import")
            return

        self.progress_label.setText("Validating project...")
        try:
            context = ensure_project_context(project_name)
        except Exception as exc:  # pragma: no cover - UI feedback
            self.log_output.append(f"- Could not prepare project database: {exc}")
            self.import_btn.setEnabled(True)
            self.progress_label.setText("Ready to import")
            return

        if is_new_mode and result_set_exists(context, result_set_name):
            self.log_output.append(
                f"- Result set '{result_set_name}' already exists for this project."
            )
            self.import_btn.setEnabled(True)
            self.progress_label.setText("Ready to import")
            return

        self.context = context
        self.project_name = context.name
        self.result_set_name = result_set_name

        self._set_controls_enabled(False)

        self.progress_bar.setValue(0)
        self.progress_label.setText("Preparing import...")
        self.log_output.append("")
        self.log_output.append(f"- Importing into project: {context.name}")
        self.log_output.append(
            f"- Result set: {result_set_name} ({'New' if is_new_mode else 'Existing'})"
        )
        if self.result_types:
            joined = ", ".join(self.result_types)
            self.log_output.append(f"- Result types: {joined}")
        else:
            self.log_output.append("- Result types: all supported sheets")
        self.log_output.append(f"- Processing {len(self._excel_files)} file(s)...")

        selected_load_cases = self._get_selected_load_cases()
        if not selected_load_cases:
            self.log_output.append("- Tick at least one load case before importing.")
            self._set_controls_enabled(True)
            self.progress_label.setText("Ready to import")
            return
        self.log_output.append(f"- {len(selected_load_cases)} load case(s) selected")

        # Check for conflicts and resolve if needed
        conflict_resolution = self._handle_conflicts(selected_load_cases)
        if conflict_resolution is None:
            # User cancelled conflict resolution
            self.log_output.append("- Import cancelled by user")
            self._set_controls_enabled(True)
            return

        existing_data_resolution = None
        if not is_new_mode:
            existing_data_resolution = self._handle_existing_data_conflicts(
                context, result_set_name, selected_load_cases
            )
            if existing_data_resolution is None:
                # User cancelled conflict resolution
                self.log_output.append("- Import cancelled by user")
                self._set_controls_enabled(True)
                return

        prescan_result = self._prescan_result
        if prescan_result is None:
            self.log_output.append(
                "- Load case scan missing; importer will perform a fresh prescan."
            )

        self.import_worker = FolderImportWorker(
            context=context,
            folder_path=self.folder_path,
            result_set_name=result_set_name,
            result_types=self.result_types,
            selected_load_cases=selected_load_cases,
            conflict_resolution=conflict_resolution,
            prescan_result=prescan_result,
            existing_data_resolution=existing_data_resolution,
        )
        self.import_worker.progress.connect(self.on_progress)
        self.import_worker.finished.connect(self.on_finished)
        self.import_worker.error.connect(self.on_error)
        self.import_worker.start()

    def _handle_conflicts(self, selected_load_cases: Set[str]) -> Optional[Dict]:
        """
        Check for conflicts and show resolution dialog if needed.

        Returns:
            conflict_resolution dict or None if cancelled
        """
        from gui.dialogs.load_case.load_case_conflict_dialog import LoadCaseConflictDialog
        from processing.import_preparation import detect_conflicts

        # Update UI to show we're checking for conflicts
        self.progress_label.setText("Checking for conflicts...")
        QApplication.processEvents()  # Force UI update

        # Detect conflicts from the cached prescan (no need to rescan):
        # { load_case: { sheet_name: [file1, file2, ...] } }
        file_load_cases = self._prescan_result.file_load_cases if self._prescan_result else {}
        conflicts = detect_conflicts(file_load_cases, selected_load_cases)

        for lc, sheet_files in sorted(conflicts.items()):
            self.log_output.append(f"  Conflict: {lc}")
            for sheet, files in sheet_files.items():
                self.log_output.append(f"    {sheet}: {', '.join(files)}")

        if not conflicts:
            self.log_output.append("- No conflicts detected")
            self.progress_label.setText("Starting import...")
            return {}

        # Show conflict resolution dialog
        self.log_output.append(f"- Detected {len(conflicts)} conflicting load case(s)")
        self.progress_label.setText("Waiting for user input...")
        conflict_dialog = LoadCaseConflictDialog(conflicts, self)

        if not conflict_dialog.exec():
            return None  # User cancelled

        # Get resolution in format: {sheet: {load_case: file_name}}
        # Already in the correct format for the worker!
        sheet_resolution = conflict_dialog.get_resolution()

        self.log_output.append("- Conflicts resolved")
        self.progress_label.setText("Starting import...")
        return sheet_resolution

    def _handle_existing_data_conflicts(
        self, context: ProjectContext, result_set_name: str, selected_load_cases: Set[str]
    ) -> Optional[Dict[str, Dict[str, str]]]:
        """
        Check for load cases that already exist in the database for the selected result set.

        Returns:
            Dict mapping load_case_name -> result type -> "keep" or "replace", or None if cancelled.
        """
        from processing.import_preparation import detect_existing_result_set_conflicts
        from gui.dialogs.load_case.existing_data_conflict_dialog import ExistingDataConflictDialog

        self.progress_label.setText("Checking existing database records...")
        QApplication.processEvents()

        # The session closes before the modal dialog: it must not hold the database while the
        # user decides.
        session = context.session_factory()()
        try:
            conflicts = detect_existing_result_set_conflicts(
                session,
                project_name=context.name,
                result_set_name=result_set_name,
                selected_load_cases=selected_load_cases,
                prescan_result=self._prescan_result,
                result_types=self.result_types,
            )
        finally:
            session.close()

        if not conflicts:
            self.log_output.append("- No existing database conflicts detected")
            return {}

        # Show conflict resolution dialog
        self.log_output.append(f"- Detected {len(conflicts)} load case(s) already in the database")
        self.progress_label.setText("Waiting for user input...")
        conflict_dialog = ExistingDataConflictDialog(conflicts, self)

        if not conflict_dialog.exec():
            return None  # User cancelled

        resolution = conflict_dialog.get_resolution()
        self.log_output.append("- Database conflicts resolved")
        self.progress_label.setText("Starting import...")
        return resolution

    def _set_controls_enabled(self, enabled: bool) -> None:
        self.import_btn.setEnabled(enabled)
        self.browse_btn.setEnabled(enabled)
        if not self._lock_project_name:
            self.project_input.setEnabled(enabled)
        self.result_set_input.setEnabled(enabled)

    def on_progress(self, message: str, current: int, total: int) -> None:
        """Update UI with background progress."""
        self.progress_label.setText(message)
        if total:
            percent = int((current / total) * 100)
            self.progress_bar.setValue(percent)
        self.log_output.append(f"  {message} ({current}/{total})")

    def on_finished(self, result: FolderImportResult) -> None:
        """Show the import's outcome; Close accepts only when something was imported."""
        self.import_result = result
        self.import_worker = None
        self.progress_bar.setValue(100)
        self.progress_label.setText(import_outcome_heading(result))
        self.progress_label.setStyleSheet(f"color: {OUTCOME_COLORS[result.outcome]};")
        self._log_phase_timings(result.phase_timings)
        self.log_output.append("")
        self.log_output.append(self.summary_text())

        # Re-purpose import button as a close button. With nothing imported the dialog
        # closes as rejected, so its callers neither refresh nor report a success.
        self.import_btn.setText("Close")
        self.import_btn.setEnabled(True)
        self.import_btn.clicked.disconnect()
        nothing_imported = result.outcome is ImportOutcome.NOTHING_IMPORTED
        self.import_btn.clicked.connect(self.reject if nothing_imported else self.accept)
        self.result_set_input.setEnabled(False)
        self.browse_btn.setEnabled(False)

    def summary_text(self) -> str:
        """The completion message of the finished import (for the dialog's callers too)."""
        if self.import_result is None:
            raise RuntimeError("No import has finished in this dialog")
        return format_import_summary(self.import_result, self.result_set_name)

    @property
    def last_result_set_id(self) -> Optional[int]:
        """The result set the import wrote into; None when nothing was imported."""
        return self.import_result.result_set_id if self.import_result else None

    def on_error(self, error_message: str) -> None:
        """Handle worker errors."""
        self.progress_label.setText("Import failed")
        self.log_output.append(f"- Import failed: {error_message}")
        self._set_controls_enabled(True)
        self.import_btn.setText("Retry Import")
        self.import_worker = None

    # ------------------------------------------------------------------ #
    # Accessors
    # ------------------------------------------------------------------ #

    def get_project_name(self) -> Optional[str]:
        """Return the project name associated with this import."""
        return self.project_name

    def get_result_set_name(self) -> Optional[str]:
        """Return the result set name used for the import."""
        return self.result_set_name

    def get_import_result(self) -> Optional[FolderImportResult]:
        """Return the outcome of the finished import (None before one finishes)."""
        return self.import_result

    # ------------------------------------------------------------------ #
    # Diagnostics
    # ------------------------------------------------------------------ #

    def _log_phase_timings(self, timings: List[dict]) -> None:
        """Emit the slowest sheet/file phases for troubleshooting."""
        if not timings:
            return

        # Aggregate per phase
        phase_totals: Dict[str, float] = {}
        for entry in timings:
            phase = entry.get("phase", "unknown")
            phase_totals[phase] = phase_totals.get(phase, 0.0) + float(entry.get("duration", 0.0))

        top_phases = sorted(phase_totals.items(), key=lambda item: item[1], reverse=True)[:3]
        top_runs = sorted(timings, key=lambda entry: entry.get("duration", 0.0), reverse=True)[:5]

        self.log_output.append("- Slowest phases (aggregate):")
        for phase, total in top_phases:
            self.log_output.append(f"    • {phase}: {total:.2f}s total")

        self.log_output.append("- Slowest sheets/files:")
        for entry in top_runs:
            phase = entry.get("phase", "unknown")
            file_name = entry.get("file", "?")
            duration = entry.get("duration", 0.0)
            extra_bits = []
            if entry.get("source"):
                extra_bits.append(entry["source"])
            if entry.get("sheet"):
                extra_bits.append(entry["sheet"])
            extra = f" ({', '.join(extra_bits)})" if extra_bits else ""
            self.log_output.append(f"    • {file_name}: {phase} {duration:.2f}s{extra}")

"""Sheet-based conflict resolution dialog - clearer and more granular."""

from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QGroupBox,
    QComboBox,
    QScrollArea,
    QWidget,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
)
from PyQt6.QtCore import Qt
from typing import Dict, List, Set, Tuple, Optional

from gui.styles import COLORS
from gui.icons.qss import qss_icon_url
from gui.ui_helpers import create_styled_button


# Combo data of the "skip this load case" entry (file names are never empty)
SKIP_FILE = ""
# Fits a combo with its margins without clipping descenders
ROW_HEIGHT = 44

class SheetConflictDialog(QDialog):
    """
    Sheet-based conflict resolution dialog.

    Shows a list of all sheets/result types, indicating which have conflicts.
    For sheets with conflicts, shows which load cases conflict and allows
    choosing source file per conflicting load case.
    """

    def __init__(
        self,
        file_load_cases: Dict[str, Dict[str, List[str]]],
        selected_load_cases: Set[str],
        parent=None,
    ):
        """
        Initialize sheet-based conflict dialog.

        Args:
            file_load_cases: {
                "file1.xlsx": {
                    "Story Drifts": ["DES_X", "DES_Y", "MCE_X"],
                    "Story Forces": ["DES_X", "DES_Y"]
                },
                "file2.xlsx": {
                    "Story Drifts": ["DES_X", "SLE_X"],
                    "Story Forces": ["DES_X", "MCE_X"]
                }
            }
            selected_load_cases: Set of load cases user selected to import
            parent: Parent widget
        """
        super().__init__(parent)
        self.file_load_cases = file_load_cases
        self.selected_load_cases = selected_load_cases

        # Analyze conflicts per sheet
        self.sheet_conflicts = self._analyze_sheet_conflicts()

        # Resolution: {sheet_name: {load_case: file_name or None}}
        self.resolution = {}
        for sheet, conflicts in self.sheet_conflicts.items():
            self.resolution[sheet] = {}
            for lc, files in conflicts.items():
                # Default to first file alphabetically
                self.resolution[sheet][lc] = sorted(files)[0]

        self.setup_ui()
        self._apply_geometry()

    def _analyze_sheet_conflicts(self) -> Dict[str, Dict[str, List[str]]]:
        """
        Analyze which sheets have conflicts.

        Returns:
            {
                "Story Drifts": {
                    "DES_X": ["file1.xlsx", "file2.xlsx"],
                    "MCE_X": ["file2.xlsx", "file3.xlsx"]
                },
                "Story Forces": {...}
            }
        """
        sheet_conflicts = {}

        # Get all sheet types
        all_sheets = set()
        for file_data in self.file_load_cases.values():
            all_sheets.update(file_data.keys())

        for sheet_name in all_sheets:
            lc_files = {}  # load_case → list of files

            for file_name, sheets in self.file_load_cases.items():
                if sheet_name not in sheets:
                    continue

                for load_case in sheets[sheet_name]:
                    # Only check selected load cases
                    if load_case not in self.selected_load_cases:
                        continue

                    if load_case not in lc_files:
                        lc_files[load_case] = []
                    lc_files[load_case].append(file_name)

            # Find conflicts (more than one file per load case)
            conflicts = {lc: files for lc, files in lc_files.items() if len(files) > 1}

            if conflicts:
                sheet_conflicts[sheet_name] = conflicts

        return sheet_conflicts

    def _apply_geometry(self):
        """Size to the conflict tables, capped by the screen (the list scrolls beyond)."""
        screen = self.screen().availableGeometry()
        width = min(1000, int(screen.width() * 0.7))
        # The scroll area hints a fixed size; ask the list itself how tall it is.
        list_height = self._sheet_list.widget().sizeHint().height()
        chrome_height = self.sizeHint().height() - self._sheet_list.sizeHint().height()
        height = min(800, int(screen.height() * 0.8), list_height + chrome_height)

        self.resize(width, height)

        # Center
        x = (screen.width() - width) // 2
        y = (screen.height() - height) // 2
        self.move(x, y)

    def setup_ui(self):
        """Create UI."""
        self.setWindowTitle("Resolve Data Conflicts")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        # Header
        header = self._create_header()
        layout.addLayout(header)

        # Sheet list with conflict indicators
        sheet_list = self._sheet_list = self._create_sheet_list()
        layout.addWidget(sheet_list, stretch=1)

        # Buttons
        buttons = self._create_buttons()
        layout.addLayout(buttons)

        # Styling
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLORS['card']};
            }}
            QGroupBox {{
                border: none;
                margin-top: 24px;
                padding: 0px;
                background-color: transparent;
                color: {COLORS['text']};
                font-size: 14px;
            }}
            QGroupBox::title {{
                color: {COLORS['text']};
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 0px;
                top: 0px;
                padding: 0px;
                font-weight: 600;
            }}
            QLabel {{
                color: {COLORS['text']};
            }}
            QComboBox {{
                background-color: {COLORS['card']};
                color: {COLORS['text']};
                border: 1px solid {COLORS['border']};
                border-radius: 4px;
                padding: 6px 10px;
                font-size: 13px;
                min-width: 200px;
            }}
            QComboBox:hover {{
                border-color: {COLORS['accent']};
            }}
            QComboBox::drop-down {{
                border: none;
            }}
            QComboBox::down-arrow {{
                image: url("{qss_icon_url('disclosure.dropdown', COLORS['text_secondary'])}");
                width: 12px;
                height: 12px;
                margin-right: 8px;
            }}
            QTableWidget {{
                background-color: {COLORS['card']};
                gridline-color: #1e2329;
                border: none;
                font-size: 13px;
            }}
            QTableWidget::item {{
                padding: 6px;
                color: {COLORS['text']};
                border: none;
            }}
            QTableWidget::item:alternate {{
                background-color: rgba(255, 255, 255, 0.02);
            }}
            QHeaderView {{
                background-color: {COLORS['hover']};
            }}
            QHeaderView::section {{
                background-color: {COLORS['hover']};
                color: {COLORS['text']};
                padding: 4px 8px;
                border: none;
                border-right: 1px solid #1e2329;
                border-bottom: 1px solid #1e2329;
                font-weight: bold;
                font-size: 13px;
            }}
            QHeaderView::section:last {{
                border-right: none;
            }}
        """)

    def _create_header(self) -> QVBoxLayout:
        """Create header."""
        layout = QVBoxLayout()
        layout.setSpacing(8)

        num_sheets = len(self.sheet_conflicts)
        total_conflicts = sum(len(conflicts) for conflicts in self.sheet_conflicts.values())

        subtitle = QLabel(
            f"{total_conflicts} load case(s) appear in more than one file across "
            f"{num_sheets} sheet(s). Choose which file to import for each."
        )
        subtitle.setStyleSheet(f"font-size: 14px; color: {COLORS['muted']};")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        return layout

    def _create_sheet_list(self) -> QScrollArea:
        """Create scrollable list of sheets with conflict resolution."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background-color: transparent; }")
        # The sections sit on the dialog surface, not on a black viewport
        scroll.viewport().setAutoFillBackground(False)

        container = QWidget()
        container.setObjectName("sheetList")
        container.setStyleSheet("QWidget#sheetList { background: transparent; }")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        # Get all sheets
        all_sheets = set()
        for file_data in self.file_load_cases.values():
            all_sheets.update(file_data.keys())

        for sheet_name in sorted(all_sheets):
            if sheet_name in self.sheet_conflicts:
                layout.addWidget(self._create_conflict_sheet_widget(sheet_name))

        # Sheets without conflicts need no decision: one summary line, not a card each
        clean_sheets = sorted(all_sheets - set(self.sheet_conflicts))
        if clean_sheets:
            clean = QLabel("No conflicts: " + ", ".join(clean_sheets))
            clean.setWordWrap(True)
            clean.setStyleSheet(f"color: {COLORS['muted']}; font-size: 13px;")
            layout.addWidget(clean)

        layout.addStretch()
        scroll.setWidget(container)
        return scroll

    def _create_conflict_sheet_widget(self, sheet_name: str) -> QGroupBox:
        """Create widget for sheet with conflicts."""
        conflicts = self.sheet_conflicts[sheet_name]

        group = QGroupBox(f"{sheet_name} - {len(conflicts)} conflict(s)")

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 4, 0, 0)

        # Table showing conflicts
        table = QTableWidget()
        table.setColumnCount(3)
        table.setHorizontalHeaderLabels(["Load Case", "Files with Conflict", "Use File"])
        table.setRowCount(len(conflicts))
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        # Rows sized for the compact file combo in the last column
        table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)

        # Column sizing
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)

        table.setFixedHeight(min(320, 44 + len(conflicts) * ROW_HEIGHT))

        for row, (load_case, files) in enumerate(sorted(conflicts.items())):
            # Load case name
            lc_item = QTableWidgetItem(load_case)
            lc_item.setFlags(lc_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(row, 0, lc_item)

            # Files
            files_str = ", ".join(sorted(files))
            files_item = QTableWidgetItem(files_str)
            files_item.setFlags(files_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            files_item.setToolTip(files_str)
            table.setItem(row, 1, files_item)

            # Dropdown for file selection
            combo = QComboBox()
            combo.setMinimumWidth(220)
            combo.setStyleSheet("QComboBox { padding: 2px 8px; margin: 4px 6px; }")
            # Item data carries the file name; the skip entry carries SKIP_FILE.
            for file_name in sorted(files):
                combo.addItem(file_name, file_name)
            combo.addItem("Skip (don't import)", SKIP_FILE)

            current = self.resolution[sheet_name].get(load_case)
            combo.setCurrentIndex(combo.findData(SKIP_FILE if current is None else current))

            combo.currentIndexChanged.connect(
                lambda _index, c=combo, sn=sheet_name, lc=load_case: self._on_file_selected(
                    sn, lc, c.currentData()
                )
            )

            table.setCellWidget(row, 2, combo)

        layout.addWidget(table)

        group.setLayout(layout)
        return group

    def _create_buttons(self) -> QHBoxLayout:
        """Create dialog buttons."""
        layout = QHBoxLayout()
        layout.addStretch()

        cancel_btn = create_styled_button("Cancel Import", "secondary")
        cancel_btn.clicked.connect(self.reject)
        layout.addWidget(cancel_btn)

        ok_btn = create_styled_button("Continue Import", "primary")
        ok_btn.clicked.connect(self.accept)
        layout.addWidget(ok_btn)

        return layout

    def _on_file_selected(self, sheet_name: str, load_case: str, file_selection: str):
        """Handle file selection for a conflicting load case."""
        if file_selection == SKIP_FILE:
            self.resolution[sheet_name][load_case] = None
        else:
            self.resolution[sheet_name][load_case] = file_selection

    def get_resolution(self) -> Dict[str, Dict[str, Optional[str]]]:
        """
        Get resolution by sheet and load case.

        Returns:
            {
                "Story Drifts": {
                    "DES_X": "file1.xlsx",
                    "MCE_X": None  # Skip
                },
                "Story Forces": {...}
            }
        """
        return self.resolution.copy()

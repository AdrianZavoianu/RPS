"""Dialog for resolving conflicts between new import data and existing database data."""

from typing import Dict, Set, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QWidget,
    QButtonGroup,
    QRadioButton,
    QGroupBox,
)

from gui.styles import COLORS
from gui.design_tokens import FormStyles
from gui.icons.qt_adapter import IconColors, get_icon
from gui.icons.widget import IconWidget
from gui.ui_helpers import create_styled_button


class ExistingDataConflictDialog(QDialog):
    """
    Dialog to resolve conflicts when appending to an existing result set.

    Allows the user to decide, per load case and result type, whether to keep
    existing data or replace it with the new incoming data.
    """

    def __init__(self, conflicts: Dict[str, Set[str]] | Set[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Resolve Existing Data Conflicts")
        self.setMinimumSize(720, 560)

        self.conflicts_by_load_case = self._normalize_conflicts(conflicts)
        self.button_groups: Dict[Tuple[str, str], QButtonGroup] = {}
        self.result_types = sorted(
            {
                result_type
                for result_types in self.conflicts_by_load_case.values()
                for result_type in result_types
            }
        )

        self._build_ui()

    @staticmethod
    def _normalize_conflicts(conflicts: Dict[str, Set[str]] | Set[str]) -> Dict[str, Set[str]]:
        if isinstance(conflicts, dict):
            return {load_case: set(result_types) for load_case, result_types in conflicts.items()}
        return {load_case: {"All Result Types"} for load_case in conflicts}

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(16)
        main_layout.setContentsMargins(24, 24, 24, 24)

        # Description
        result_type_count = sum(
            len(result_types) for result_types in self.conflicts_by_load_case.values()
        )
        desc_text = (
            f"The selected import overlaps {len(self.conflicts_by_load_case)} load case(s) "
            f"and {result_type_count} result type entr{'y' if result_type_count == 1 else 'ies'}. "
            "Choose independently which existing result types to keep and which to replace."
        )
        desc = QLabel(desc_text)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {COLORS['muted']}; font-size: 14px; line-height: 1.4;")
        main_layout.addWidget(desc)

        # Warning
        warning_box = QWidget()
        warning_box.setObjectName("replaceWarning")
        warning_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # Scoped by object name so the label inside does not draw a second frame
        warning_box.setStyleSheet(f"""
            QWidget#replaceWarning {{
                background-color: {COLORS['warning_bg']};
                border: 1px solid {COLORS['warning']};
                border-radius: 6px;
            }}
        """)
        warning_layout = QHBoxLayout(warning_box)
        warning_icon = IconWidget(
            get_icon("state.warning", colors=IconColors(*([COLORS["warning"]] * 5))),
            accessible_name="Warning",
        )
        warning_label = QLabel(
            "<b>Warning:</b> Choosing Replace deletes "
            "the existing rows for that load case and result type before importing."
        )
        warning_label.setWordWrap(True)
        warning_label.setStyleSheet(f"color: {COLORS['text']};")
        warning_layout.addWidget(warning_icon)
        warning_layout.addWidget(warning_label, stretch=1)
        main_layout.addWidget(warning_box)

        # Bulk Actions
        bulk_layout = QHBoxLayout()
        bulk_layout.addWidget(QLabel("Apply to all:"))

        keep_all_btn = create_styled_button("Keep Existing", "secondary", "sm")
        keep_all_btn.clicked.connect(lambda: self._set_all_options("keep"))
        bulk_layout.addWidget(keep_all_btn)

        replace_all_btn = create_styled_button("Replace with New", "secondary", "sm")
        replace_all_btn.clicked.connect(lambda: self._set_all_options("replace"))
        bulk_layout.addWidget(replace_all_btn)

        bulk_layout.addStretch()
        main_layout.addLayout(bulk_layout)

        # Result-type bulk actions
        type_bulk_group = QGroupBox("Apply by result type")
        type_bulk_group.setStyleSheet(FormStyles.group_box())
        type_bulk_layout = QVBoxLayout(type_bulk_group)
        type_bulk_layout.setContentsMargins(0, 4, 0, 0)
        type_bulk_layout.setSpacing(6)

        for result_type in self.result_types:
            row = QHBoxLayout()
            row.addWidget(QLabel(result_type), stretch=1)

            keep_type_btn = create_styled_button("Keep all", "secondary", "sm")
            keep_type_btn.clicked.connect(
                lambda _checked=False, rt=result_type: self._set_result_type_options(rt, "keep")
            )
            row.addWidget(keep_type_btn)

            replace_type_btn = create_styled_button("Replace all", "secondary", "sm")
            replace_type_btn.clicked.connect(
                lambda _checked=False, rt=result_type: self._set_result_type_options(rt, "replace")
            )
            row.addWidget(replace_type_btn)
            type_bulk_layout.addLayout(row)

        main_layout.addWidget(type_bulk_group)

        # Scrollable list of conflicts
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"""
            QScrollArea {{
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                background-color: {COLORS['background']};
            }}
        """)

        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setSpacing(12)

        group_style = FormStyles.group_box()

        for lc in sorted(self.conflicts_by_load_case):
            result_types = self.conflicts_by_load_case[lc]
            group = QGroupBox(lc)
            group.setStyleSheet(group_style)
            group_layout = QVBoxLayout(group)
            group_layout.setContentsMargins(0, 4, 0, 0)

            for result_type in sorted(result_types):
                row = QWidget()
                row.setObjectName("conflictRow")
                row.setStyleSheet("QWidget#conflictRow { background: transparent; }")
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.setSpacing(12)

                label = QLabel(result_type)
                label.setStyleSheet(f"color: {COLORS['text']}; font-weight: 600;")
                row_layout.addWidget(label, stretch=1)

                btn_group = QButtonGroup(self)
                self.button_groups[(lc, result_type)] = btn_group

                rb_keep = QRadioButton("Keep")
                rb_keep.setProperty("action", "keep")
                rb_keep.setChecked(True)

                rb_replace = QRadioButton("Replace")
                rb_replace.setProperty("action", "replace")

                btn_group.addButton(rb_keep)
                btn_group.addButton(rb_replace)

                row_layout.addWidget(rb_keep)
                row_layout.addWidget(rb_replace)
                group_layout.addWidget(row)

            container_layout.addWidget(group)

        container_layout.addStretch()
        scroll.setWidget(container)
        main_layout.addWidget(scroll, stretch=1)

        # Bottom buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = create_styled_button("Cancel Import", "secondary")
        cancel_btn.clicked.connect(self.reject)

        continue_btn = create_styled_button("Continue Import", "primary")
        continue_btn.clicked.connect(self.accept)

        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(continue_btn)
        main_layout.addLayout(btn_layout)

    def _set_all_options(self, action: str):
        """Set all radio buttons to the specified action."""
        for btn_group in self.button_groups.values():
            for btn in btn_group.buttons():
                if btn.property("action") == action:
                    btn.setChecked(True)
                    break

    def _set_result_type_options(self, result_type: str, action: str):
        """Set all radio buttons for a result type across load cases."""
        for (_load_case, item_result_type), btn_group in self.button_groups.items():
            if item_result_type != result_type:
                continue
            for btn in btn_group.buttons():
                if btn.property("action") == action:
                    btn.setChecked(True)
                    break

    def get_resolution(self) -> Dict[str, Dict[str, str]]:
        """
        Get the user's resolution choices.

        Returns:
            Dict mapping load_case_name -> result type -> action ("keep" or "replace")
        """
        resolution: Dict[str, Dict[str, str]] = {}
        for (lc, result_type), btn_group in self.button_groups.items():
            checked_btn = btn_group.checkedButton()
            if checked_btn:
                resolution.setdefault(lc, {})[result_type] = checked_btn.property("action")
        return resolution

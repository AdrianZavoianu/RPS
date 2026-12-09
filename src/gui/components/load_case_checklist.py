"""Load-case checklist shared by the import dialogs: All / None buttons over a scrolling list."""

from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from gui.design_tokens import FormStyles
from gui.styles import COLORS
from gui.ui_helpers import create_styled_button


class LoadCaseChecklist(QWidget):
    """One checkbox per load case, all ticked when set; ``changed`` fires on every toggle.

    Until load cases are set, the list shows a placeholder line and the buttons are disabled.
    """

    changed = pyqtSignal()

    def __init__(self, placeholder: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._placeholder_text = placeholder
        self._checkboxes: Dict[str, QCheckBox] = {}
        self._buttons_allowed = True
        self.placeholder: Optional[QLabel] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        actions = QHBoxLayout()
        actions.setSpacing(4)
        self.select_all_btn = create_styled_button("All", "secondary", "sm")
        self.select_all_btn.clicked.connect(lambda: self.set_all(True))
        actions.addWidget(self.select_all_btn)
        self.select_none_btn = create_styled_button("None", "secondary", "sm")
        self.select_none_btn.clicked.connect(lambda: self.set_all(False))
        actions.addWidget(self.select_none_btn)
        actions.addStretch()
        layout.addLayout(actions)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(f"""
            QScrollArea {{
                border: 1px solid {COLORS['border']};
                border-radius: 4px;
                background-color: {COLORS['background']};
            }}
        """)
        container = QWidget()
        self._list = QVBoxLayout(container)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(0)
        scroll.setWidget(container)
        layout.addWidget(scroll)

        self.clear()

    @property
    def checkboxes(self) -> Mapping[str, QCheckBox]:
        return self._checkboxes

    def clear(self, placeholder: Optional[str] = None) -> None:
        """Drop the load cases and show a placeholder line (the constructor's by default)."""
        self._take_all()
        self.placeholder = QLabel(placeholder or self._placeholder_text)
        self.placeholder.setWordWrap(True)
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setStyleSheet(f"color: {COLORS['muted']}; padding: 20px;")
        self._list.addWidget(self.placeholder)
        self._list.addStretch()
        self._update_buttons()

    def set_load_cases(
        self, load_cases: Iterable[str], labels: Optional[Mapping[str, str]] = None
    ) -> None:
        """Show these load cases, all ticked; ``labels`` overrides a load case's text."""
        self._take_all()
        style = FormStyles.checkbox(indent=False)
        for load_case in load_cases:
            checkbox = QCheckBox((labels or {}).get(load_case, load_case))
            checkbox.setChecked(True)
            checkbox.setStyleSheet(style)
            checkbox.toggled.connect(lambda _checked: self.changed.emit())
            self._list.addWidget(checkbox)
            self._checkboxes[load_case] = checkbox
        self._list.addStretch()
        self._update_buttons()

    def set_all(self, checked: bool) -> None:
        for checkbox in self._checkboxes.values():
            checkbox.setChecked(checked)

    def selected(self) -> List[str]:
        """Ticked load cases, in list order."""
        return [name for name, checkbox in self._checkboxes.items() if checkbox.isChecked()]

    def set_buttons_enabled(self, enabled: bool) -> None:
        """Enable All / None (while a scan runs they are off); never without load cases."""
        self._buttons_allowed = enabled
        self._update_buttons()

    def _update_buttons(self) -> None:
        enabled = self._buttons_allowed and bool(self._checkboxes)
        self.select_all_btn.setEnabled(enabled)
        self.select_none_btn.setEnabled(enabled)

    def _take_all(self) -> None:
        while self._list.count():
            item = self._list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._checkboxes.clear()
        self.placeholder = None

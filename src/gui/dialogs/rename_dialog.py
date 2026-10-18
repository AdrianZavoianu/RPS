"""Reusable dialog for renaming entities like result sets or comparison sets."""

from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from gui.design_tokens import FormStyles, PALETTE
from gui.styles import COLORS
from gui.ui_helpers import create_styled_button, create_styled_label


class RenameDialog(QDialog):
    """Modal dialog prompting the user for a new name."""

    def __init__(
        self,
        title: str = "Rename",
        prompt: str = "Enter new name:",
        current_name: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.current_name = current_name
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(400)
        self.setStyleSheet(FormStyles.dialog())
        self._setup_ui(title, prompt)

    def _setup_ui(self, title: str, prompt: str):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        header = create_styled_label(title, "header")
        header.setStyleSheet(f"color: {COLORS['text']}; font-size: 18px; font-weight: 600;")
        layout.addWidget(header)

        prompt_label = QLabel(prompt)
        prompt_label.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 13px;")
        layout.addWidget(prompt_label)

        self.name_input = QLineEdit(self.current_name)
        c = PALETTE
        self.name_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {c['bg_tertiary']};
                border: 1px solid {c['border_default']};
                border-radius: 4px;
                padding: 8px 10px;
                color: {c['text_primary']};
                font-size: 13px;
            }}
            QLineEdit:focus {{
                border-color: {c['accent_primary']};
            }}
        """)
        self.name_input.selectAll()
        self.name_input.returnPressed.connect(self._validate_and_accept)
        layout.addWidget(self.name_input)

        # Buttons
        button_layout = QHBoxLayout()
        button_layout.setSpacing(8)
        button_layout.addStretch()

        cancel_btn = create_styled_button("Cancel", "ghost", "sm")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)

        confirm_btn = create_styled_button("Rename", "primary", "sm")
        confirm_btn.clicked.connect(self._validate_and_accept)
        button_layout.addWidget(confirm_btn)

        layout.addLayout(button_layout)

    def _validate_and_accept(self):
        new_name = self.name_input.text().strip()
        if not new_name:
            QMessageBox.warning(self, "Invalid Name", "The name cannot be empty.")
            return
        self.accept()

    def get_new_name(self) -> str:
        """Return the trimmed name entered by the user."""
        return self.name_input.text().strip()

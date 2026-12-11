"""Keyboard behaviour of the styled button helper inside dialogs."""

from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from gui.ui_helpers import create_styled_button


@pytest.mark.parametrize(
    "variant, auto_default",
    [
        ("primary", True),
        ("secondary", False),
        ("danger", False),
        ("danger_outline", False),
        ("ghost", False),
    ],
)
def test_only_the_primary_variant_is_auto_default(qt_app, variant, auto_default):
    # Qt resolves an unset autoDefault from the parent, so check it inside a dialog.
    dialog = QDialog()
    button = create_styled_button("Button", variant)
    button.setParent(dialog)

    assert button.autoDefault() is auto_default


@pytest.fixture
def footer_dialog(qt_app, dispose_after):
    """Name field, then a small secondary action, then Cancel and the primary action.

    The footer sits in its own container widget, the construction order that defeats
    a default set on the primary before it is parented to the dialog.
    """
    dialog = QDialog()
    dispose_after(dialog)
    layout = QVBoxLayout(dialog)
    name_input = QLineEdit()
    layout.addWidget(name_input)
    footer = QWidget()
    row = QHBoxLayout(footer)
    buttons = {
        "all": create_styled_button("All", "secondary", "sm"),
        "cancel": create_styled_button("Cancel", "secondary"),
        "primary": create_styled_button("Create", "primary"),
    }
    clicks = []
    for key, button in buttons.items():
        button.clicked.connect(lambda _=False, k=key: clicks.append(k))
        row.addWidget(button)
    layout.addWidget(footer)
    dialog.show()
    qt_app.processEvents()
    return dialog, name_input, buttons, clicks


def test_enter_in_a_field_runs_the_primary_action(footer_dialog, qt_app):
    dialog, name_input, _, clicks = footer_dialog
    name_input.setFocus()

    QTest.keyClick(name_input, Qt.Key.Key_Return)
    qt_app.processEvents()

    assert clicks == ["primary"]


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_enter_on_a_focused_secondary_button_runs_that_button(footer_dialog, qt_app, key):
    """Tabbing to Cancel and pressing Enter cancels; it must not run the primary action."""
    _, _, buttons, clicks = footer_dialog
    buttons["cancel"].setFocus()

    QTest.keyClick(buttons["cancel"], key)
    qt_app.processEvents()

    assert clicks == ["cancel"]


def test_enter_with_a_disabled_primary_runs_nothing(footer_dialog, qt_app):
    _, name_input, buttons, clicks = footer_dialog
    buttons["primary"].setEnabled(False)
    name_input.setFocus()

    QTest.keyClick(name_input, Qt.Key.Key_Return)
    qt_app.processEvents()

    assert clicks == []

"""Tests for the per-sheet load case conflict dialog."""

from __future__ import annotations

from PyQt6.QtWidgets import QComboBox

from gui.dialogs.load_case.sheet_conflict_dialog import SheetConflictDialog


def _dialog():
    files = {
        "a.xlsx": {"Story Drifts": ["TH01", "TH02"], "Story Forces": ["TH01"]},
        "b.xlsx": {"Story Drifts": ["TH01"], "Story Forces": ["TH02"]},
    }
    return SheetConflictDialog(files, {"TH01", "TH02"})


def test_defaults_to_first_file_and_lists_only_conflicting_sheets(qt_app):
    dialog = _dialog()
    assert dialog.get_resolution() == {"Story Drifts": {"TH01": "a.xlsx"}}
    combos = dialog.findChildren(QComboBox)
    assert len(combos) == 1
    assert combos[0].currentText() == "a.xlsx"


def test_skip_and_file_choices_update_the_resolution(qt_app):
    dialog = _dialog()
    combo = dialog.findChildren(QComboBox)[0]

    combo.setCurrentIndex(combo.count() - 1)
    assert combo.currentText() == "Skip (don't import)"
    assert dialog.get_resolution() == {"Story Drifts": {"TH01": None}}

    combo.setCurrentIndex(combo.findText("b.xlsx"))
    assert dialog.get_resolution() == {"Story Drifts": {"TH01": "b.xlsx"}}

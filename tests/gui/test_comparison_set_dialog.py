"""Tests for result type availability in the comparison set dialog.

A comparison only makes sense when every selected result set holds the result
type, so types missing from one side are taken off the table rather than stored
and rendered as empty sections.
"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QDialog

from gui.dialogs.comparison.comparison_set_dialog import ComparisonSetDialog


class _ResultSet:
    def __init__(self, id: int, name: str):
        self.id = id
        self.name = name


class _StubDataService:
    """Stands in for DataAccessService with a fixed per-result-set inventory."""

    def __init__(self, global_types, element_types, joint_types):
        self._global = global_types
        self._element = element_types
        self._joint = joint_types

    @staticmethod
    def _collect(source, result_set_ids):
        found = set()
        for result_set_id in result_set_ids:
            found.update(source.get(result_set_id, set()))
        return sorted(found)

    def get_available_types(self, result_set_ids):
        from services.data_access import AvailableResultTypes

        return AvailableResultTypes(
            global_types=self._collect(self._global, result_set_ids),
            element_types=self._collect(self._element, result_set_ids),
            joint_types=self._collect(self._joint, result_set_ids),
        )

    @staticmethod
    def check_comparison_set_duplicate(project_id, name):
        return False


@pytest.fixture
def dialog(qt_app, monkeypatch):
    """Dialog over two sets: DES has everything, MCE has no joints or braces."""
    service = _StubDataService(
        global_types={1: {"Drifts", "Forces"}, 2: {"Drifts", "Forces"}},
        element_types={
            1: {"WallShears_V2", "BraceAxials"},
            2: {"WallShears_V2"},
        },
        joint_types={1: {"SoilPressures_Min"}, 2: set()},
    )
    monkeypatch.setattr(
        "gui.dialogs.comparison.comparison_set_dialog.DataAccessService",
        lambda session_factory: service,
    )
    return ComparisonSetDialog(1, [_ResultSet(1, "DES"), _ResultSet(2, "MCE")], None)


def _enabled(dialog):
    return sorted(rt for rt, cb in dialog.result_type_checkboxes.items() if cb.isEnabled())


def _disabled(dialog):
    return sorted(rt for rt, cb in dialog.result_type_checkboxes.items() if not cb.isEnabled())


def test_types_missing_from_one_set_are_disabled(dialog):
    assert _enabled(dialog) == ["Drifts", "Forces", "WallShears"]
    assert _disabled(dialog) == ["BraceAxials", "SoilPressures"]


def test_disabled_types_are_not_stored(dialog):
    assert sorted(dialog.selected_result_types) == ["Drifts", "Forces", "WallShears"]
    assert sorted(dialog.get_comparison_data()["result_types"]) == [
        "Drifts",
        "Forces",
        "WallShears",
    ]


def test_disabled_type_explains_which_set_lacks_it(dialog):
    assert dialog.result_type_checkboxes["SoilPressures"].toolTip() == "No data in: MCE"
    assert "SoilPressures" in dialog.availability_hint.text()
    assert dialog.availability_hint.isHidden() is False


def test_select_all_does_not_re_enable_unavailable_types(dialog):
    dialog._select_all_result_types()

    assert not dialog.result_type_checkboxes["SoilPressures"].isChecked()
    assert sorted(dialog.selected_result_types) == ["Drifts", "Forces", "WallShears"]


def test_narrowing_to_one_set_restores_its_own_types(dialog):
    dialog.result_set_checkboxes[2].setChecked(False)
    dialog._select_all_result_types()

    assert _disabled(dialog) == []
    assert sorted(dialog.selected_result_types) == [
        "BraceAxials",
        "Drifts",
        "Forces",
        "SoilPressures",
        "WallShears",
    ]


def test_reselecting_the_second_set_drops_them_again(dialog):
    dialog.result_set_checkboxes[2].setChecked(False)
    dialog._select_all_result_types()
    dialog.result_set_checkboxes[2].setChecked(True)

    assert _disabled(dialog) == ["BraceAxials", "SoilPressures"]
    assert sorted(dialog.selected_result_types) == ["Drifts", "Forces", "WallShears"]


def test_enter_in_the_name_field_creates_instead_of_cancelling(dialog, qt_app, dispose_after):
    """Enter after typing the name runs the primary action, not Cancel."""
    dispose_after(dialog)
    dialog.show()
    qt_app.processEvents()
    dialog.name_input.setFocus()
    QTest.keyClicks(dialog.name_input, "COM1")

    QTest.keyClick(dialog.name_input, Qt.Key.Key_Return)
    qt_app.processEvents()

    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.get_comparison_data()["name"] == "COM1"


def test_reactions_wall_and_brace_hinges_are_selectable(qt_app, monkeypatch):
    service = _StubDataService(
        global_types={1: set(), 2: set()},
        element_types={
            1: {
                "WallShearHinges_Displacement",
                "BraceAxialHinges_Displacement",
            },
            2: {
                "WallShearHinges_Displacement",
                "BraceAxialHinges_Displacement",
            },
        },
        joint_types={
            1: {"JointReactions_Max", "JointReactions_Min"},
            2: {"JointReactions_Max", "JointReactions_Min"},
        },
    )
    monkeypatch.setattr(
        "gui.dialogs.comparison.comparison_set_dialog.DataAccessService",
        lambda session_factory: service,
    )

    comparison_dialog = ComparisonSetDialog(
        1,
        [_ResultSet(1, "DES"), _ResultSet(2, "MCE")],
        None,
    )

    assert _enabled(comparison_dialog) == [
        "BraceAxialHinges",
        "JointReactions",
        "WallShearHinges",
    ]
    assert comparison_dialog.result_type_checkboxes["BraceAxialHinges"].isChecked()
    assert comparison_dialog.result_type_checkboxes["JointReactions"].isChecked()
    assert comparison_dialog.result_type_checkboxes["WallShearHinges"].isChecked()


class _ComparisonSet:
    def __init__(
        self, id: int, name: str, result_set_ids: list, result_types: list, description: str = ""
    ):
        self.id = id
        self.name = name
        self.result_set_ids = result_set_ids
        self.result_types = result_types
        self.description = description


def test_comparison_set_dialog_edit_mode(qt_app, monkeypatch):
    """Test that ComparisonSetDialog pre-populates fields in edit mode."""
    service = _StubDataService(
        global_types={1: {"Drifts", "Forces"}, 2: {"Drifts", "Forces"}},
        element_types={1: {"WallShears_V2"}, 2: {"WallShears_V2"}},
        joint_types={1: set(), 2: set()},
    )
    monkeypatch.setattr(
        "gui.dialogs.comparison.comparison_set_dialog.DataAccessService",
        lambda session_factory: service,
    )

    cs = _ComparisonSet(
        id=10,
        name="ExistingComparison",
        result_set_ids=[1, 2],
        result_types=["Drifts"],
        description="A test comparison",
    )

    edit_dialog = ComparisonSetDialog(
        project_id=1,
        result_sets=[_ResultSet(1, "DES"), _ResultSet(2, "MCE")],
        session_factory=None,
        comparison_set=cs,
    )

    assert edit_dialog.name_input.text() == "ExistingComparison"
    assert edit_dialog.desc_input.text() == "A test comparison"
    assert edit_dialog.create_btn.text() == "Save Changes"
    assert "Edit Comparison Set" in edit_dialog.windowTitle()
    assert edit_dialog.result_type_checkboxes["Drifts"].isChecked()
    assert not edit_dialog.result_type_checkboxes["Forces"].isChecked()
    assert not edit_dialog.result_type_checkboxes["WallShears"].isChecked()

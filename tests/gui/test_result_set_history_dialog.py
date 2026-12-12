"""The result set history view states what is recorded, unknown, mixed and orphaned (plan P6)."""

from dataclasses import replace
from datetime import datetime

import pytest
from PyQt6.QtWidgets import QLabel, QPushButton

from gui.dialogs import manage_results_dialog
from gui.dialogs.result_set_history_dialog import ResultSetHistoryDialog, event_row, summary_lines
from services.data_access import ImportEventInfo, ResultSetHistory

EVENT = ImportEventInfo(
    recorded_at=datetime(2026, 12, 12, 9, 30),
    operation="nltha_import",
    outcome="complete",
    result_set_name="DES",
    scope={"load_cases_by_family": {"Story Drifts": ["LC1"]}},
    sources=[{"name": "A.xlsx", "sha256": "c" * 64}],
    rps_version="2.27.0",
    code_commit="0123456789abcdef" + "0" * 24,
    code_dirty=False,
    lock_sha256="b" * 64,
    python_version="3.11.3",
    environment_verified=True,
)


@pytest.mark.parametrize(
    "history, expected",
    [
        (ResultSetHistory(), ["Not recorded."]),
        (ResultSetHistory([EVENT]), ["1 recorded import."]),
        (
            ResultSetHistory([EVENT, replace(EVENT, code_dirty=True)]),
            ["2 recorded imports.", "Mixed:"],
        ),
        (
            ResultSetHistory([replace(EVENT, verified_owner=False)]),
            ["1 recorded import.", "1 import could not be tied"],
        ),
        (ResultSetHistory([], orphaned=2), ["Not recorded.", "2 recorded imports under"]),
    ],
)
def test_summary_states_what_the_history_does_and_does_not_say(history, expected):
    lines = summary_lines(history)

    assert len(lines) == len(expected)
    for line, start in zip(lines, expected):
        assert line.startswith(start)


@pytest.mark.parametrize(
    "fields, code, environment",
    [
        ({}, "RPS 2.27.0 @ 0123456789", "Python 3.11.3, matches lock"),
        ({"code_dirty": True}, "RPS 2.27.0 @ 0123456789 + uncommitted changes", None),
        ({"code_dirty": None}, "RPS 2.27.0 @ 0123456789, changes unknown", None),
        (
            {"code_commit": None, "code_dirty": None, "environment_verified": None},
            "RPS 2.27.0, commit unknown",
            "Python 3.11.3, not checked",
        ),
        ({"environment_verified": False}, None, "Python 3.11.3, differs from lock"),
    ],
)
def test_unknown_code_and_environment_are_never_shown_as_clean(fields, code, environment):
    row = event_row(replace(EVENT, **fields))

    assert row[1:4] == ["NLTHA import", "Complete", "A.xlsx"]
    if code is not None:
        assert row[4] == code
    if environment is not None:
        assert row[5] == environment


def test_dialog_lists_the_events(qt_app, dispose_after):
    dialog = ResultSetHistoryDialog("DES", ResultSetHistory([EVENT, EVENT]))
    dispose_after(dialog)

    assert dialog.windowTitle() == "Import History: DES"
    assert dialog.table.rowCount() == 2
    assert dialog.table.item(0, 3).toolTip() == f"A.xlsx  sha256 {'c' * 64}"


def test_dialog_without_events_shows_only_the_explanation(qt_app, dispose_after):
    dialog = ResultSetHistoryDialog("DES", ResultSetHistory())
    dispose_after(dialog)

    assert dialog.table.isHidden()
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert any(text.startswith("Not recorded.") for text in texts)


def test_history_button_opens_the_sets_history(qt_app, monkeypatch, dispose_after):
    from tests.gui.test_management_dialogs import _manage_dialog

    dialog, service = _manage_dialog(monkeypatch)
    dispose_after(dialog)
    service.get_result_set_history.return_value = ResultSetHistory([EVENT])
    shown = []

    class Recorder:
        def __init__(self, name, history, parent):
            shown.append((name, history))

        def exec(self):
            return 0

    monkeypatch.setattr(manage_results_dialog, "ResultSetHistoryDialog", Recorder)
    cell = dialog.rs_table.cellWidget(1, 3)
    [history_button] = [b for b in cell.findChildren(QPushButton) if b.text() == "History"]
    history_button.click()

    service.get_result_set_history.assert_called_once_with(2)
    assert shown == [("MCE", ResultSetHistory([EVENT]))]

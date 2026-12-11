"""The pushover global import dialog tells the user what its scan could not read."""

from __future__ import annotations

import pytest

from gui.dialogs.import_ import pushover_global_import_dialog as pushover_dialog

SCAN_ERROR = "walls.xlsx, sheet 'Pier Forces' (wall results): KeyError: 'Output Case <V2>'"


def _dialog(monkeypatch, tmp_path):
    def existing(self):
        self.existing_result_sets = ["PUSH"]
        return True

    monkeypatch.setattr(
        pushover_dialog.PushoverGlobalImportDialog, "_load_existing_result_sets", existing
    )
    monkeypatch.setattr(pushover_dialog.PushoverGlobalImportDialog, "start_scan", lambda self: None)
    return pushover_dialog.PushoverGlobalImportDialog(1, "T", str(tmp_path), lambda: None)


def _scan(tmp_path, scan_errors):
    files = {
        key: []
        for key in (
            "global_files",
            "wall_files",
            "column_files",
            "beam_files",
            "brace_files",
            "reaction_files",
            "soil_pressure_files",
        )
    }
    files["global_files"] = [tmp_path / "push.xlsx"]
    return {
        **files,
        "load_cases_x": ["Push X+"],
        "load_cases_y": [],
        "scan_errors": scan_errors,
    }


@pytest.mark.parametrize("scan_errors", [[], [SCAN_ERROR]])
def test_scan_errors_are_shown_before_the_import(qt_app, monkeypatch, tmp_path, scan_errors):
    dialog = _dialog(monkeypatch, tmp_path)

    dialog.on_scan_finished(_scan(tmp_path, scan_errors))

    log = dialog.log_output.toPlainText()
    label = dialog.progress_label.text()
    if scan_errors:
        assert SCAN_ERROR in log  # in full, '<' and '>' included
        assert "1 problem" in label
        html = dialog.log_output.toHtml()
        assert html.count("#ef4444") == len(scan_errors) + 1  # heading and each error in red
    else:
        assert "problem" not in label
        assert "#ef4444" not in dialog.log_output.toHtml()
    # The workbooks the scan did read can still be imported
    assert dialog.import_btn.isEnabled()

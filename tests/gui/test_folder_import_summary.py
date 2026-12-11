"""The folder import dialog tells the outcome as it is: completed, completed with errors, or
nothing imported, with every count, skipped workbook and error in full."""

from __future__ import annotations

from PyQt6.QtWidgets import QDialog

from gui.dialogs.import_.folder_import_dialog import FolderImportDialog
from processing.import_preparation import PrescanResult
from processing.import_stats import (
    FolderImportResult,
    ImportIssue,
    SkippedWorkbook,
    SkipReason,
)

LONG_ERROR = (
    "Sheet 'Story Forces' in 160Wil_DES_Global.xlsx: column 'Output Case' not found; "
    "the header row holds ['Story', 'Case', 'Location', 'P', 'VX', 'VY', 'T', 'MX', 'MY']"
)


def _imported(**changes):
    values = dict(
        files_total=5,
        project="Tower",
        project_id=1,
        result_set_id=1,
        files_processed=4,
        project_load_cases=11,
        project_stories=6,
        record_counts={"drifts": 132, "accelerations": 0, "joint_reactions": 286},
        skipped=[
            SkippedWorkbook(
                "160Will_Joints Displacements.xlsx",
                SkipReason.NO_RECOGNISED_SHEET,
                ("Joint DisplacementsG", "Program Control"),
            )
        ],
        unrecognised_sheets={"160Wil_DES_Global.xlsx": ["Story Accelerations"]},
    )
    values.update(changes)
    return FolderImportResult(**values)


def _finish(qt_app, result):
    dialog = FolderImportDialog()
    dialog.result_set_name = "DES"
    dialog.import_btn.clicked.connect(lambda: None)  # on_finished rewires the button
    dialog.on_finished(result)
    return dialog


def test_completed_import_lists_every_non_zero_count_and_the_skips(qt_app):
    dialog = _finish(qt_app, _imported())

    assert dialog.summary_text() == "\n".join(
        [
            "Import completed.",
            "Project: Tower, result set: DES",
            "Workbooks imported: 4 of 5",
            "The project now holds 11 load case(s) and 6 story(ies).",
            "Records imported:",
            "  Story drifts: 132",
            "  Joint reactions: 286",
            "Workbooks skipped (1):",
            "  160Will_Joints Displacements.xlsx: no sheet RPS imports; "
            "sheets: Joint DisplacementsG, Program Control",
            "Sheets no importer reads (not imported):",
            "  160Wil_DES_Global.xlsx: Story Accelerations",
        ]
    )
    assert dialog.progress_label.text() == "Import completed."
    assert dialog.summary_text() in dialog.log_output.toPlainText()
    assert dialog.last_result_set_id == 1

    dialog.import_btn.click()
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_import_with_errors_lists_each_error_in_full(qt_app):
    errors = [
        ImportIssue("160Wil_DES_Global.xlsx", "Story Forces", LONG_ERROR),
        ImportIssue("160Wil_DES_Elem.xlsx", None, "Error importing pier forces: disk I/O error"),
    ]
    dialog = _finish(qt_app, _imported(errors=errors, skipped=[], unrecognised_sheets={}))

    text = dialog.summary_text()
    assert text.splitlines()[0] == "Import completed with 2 error(s)."
    assert text.endswith(
        "Errors (2):\n"
        f"  160Wil_DES_Global.xlsx / Story Forces: {LONG_ERROR}\n"
        "  160Wil_DES_Elem.xlsx: Error importing pier forces: disk I/O error"
    )
    assert "success" not in dialog.log_output.toPlainText().lower()
    assert dialog.progress_label.text() == "Import completed with 2 error(s)."

    dialog.import_btn.click()
    assert dialog.result() == QDialog.DialogCode.Accepted  # data was written: refresh


def test_nothing_imported_says_so_and_closes_as_rejected(qt_app):
    result = FolderImportResult(
        files_total=2,
        skipped=[
            SkippedWorkbook("a.xlsx", SkipReason.UNREADABLE),
            SkippedWorkbook("b.xlsx", SkipReason.NO_LOAD_CASES, ("Story Drifts",)),
        ],
        errors=[ImportIssue("a.xlsx", None, "[Errno 13] Permission denied: 'a.xlsx'")],
    )
    dialog = _finish(qt_app, result)

    assert dialog.summary_text() == "\n".join(
        [
            "Nothing was imported.",
            "Workbooks imported: 0 of 2",
            "Workbooks skipped (2):",
            "  a.xlsx: the workbook could not be read (see the errors below)",
            "  b.xlsx: no load case could be read from its importable sheets; "
            "sheets: Story Drifts",
            "Errors (1):",
            "  a.xlsx: [Errno 13] Permission denied: 'a.xlsx'",
        ]
    )
    assert dialog.progress_label.text() == "Nothing was imported."
    assert dialog.last_result_set_id is None

    dialog.import_btn.click()
    assert dialog.result() == QDialog.DialogCode.Rejected  # callers neither refresh nor report


def test_scan_shows_every_sheet_error_in_full_before_the_import(qt_app):
    dialog = FolderImportDialog()
    issues = [
        ImportIssue("160Wil_DES_Global.xlsx", "Story Forces", LONG_ERROR),
        ImportIssue("160Wil_DES_Global.xlsx", "Story Drifts", "second " + LONG_ERROR),
        ImportIssue("locked.xlsx", None, "[Errno 13] Permission denied"),
    ]

    dialog._on_scan_finished(
        PrescanResult(file_load_cases={"a.xlsx": {"Story Drifts": ["LC1"]}}, errors=issues)
    )

    log = dialog.log_output.toPlainText()
    assert f"160Wil_DES_Global.xlsx / Story Forces: {LONG_ERROR}" in log
    assert f"160Wil_DES_Global.xlsx / Story Drifts: second {LONG_ERROR}" in log
    assert "locked.xlsx: [Errno 13] Permission denied" in log
    assert dialog.progress_label.text() == "Scan found 3 problem(s)"


def test_calling_window_is_told_the_outcome_with_the_full_summary(qt_app, monkeypatch):
    """A run with errors is a warning, not a success message, and carries every detail."""
    from PyQt6.QtWidgets import QMessageBox

    from gui.dialogs.import_.folder_import_dialog import show_import_outcome

    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box))

    clean = _imported()
    failed = _imported(errors=[ImportIssue("a.xlsx", "Story Forces", LONG_ERROR)])
    show_import_outcome(None, clean, "DES", "The results browser has been refreshed.")
    show_import_outcome(None, failed, "DES", "The results browser has been refreshed.")

    assert [box.icon() for box in shown] == [
        QMessageBox.Icon.Information,
        QMessageBox.Icon.Warning,
    ]
    assert shown[0].text() == "Import completed."
    assert shown[1].text() == "Import completed with 1 error(s)."
    assert "Workbooks imported: 4 of 5" in shown[1].informativeText()
    assert LONG_ERROR in shown[1].detailedText()

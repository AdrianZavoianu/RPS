"""Pushover per-file CSV exports have the Excel exports' columns (plan R13, owner decision).

The CSV path asked the services for NLTHA data, so element, joint and global CSV files of a
pushover result set gained Avg/Max/Min columns that the Excel sheets do not have.
GUI modules are imported inside the tests, after qt_app exists.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd

TYPES = ["Drifts_X", "ColumnShears_V2", "SoilPressures_Min"]


def _frame(is_pushover):
    """Like the dataset builders: NLTHA data carries summary columns, pushover data does not."""
    frame = pd.DataFrame({"Name": ["A", "B"], "Push X": [1.0, 2.0]})
    if not is_pushover:
        frame = frame.assign(Avg=[1.0, 2.0], Max=[1.0, 2.0], Min=[1.0, 2.0])
    return frame


def _dataset(*args, is_pushover=False, **kwargs):
    return SimpleNamespace(data=_frame(is_pushover), load_case_columns=["Push X"])


def _run(tmp_path, monkeypatch, format_type):
    from gui.export import comprehensive_worker
    from gui.export.comprehensive_worker import ComprehensiveExportWorker

    monkeypatch.setattr(
        comprehensive_worker.DataAccessService,
        "get_result_set_names",
        lambda self, ids: {1: "PUSH"},
    )
    monkeypatch.setattr(
        comprehensive_worker.ExportService,
        "prepare_dataset_for_export",
        lambda self, dataset, result_type: dataset.data,
    )
    monkeypatch.setattr(
        comprehensive_worker.ExportService,
        "get_element_export_dataframe",
        lambda self, result_type, result_set_id, is_pushover=False: _frame(is_pushover),
    )
    folder = tmp_path / format_type
    worker = ComprehensiveExportWorker(
        context=MagicMock(session=MagicMock()),
        result_service=SimpleNamespace(get_standard_dataset=_dataset, get_joint_dataset=_dataset),
        result_set_ids=[1],
        result_types=TYPES,
        format_type=format_type,
        is_combined=False,
        output_file=None,
        output_folder=folder,
        analysis_context="Pushover",
    )
    outcomes = []
    worker.finished.connect(lambda *args: outcomes.append(args))
    worker.run()
    [(success, _message, _path, errors)] = outcomes
    assert success and errors == []
    return folder


def test_pushover_csv_files_have_the_excel_columns(qt_app, tmp_path, monkeypatch):
    csv_folder = _run(tmp_path, monkeypatch, "csv")
    excel_folder = _run(tmp_path, monkeypatch, "excel")

    [workbook] = excel_folder.glob("*.xlsx")
    sheets = pd.read_excel(workbook, sheet_name=None)
    csv_files = sorted(csv_folder.glob("*.csv"))
    assert len(csv_files) == len(TYPES) == len(sheets)
    for sheet in sheets.values():
        assert list(sheet.columns) == ["Name", "Push X"]
    for path in csv_files:
        assert list(pd.read_csv(path).columns) == ["Name", "Push X"], path.name

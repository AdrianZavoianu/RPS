"""Time-history import: the scan's load cases drive the import, failures and drops are reported.

GUI modules are imported inside the tests (see test_worker_outcomes.py for why).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
from database.models import Project, ResultSet, TimeSeriesGlobalCache

STEP = "Step By Step"


def _sheet(header: list, units: list, rows: list) -> pd.DataFrame:
    return pd.DataFrame([units] + rows, columns=header)


def write_th_workbook(path: Path, load_case: str) -> Path:
    """Two stories in Story Drifts; Story Forces also carries a 'Base' row per step."""
    drifts = _sheet(
        ["Story", "Output Case", "Case Type", "Step Type", "Step Number", "Direction", "Drift"],
        [None, None, None, None, None, None, None],
        [
            [story, load_case, "NonDirHist", STEP, step, direction, 0.001 * step]
            for story in ("L2", "L1")
            for direction in ("X", "Y")
            for step in (1, 2)
        ],
    )
    forces = _sheet(
        ["Story", "Output Case", "Case Type", "Step Type", "Step Number", "Location", "P", "VX"]
        + ["VY"],
        [None, None, None, None, None, None, "kN", "kN", "kN"],
        [
            [story, load_case, "NonDirHist", STEP, step, "Bottom", 0.0, 10.0 * step, 5.0 * step]
            for story in ("L2", "L1", "Base")
            for step in (1, 2)
        ],
    )
    with pd.ExcelWriter(path) as writer:
        drifts.to_excel(writer, sheet_name="Story Drifts", index=False)
        forces.to_excel(writer, sheet_name="Story Forces", index=False)
    return path


@pytest.fixture
def project_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'project.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    project = Project(name="TH")
    session.add(project)
    session.flush()
    result_set = ResultSet(project_id=project.id, name="DES", analysis_type="NLTHA")
    session.add(result_set)
    session.commit()
    ids = project.id, result_set.id
    session.close()
    yield factory, *ids
    engine.dispose()


def _run_import(factory, project_id, result_set_id, file_paths, file_load_cases, selected):
    from gui.dialogs.import_.time_history_import_workers import TimeHistoryImportWorker

    worker = TimeHistoryImportWorker(
        session_factory=factory,
        file_paths=file_paths,
        file_load_cases=file_load_cases,
        project_id=project_id,
        result_set_id=result_set_id,
        selected_load_cases=selected,
    )
    finished, errors = [], []
    worker.finished.connect(lambda *args: finished.append(args))
    worker.error.connect(errors.append)
    worker.run()
    return finished, errors


def test_import_uses_the_scan_result_and_does_not_scan_again(
    qt_app, tmp_path, monkeypatch, project_db
):
    from gui.dialogs.import_ import time_history_import_workers as workers

    factory, project_id, result_set_id = project_db
    th01 = write_th_workbook(tmp_path / "th01.xlsx", "TH01")
    th02 = write_th_workbook(tmp_path / "th02.xlsx", "TH02")
    scans = []
    real_prescan = workers.prescan_time_history_file
    monkeypatch.setattr(
        workers,
        "prescan_time_history_file",
        lambda path: scans.append(path) or real_prescan(path),
    )

    finished, errors = _run_import(
        factory,
        project_id,
        result_set_id,
        [th01, th02],
        {str(th01): "TH01", str(th02): "TH02"},
        {"TH02"},
    )

    assert errors == []
    assert scans == []
    [(results, emitted_set_id)] = finished
    assert emitted_set_id == result_set_id
    assert [r.load_case_name for r in results] == ["TH02"]
    session = factory()
    try:
        cases = {row.load_case_name for row in session.query(TimeSeriesGlobalCache)}
    finally:
        session.close()
    assert cases == {"TH02"}


def test_a_file_missing_from_the_scan_result_fails_the_import_before_writing(
    qt_app, tmp_path, project_db
):
    factory, project_id, result_set_id = project_db
    th01 = write_th_workbook(tmp_path / "th01.xlsx", "TH01")
    th02 = write_th_workbook(tmp_path / "th02.xlsx", "TH02")

    finished, errors = _run_import(
        factory, project_id, result_set_id, [th01, th02], {str(th01): "TH01"}, {"TH01", "TH02"}
    )

    assert finished == []
    [message] = errors
    assert "th02.xlsx" in message
    session = factory()
    try:
        assert session.query(TimeSeriesGlobalCache).count() == 0
    finally:
        session.close()


def test_import_reports_series_of_stories_outside_story_drifts(qt_app, tmp_path, project_db):
    factory, project_id, result_set_id = project_db
    th01 = write_th_workbook(tmp_path / "th01.xlsx", "TH01")

    finished, errors = _run_import(
        factory, project_id, result_set_id, [th01], {str(th01): "TH01"}, {"TH01"}
    )

    assert errors == []
    [([result], _)] = finished
    # 2 stories x (drifts X, Y + forces X, Y); Base forces X and Y are dropped
    assert result.records == 8
    assert result.dropped_stories == {"Base": 2}


def test_scan_lists_a_failed_file_with_its_reason(qt_app, tmp_path):
    from gui.dialogs.import_.time_history_import_workers import TimeHistoryPrescanWorker

    th01 = write_th_workbook(tmp_path / "th01.xlsx", "TH01")
    broken = tmp_path / "broken.xlsx"
    broken.write_bytes(b"not a workbook")
    no_drifts = tmp_path / "no_drifts.xlsx"
    pd.DataFrame({"a": [1]}).to_excel(no_drifts, sheet_name="Other", index=False)

    worker = TimeHistoryPrescanWorker(tmp_path)
    finished, errors = [], []
    worker.finished.connect(lambda *args: finished.append(args))
    worker.error.connect(errors.append)
    worker.run()

    assert errors == []
    [(load_cases, failed)] = finished
    assert load_cases == {str(th01): "TH01"}
    assert set(failed) == {str(broken), str(no_drifts)}
    assert "Story Drifts" in failed[str(no_drifts)]
    assert failed[str(broken)]


def _dialog(monkeypatch):
    from gui.dialogs.import_.time_history_import_dialog import TimeHistoryImportDialog

    monkeypatch.setattr(TimeHistoryImportDialog, "_load_result_sets", lambda self: None)
    return TimeHistoryImportDialog(project_id=1, project_name="T", session_factory=lambda: None)


def test_dialog_shows_failed_files_with_their_reason(qt_app, tmp_path, monkeypatch):
    dialog = _dialog(monkeypatch)
    write_th_workbook(tmp_path / "a.xlsx", "TH01")
    (tmp_path / "b.xlsx").write_bytes(b"x")
    dialog.folder_path = tmp_path
    monkeypatch.setattr(dialog, "_scan_load_cases", lambda: None)
    dialog._preview_files()

    dialog._on_scan_finished(
        {str(tmp_path / "a.xlsx"): "TH01"},
        {str(tmp_path / "b.xlsx"): "BadZipFile: File is not a zip file"},
    )

    items = [dialog.file_list.item(i) for i in range(dialog.file_list.count())]
    assert [item.text() for item in items] == [
        "a.xlsx",
        "b.xlsx - scan failed: BadZipFile: File is not a zip file",
    ]
    assert "BadZipFile" in items[1].toolTip()
    assert "b.xlsx" in dialog.status_text.toPlainText()
    assert dialog.load_case_list.selected() == ["TH01"]


def test_dialog_completion_message_names_dropped_stories(qt_app, monkeypatch):
    from processing.time_history_importer import TimeHistoryImportResult

    dialog = _dialog(monkeypatch)
    results = [
        TimeHistoryImportResult("TH01", records=8, dropped_stories={"Base": 2}),
        TimeHistoryImportResult("TH02", records=8, dropped_stories={}),
    ]

    dialog._on_finished(results, 1)

    log = dialog.status_text.toPlainText()
    assert "16 time series records imported" in log
    assert "TH01" in log and "Base (2 series)" in log
    assert "TH02:" not in log

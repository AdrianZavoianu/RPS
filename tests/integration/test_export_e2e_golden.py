"""Tracked ETABS workbooks -> folder import -> comprehensive export -> values read back.

Three tracked workbooks go through the desktop folder import into a disposable project (the
brace sheet cut to its first three story/brace row groups, copied verbatim, to keep the test
fast); the comprehensive export worker then writes them in its three modes (one workbook per
result set, one CSV per type, one combined workbook). Every exported load-case value is
compared with a value computed here, independently of the parser, from the source rows:

- Drifts (global, `Story Drifts`): the larger |Drift| of the Max/Min rows, rounded to 4
  decimals by the import; exported as a ratio (the display multiplier of 100 is removed).
- BraceAxials_Max / _Min (element, `Element Forces - Braces`): max / min P over every step
  and station row, rounded to 1 decimal.
- JointAccelerations_X (joint, `Joint Accelerations - Absolute`): the larger |UX| of the
  Max/Min rows in mm/sec2, converted to g (/ 9810) and rounded to 3 decimals.

Layouts, file and sheet names are pinned with fakes in tests/gui/test_export_worker_modes.py.
"""

from __future__ import annotations

import re
import shutil
from collections import defaultdict
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from database.models import ResultSet
from processing.folder_importer import EnhancedFolderImporter
from services.project_runtime import build_project_runtime
from services.project_service import ensure_project_context

ROOT = Path(__file__).resolve().parents[2]
GLOBAL_WORKBOOK = ROOT / "test_input" / "Typical NLTHA DES" / "160" / "160Wil_DES_Global.xlsx"
BRACE_WORKBOOK = ROOT / "test_input" / "7Bryce_DES_Braces_it3.xlsx"
JOINT_WORKBOOK = ROOT / "tests" / "resources" / "nltha" / "joint_results_trimmed.xlsx"
BRACE_SHEET = "Element Forces - Braces"
BRACE_GROUPS = 3  # leading (Story, Brace) row groups kept; ETABS writes each one contiguously

GRAVITY_MM_S2 = 9810
TYPES = ("Drifts_X", "Drifts_Y", "BraceAxials_Max", "BraceAxials_Min", "JointAccelerations_X")
# Columns that key an exported row; every column outside NOT_CASES is a load case.
KEYS = {
    "Drifts_X": ["Story"],
    "Drifts_Y": ["Story"],
    "BraceAxials_Max": ["Element", "Story"],
    "BraceAxials_Min": ["Element", "Story"],
    "JointAccelerations_X": ["Unique Name"],
}
NOT_CASES = {"Story", "Label", "Element", "Unique Name"}
NOT_CASES |= {"Avg", "Max", "Min", "Average", "Maximum", "Minimum"}


def sheet_rows(workbook: Path, sheet: str) -> list[tuple]:
    book = openpyxl.load_workbook(workbook, read_only=True, data_only=True)
    try:
        return list(book[sheet].iter_rows(values_only=True))
    finally:
        book.close()


def source_rows(workbook: Path, sheet: str) -> list[dict]:
    """Data rows of an ETABS table: title row, header row, units row, then data."""
    rows = sheet_rows(workbook, sheet)
    header = rows[1]
    return [dict(zip(header, row)) for row in rows[3:] if any(v is not None for v in row)]


def write_trimmed_braces(path: Path) -> None:
    """The brace sheet's three header rows and its first BRACE_GROUPS row groups, unchanged.

    Reading stops at the first row of the next group, so every kept group is complete.
    """
    source = openpyxl.load_workbook(BRACE_WORKBOOK, read_only=True, data_only=True)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = BRACE_SHEET
    try:
        rows = source[BRACE_SHEET].iter_rows(values_only=True)
        for _ in range(3):
            sheet.append(next(rows))
        groups = []
        for row in rows:
            if row[:2] not in groups:  # Story, Brace
                if len(groups) == BRACE_GROUPS:
                    break
                groups.append(row[:2])
            sheet.append(row)
        else:
            raise AssertionError("the brace sheet has no row after the kept groups")
    finally:
        source.close()
    book.save(path)
    book.close()


def expected_values(brace_workbook: Path) -> dict[str, dict[tuple, dict[str, float]]]:
    """{result type: {row key: {load case: value}}} from the source sheets."""
    expected: dict[str, dict] = {name: defaultdict(dict) for name in TYPES}

    drifts: dict[tuple, float] = defaultdict(float)
    for row in source_rows(GLOBAL_WORKBOOK, "Story Drifts"):
        key = (row["Direction"], row["Story"], row["Output Case"])
        drifts[key] = max(drifts[key], abs(row["Drift"]))
    for (direction, story, case), value in drifts.items():
        expected[f"Drifts_{direction}"][(story,)][case] = round(value, 4)

    axials: dict[tuple, list] = defaultdict(list)
    for row in source_rows(brace_workbook, BRACE_SHEET):
        axials[(row["Brace"], row["Story"], row["Output Case"])].append(row["P"])
    for (brace, story, case), values in axials.items():
        expected["BraceAxials_Max"][(brace, story)][case] = round(max(values), 1)
        expected["BraceAxials_Min"][(brace, story)][case] = round(min(values), 1)

    accelerations: dict[tuple, float] = defaultdict(float)
    for row in source_rows(JOINT_WORKBOOK, "Joint Accelerations - Absolute"):
        key = (str(row["Unique Name"]), row["Output Case"])
        accelerations[key] = max(accelerations[key], abs(row["UX"]))
    for (joint, case), value in accelerations.items():
        expected["JointAccelerations_X"][(joint,)][case] = round(value / GRAVITY_MM_S2, 3)

    return {name: dict(rows) for name, rows in expected.items()}


def exported_values(frame: pd.DataFrame, result_type: str) -> dict[tuple, dict[str, float]]:
    keys = KEYS[result_type]
    cases = [c for c in frame.columns if c not in NOT_CASES]
    return {
        tuple(str(row[k]) for k in keys): {case: row[case] for case in cases}
        for _, row in frame.iterrows()
    }


def run_worker(context, result_service, result_set_id, out: Path, format_type, is_combined):
    from gui.export.comprehensive_worker import ComprehensiveExportWorker

    worker = ComprehensiveExportWorker(
        context=context,
        result_service=result_service,
        result_set_ids=[result_set_id],
        result_types=list(TYPES),
        format_type=format_type,
        is_combined=is_combined,
        output_file=out / "combined.xlsx",
        output_folder=out,
    )
    if is_combined:
        out.mkdir()
    outcomes = []
    worker.finished.connect(lambda *args: outcomes.append(args))
    worker.run()
    [(success, message, _path, errors)] = outcomes
    assert success and errors == [], message


def tables_written(out: Path) -> dict[str, pd.DataFrame]:
    """{file or sheet name with the timestamp masked: table} for every file in `out`."""
    tables = {}
    for path in sorted(out.iterdir()):
        name = re.sub(r"\d{8}_\d{6}", "TS", path.name)
        if path.suffix == ".csv":
            tables[name] = pd.read_csv(path)
        else:
            for sheet, frame in pd.read_excel(path, sheet_name=None).items():
                tables[f"{name}/{sheet}"] = frame
    return tables


def test_exported_values_match_source_workbooks(isolated_application_storage, tmp_path):
    isolated_application_storage("storage")
    folder = tmp_path / "input"
    folder.mkdir()
    shutil.copy(GLOBAL_WORKBOOK, folder)
    shutil.copy(JOINT_WORKBOOK, folder)
    brace_workbook = folder / BRACE_WORKBOOK.name
    write_trimmed_braces(brace_workbook)

    context = ensure_project_context("Export E2E")
    stats = EnhancedFolderImporter(
        folder_path=str(folder),
        project_name=context.name,
        result_set_name="DES",
        session_factory=context.session_factory(),
    ).import_all()
    assert stats["errors"] == []
    assert stats["files_processed"] == 3
    with context.session() as session:
        [result_set_id] = [rs.id for rs in session.query(ResultSet).filter_by(name="DES")]

    runtime = build_project_runtime(context)
    try:
        for mode in ("excel", "csv", "combined"):
            run_worker(
                context,
                runtime.result_service,
                result_set_id,
                tmp_path / mode,
                format_type="csv" if mode == "csv" else "excel",
                is_combined=mode == "combined",
            )
    finally:
        runtime.dispose()

    locations = {
        "excel": lambda t: f"DES_NLTHA_Results_TS.xlsx/{t}",
        "csv": lambda t: f"DES_NLTHA_{t}_TS.csv",
        "combined": lambda t: f"combined.xlsx/DES_{t}",
    }
    expected = expected_values(brace_workbook)
    assert len(expected["BraceAxials_Max"]) == BRACE_GROUPS
    for mode, location in locations.items():
        tables = tables_written(tmp_path / mode)
        assert sorted(tables) == sorted(location(t) for t in TYPES), mode
        for result_type in TYPES:
            actual = exported_values(tables[location(result_type)], result_type)
            want = expected[result_type]
            assert actual.keys() == want.keys(), (mode, result_type)
            for key, by_case in want.items():
                assert actual[key] == pytest.approx(by_case, rel=1e-9, abs=1e-12), (
                    mode,
                    result_type,
                    key,
                )

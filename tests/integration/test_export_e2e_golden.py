"""Tracked ETABS workbooks -> folder import -> comprehensive export -> values read back.

Three workbooks go through the desktop folder import into a disposable project; the
comprehensive export worker then writes them in its three modes (one workbook per result
set, one CSV per type, one combined workbook). On CI the global workbook is the committed
trimmed extract; with RPS_LOCAL_DATA the full 160Wil workbook runs too. The brace workbook
is the committed extract of its first three story/brace row groups (built by
tests/resources/build_trimmed_fixtures.py). Every exported load-case value is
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

RESOURCES = Path(__file__).resolve().parents[1] / "resources" / "nltha"
GLOBAL_TRIMMED = RESOURCES / "global_trimmed.xlsx"
GLOBAL_FULL = "test_input/Typical NLTHA DES/160/160Wil_DES_Global.xlsx"  # under RPS_LOCAL_DATA
BRACE_WORKBOOK = RESOURCES / "braces_trimmed.xlsx"
JOINT_WORKBOOK = RESOURCES / "joint_results_trimmed.xlsx"
BRACE_SHEET = "Element Forces - Braces"
BRACE_GROUPS = 3  # (Story, Brace) row groups in the trimmed brace workbook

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


def expected_values(global_workbook: Path) -> dict[str, dict[tuple, dict[str, float]]]:
    """{result type: {row key: {load case: value}}} from the source sheets."""
    expected: dict[str, dict] = {name: defaultdict(dict) for name in TYPES}

    drifts: dict[tuple, float] = defaultdict(float)
    for row in source_rows(global_workbook, "Story Drifts"):
        key = (row["Direction"], row["Story"], row["Output Case"])
        drifts[key] = max(drifts[key], abs(row["Drift"]))
    for (direction, story, case), value in drifts.items():
        expected[f"Drifts_{direction}"][(story,)][case] = round(value, 4)

    axials: dict[tuple, list] = defaultdict(list)
    for row in source_rows(BRACE_WORKBOOK, BRACE_SHEET):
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


@pytest.mark.parametrize("global_source", ["trimmed", "full"])
def test_exported_values_match_source_workbooks(
    isolated_application_storage, tmp_path, project_workbook, global_source
):
    global_workbook = (
        GLOBAL_TRIMMED if global_source == "trimmed" else Path(project_workbook(GLOBAL_FULL))
    )
    isolated_application_storage("storage")
    folder = tmp_path / "input"
    folder.mkdir()
    for workbook in (global_workbook, JOINT_WORKBOOK, BRACE_WORKBOOK):
        shutil.copy(workbook, folder)

    context = ensure_project_context("Export E2E")
    stats = EnhancedFolderImporter(
        folder_path=str(folder),
        project_name=context.name,
        result_set_name="DES",
        session_factory=context.session_factory(),
    ).import_all()
    assert stats.errors == []
    assert stats.files_processed == 3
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
    expected = expected_values(global_workbook)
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

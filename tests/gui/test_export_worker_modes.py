"""The comprehensive export worker's three modes on one fake project (plan R17).

Pins what each mode writes for global, element, joint and curve results: file and sheet names,
contents, skipped items, failed items and the final message. The data layer is replaced at the
services the worker reads through; GUI modules are imported inside the tests, after qt_app.
"""

from __future__ import annotations

import re
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest

TYPES = [
    "Drifts_X",
    "Forces_Y",
    "WallShears_V2",
    "ColumnShears_V3",
    "SoilPressures_Min",
    "JointReactions_Max",
    "Accelerations_X",
    "Curves",
]
SETS = {1: "DES", 2: "MCE"}
# (result set id, result type) pairs with data; everything else has none
HAS_DATA = {
    (1, "Drifts_X"),
    (1, "WallShears_V2"),
    (1, "SoilPressures_Min"),
    (1, "JointReactions_Max"),
    (2, "Drifts_X"),
}
CURVES = {1: {"Push X": [(1, 10.0, 0.5), (2, 20.0, 1.0)], "Push Y": []}, 2: {}}


def _frame(result_set_id, result_type):
    return pd.DataFrame({"Story": ["S1", "S2"], f"{SETS[result_set_id]} {result_type}": [1.5, 2.5]})


def _dataset(result_type, result_set_id, is_pushover=False, direction=None):
    full_type = f"{result_type}_{direction}" if direction else result_type
    if full_type == "Accelerations_X":
        raise RuntimeError("broken cache row")
    if (result_set_id, full_type) not in HAS_DATA:
        return None
    return SimpleNamespace(data=_frame(result_set_id, full_type), config=None)


def _element_frame(self, result_type, result_set_id, is_pushover=False):
    if (result_set_id, result_type) not in HAS_DATA:
        return None
    return _frame(result_set_id, result_type)


@pytest.fixture
def run_export(qt_app, tmp_path, monkeypatch):
    from services.data_access import DataAccessService
    from services.export.service import ExportService

    monkeypatch.setattr(
        DataAccessService, "get_result_set_names", lambda self, ids: {i: SETS[i] for i in ids}
    )
    monkeypatch.setattr(
        DataAccessService,
        "get_pushover_cases",
        lambda self, rs_id: [
            SimpleNamespace(id=(rs_id, name), name=name) for name in CURVES[rs_id]
        ],
    )
    monkeypatch.setattr(
        DataAccessService,
        "get_pushover_curve_data",
        lambda self, case_id: [
            SimpleNamespace(step_number=s, base_shear=v, displacement=d)
            for s, v, d in CURVES[case_id[0]][case_id[1]]
        ],
    )
    monkeypatch.setattr(ExportService, "get_element_export_dataframe", _element_frame)

    def run(format_type, is_combined, set_ids=(1, 2), types=TYPES):
        from gui.export.comprehensive_worker import ComprehensiveExportWorker

        folder = tmp_path / f"{format_type}-{is_combined}-{len(set_ids)}-{len(types)}"
        worker = ComprehensiveExportWorker(
            context=MagicMock(session=MagicMock()),
            result_service=SimpleNamespace(
                get_standard_dataset=lambda result_type, direction, result_set_id, is_pushover: (
                    _dataset(result_type, result_set_id, is_pushover, direction)
                ),
                get_joint_dataset=lambda result_type, result_set_id, is_pushover: _dataset(
                    result_type, result_set_id, is_pushover
                ),
            ),
            result_set_ids=list(set_ids),
            result_types=list(types),
            format_type=format_type,
            is_combined=is_combined,
            output_file=folder / "combined.xlsx",
            output_folder=folder,
            analysis_context="Pushover",
        )
        if is_combined:
            folder.mkdir()
        progress, outcomes = [], []
        worker.progress.connect(lambda message, current, total: progress.append(message))
        worker.finished.connect(lambda *args: outcomes.append(args))
        worker.run()
        [(success, message, path, errors)] = outcomes
        files = {}
        for file in sorted(folder.iterdir()) if folder.exists() else []:
            name = re.sub(r"\d{8}_\d{6}", "TS", file.name)
            if file.suffix == ".csv":
                files[name] = pd.read_csv(file).to_dict("split")["data"]
            else:
                sheets = pd.read_excel(file, sheet_name=None)
                files[name] = {
                    sheet: [list(frame.columns), *frame.values.tolist()]
                    for sheet, frame in sheets.items()
                }
        return {
            "success": success,
            "message": message,
            "path": path.replace(str(folder), "<out>"),
            "errors": errors,
            "progress": progress,
            "files": files,
        }

    return run


def _sheet(set_name, result_type):
    return [["Story", f"{set_name} {result_type}"], ["S1", 1.5], ["S2", 2.5]]


CURVE_SHEET = [
    ["Step Number", "Base Shear (kN)", "Displacement (mm)"],
    [1, 10.0, 0.5],
    [2, 20.0, 1.0],
]
ERRORS = [
    "DES - Accelerations_X: broken cache row",
    "MCE - Accelerations_X: broken cache row",
]


def test_combined_workbook(run_export):
    out = run_export("excel", is_combined=True)

    assert out["files"] == {
        "combined.xlsx": {
            "DES_Drifts_X": _sheet("DES", "Drifts_X"),
            "DES_WallShears_V2": _sheet("DES", "WallShears_V2"),
            "DES_SoilPressures": _sheet("DES", "SoilPressures_Min"),
            "DES_JointReactions_Max": _sheet("DES", "JointReactions_Max"),
            "DES_Push X": CURVE_SHEET,
            "MCE_Drifts_X": _sheet("MCE", "Drifts_X"),
        }
    }
    assert out["success"] is True and out["errors"] == ERRORS
    assert out["path"] == "<out>\\combined.xlsx" or out["path"] == "<out>/combined.xlsx"
    assert out["message"] == (
        "Successfully exported 6 sheets (2 result sets × 8 result types)!\n\n"
        "Skipped 7 items (no data): DES_Forces_Y, DES_ColumnShears_V3, MCE_Forces_Y, "
        "MCE_WallShears_V2, MCE_ColumnShears_V3 and 2 more..."
    )
    assert out["progress"] == ["Preparing combined export..."] + [
        f"Exporting {name} - {result_type}..." for name in ("DES", "MCE") for result_type in TYPES
    ]


def test_combined_workbook_without_data_fails_and_leaves_no_file(run_export):
    out = run_export("excel", is_combined=True, set_ids=(2,), types=["Forces_Y", "Curves"])

    assert out["files"] == {}
    assert out["success"] is False and out["path"] == "" and out["errors"] == []
    assert out["message"] == (
        "No data available for the selected result types / result sets.\nSkipped: MCE_Forces_Y"
    )


def test_one_workbook_per_result_set(run_export):
    out = run_export("excel", is_combined=False)

    assert out["files"] == {
        "DES_Pushover_Results_TS.xlsx": {
            "Drifts_X": _sheet("DES", "Drifts_X"),
            "WallShears_V2": _sheet("DES", "WallShears_V2"),
            "SoilPressures": _sheet("DES", "SoilPressures_Min"),
            "JointReactions_Max": _sheet("DES", "JointReactions_Max"),
            "Curve_Push X": CURVE_SHEET,
        },
        "MCE_Pushover_Results_TS.xlsx": {"Drifts_X": _sheet("MCE", "Drifts_X")},
    }
    assert out["success"] is True and out["errors"] == ERRORS and out["path"] == "<out>"
    assert out["message"] == "Successfully exported 2 Excel file(s) with 8 result type(s) each!"
    assert out["progress"] == ["Preparing export...", "Exporting DES...", "Exporting MCE..."]


def test_one_workbook_per_result_set_skips_a_set_without_data(run_export):
    out = run_export("excel", is_combined=False, types=["WallShears_V2"])

    assert list(out["files"]) == ["DES_Pushover_Results_TS.xlsx"]
    assert out["message"] == (
        "Successfully exported 1 Excel file(s) with 1 result type(s) each!\n\n"
        "Skipped 1 result set(s) (no data): MCE"
    )


def test_csv_files(run_export):
    out = run_export("csv", is_combined=False)

    rows = lambda set_name, result_type: _sheet(set_name, result_type)[1:]  # noqa: E731
    assert out["files"] == {
        "DES_Pushover_Curve_Push X_TS.csv": CURVE_SHEET[1:],
        "DES_Pushover_Drifts_X_TS.csv": rows("DES", "Drifts_X"),
        "DES_Pushover_JointReactions_Max_TS.csv": rows("DES", "JointReactions_Max"),
        "DES_Pushover_SoilPressures_TS.csv": rows("DES", "SoilPressures_Min"),
        "DES_Pushover_WallShears_V2_TS.csv": rows("DES", "WallShears_V2"),
        "MCE_Pushover_Drifts_X_TS.csv": rows("MCE", "Drifts_X"),
    }
    assert out["success"] is True and out["path"] == "<out>"
    # A global type without data is a failed item in CSV mode; elsewhere it is skipped
    assert out["errors"] == [
        "DES - Forces_Y: No Forces_Y data found for result set 1",
        "DES - Accelerations_X: broken cache row",
        "MCE - Forces_Y: No Forces_Y data found for result set 2",
        "MCE - Accelerations_X: broken cache row",
    ]
    assert out["message"] == (
        "Successfully exported 6 CSV file(s)!\n\n"
        "Skipped 6 items (no data): DES_ColumnShears_V3, MCE_WallShears_V2, "
        "MCE_ColumnShears_V3, MCE_SoilPressures_Min, MCE_JointReactions_Max and 1 more..."
    )
    assert out["progress"] == ["Preparing export folder..."] + [
        f"Exporting {name} - {result_type}..." for name in ("DES", "MCE") for result_type in TYPES
    ]

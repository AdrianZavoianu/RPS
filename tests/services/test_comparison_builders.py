"""The global, element and joint comparison builders on the same five result sets (plan R19).

DES and MCE have data that only partly overlaps, SLE has none, a fourth set lacks the metric (or,
for joints, the joint) and id 99 does not exist. Pins the merged table, row order, the ratio,
each series' flag and warning, the dataset warnings and the display name.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pandas as pd
import pytest

from config.result_config import get_config
from services.result_service.comparison_builder import (
    build_element_comparison,
    build_global_comparison,
    build_joint_comparison,
)

NAMES = {1: "DES", 2: "MCE", 3: "SLE", 4: "OLD"}
SET_IDS = [1, 99, 3, 4, 2]


class _Repo:
    def get_by_id(self, result_set_id):
        name = NAMES.get(result_set_id)
        return SimpleNamespace(id=result_set_id, name=name) if name else None


STORY_ROWS = {
    1: {"L3": 3.0, "L2": 2.0, "L1": 1.0},
    2: {"L4": 8.0, "L2": 4.0, "L1": None},
}


def _story_dataset(result_set_id):
    if result_set_id == 3:
        return None
    rows = STORY_ROWS.get(result_set_id, {"L1": 1.0})
    data = pd.DataFrame({"Story": list(rows), "Avg": list(rows.values())})
    summary = [] if result_set_id == 4 else ["Avg", "Max", "Min"]
    return SimpleNamespace(data=data, summary_columns=summary)


def _joint_dataset(result_set_id):
    if result_set_id == 3:
        return SimpleNamespace(data=pd.DataFrame(), load_case_columns=[])
    names = ["J1", "J2"] if result_set_id != 4 else ["J2"]
    values = {1: [1.0, None, 3.0], 2: [2.0, 5.0, None], 4: [9.0, 9.0, 9.0]}[result_set_id]
    cases = ["TH01", "TH02", "TH03"] if result_set_id == 1 else ["TH02", "TH01", "TH03"]
    data = pd.DataFrame({"Unique Name": names})
    for case, value in zip(cases, values):
        data[case] = [value] * len(names)
    return SimpleNamespace(data=data, load_case_columns=cases)


def _table(dataset):
    return [
        [None if isinstance(v, float) and math.isnan(v) else v for v in row]
        for row in [list(dataset.data.columns), *dataset.data.values.tolist()]
    ]


def _series(dataset):
    return [(s.result_set_name, s.has_data, s.warning, s.values) for s in dataset.series]


def test_global_comparison():
    dataset = build_global_comparison(
        "Drifts",
        "X",
        SET_IDS,
        "Avg",
        get_config("Drifts_X"),
        lambda result_type, direction, result_set_id: _story_dataset(result_set_id),
        _Repo(),
    )

    assert _table(dataset) == [
        ["Story", "DES_Avg", "SLE_Avg", "OLD_Avg", "MCE_Avg", "MCE/DES"],
        ["L3", 3.0, None, None, None, None],
        ["L2", 2.0, None, None, 4.0, 2.0],
        ["L1", 1.0, None, None, None, None],
        ["L4", None, None, None, 8.0, None],
    ]
    assert _series(dataset) == [
        ("DES", True, None, {"L3": 3.0, "L2": 2.0, "L1": 1.0}),
        ("SLE", False, "No data for Drifts_X", {}),
        ("OLD", False, "Metric 'Avg' not available", {}),
        ("MCE", True, None, {"L4": 8.0, "L2": 4.0}),
    ]
    assert dataset.warnings == [
        "Result set ID 99 not found",
        "SLE has no data for Drifts X",
        "OLD: Metric 'Avg' not available for Drifts",
    ]
    assert (dataset.metric, dataset.direction, dataset.meta.result_set_id) == ("Avg", "X", 1)
    assert dataset.meta.display_name.startswith("Comparison: ")


def test_element_comparison():
    calls = []

    def fetch(element_id, result_type, direction, result_set_id):
        calls.append((element_id, result_type, direction, result_set_id))
        return _story_dataset(result_set_id)

    dataset = build_element_comparison(
        "WallShears",
        "V2",
        7,
        SET_IDS,
        "Avg",
        get_config("WallShears_V2"),
        fetch,
        _Repo(),
    )

    assert calls == [(7, "WallShears", "V2", rs) for rs in (1, 3, 4, 2)]
    assert _table(dataset)[0] == ["Story", "DES_Avg", "SLE_Avg", "OLD_Avg", "MCE_Avg", "MCE/DES"]
    assert _table(dataset)[2] == ["L2", 2.0, None, None, 4.0, 2.0]
    assert _series(dataset)[1:3] == [
        ("SLE", False, "No data for element", {}),
        ("OLD", False, "Metric 'Avg' not available", {}),
    ]
    assert dataset.warnings == [
        "Result set ID 99 not found",
        "SLE has no data for this element",
        "OLD: Metric 'Avg' not available",
    ]
    assert dataset.meta.display_name.endswith("(Element 7)")


def test_joint_comparison():
    dataset = build_joint_comparison(
        "SoilPressures_Min",
        "J1",
        SET_IDS,
        get_config("SoilPressures_Min"),
        lambda result_type, result_set_id: _joint_dataset(result_set_id),
        _Repo(),
    )

    assert _table(dataset) == [
        ["Load Case", "DES_Avg", "SLE_Avg", "OLD_Avg", "MCE_Avg", "MCE/DES"],
        ["TH01", 1.0, None, None, 5.0, 5.0],
        ["TH03", 3.0, None, None, None, None],
        ["TH02", None, None, None, 2.0, None],
    ]
    assert _series(dataset) == [
        ("DES", True, None, {"TH01": 1.0, "TH03": 3.0}),
        ("SLE", False, "No data for SoilPressures_Min", {}),
        ("OLD", False, "No data for J1", {}),
        ("MCE", True, None, {"TH02": 2.0, "TH01": 5.0}),
    ]
    assert dataset.warnings == [
        "Result set ID 99 not found",
        "SLE has no data for SoilPressures_Min",
        "OLD has no data for J1",
    ]
    assert (dataset.metric, dataset.direction) == ("Avg", "")
    assert dataset.meta.display_name.endswith(" - J1")


@pytest.mark.parametrize("builder", ["global", "joint"])
def test_no_data_anywhere_gives_an_empty_table(builder):
    if builder == "global":
        dataset = build_global_comparison(
            "Drifts", "X", [3], "Avg", get_config("Drifts_X"), lambda *a: None, _Repo()
        )
        assert list(dataset.data.columns) == ["Story"]
    else:
        dataset = build_joint_comparison(
            "SoilPressures_Min",
            "J1",
            [3],
            get_config("SoilPressures_Min"),
            lambda result_type, result_set_id: _joint_dataset(result_set_id),
            _Repo(),
        )
        assert list(dataset.data.columns) == ["Load Case"]
    assert dataset.data.empty

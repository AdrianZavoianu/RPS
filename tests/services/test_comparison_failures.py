"""A result set whose data fails to load shows as failed and is logged; the rest compare (R5)."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pandas as pd
import pytest

from config.result_config import get_config
from services.result_service.comparison_builder import (
    build_element_comparison,
    build_global_comparison,
    build_joint_comparison,
    build_load_case_comparison,
)

NAMES = {1: "DES", 2: "MCE"}


class _Repo:
    def get_by_id(self, result_set_id):
        return SimpleNamespace(id=result_set_id, name=NAMES[result_set_id])


def _dataset(result_set_id):
    data = pd.DataFrame({"Story": ["L2", "L1"], "TH01": [0.2, 0.1], "Avg": [0.2, 0.1]})
    data["Max"] = data["Avg"]
    data["Min"] = data["Avg"]
    data["Shell Object"] = "F1"
    data["Unique Name"] = "F1"
    return SimpleNamespace(
        data=data, load_case_columns=["TH01"], summary_columns=["Avg", "Max", "Min"]
    )


def _fetch(result_set_id, *args, **kwargs):
    if result_set_id == 2 or 2 in args:
        raise RuntimeError("cache unreadable")
    return _dataset(result_set_id)


def _global():
    return build_global_comparison(
        "Drifts",
        "X",
        [1, 2],
        "Avg",
        get_config("Drifts_X"),
        lambda result_type, direction, rs: _fetch(rs),
        _Repo(),
    )


def _element():
    return build_element_comparison(
        "WallShears",
        "V2",
        7,
        [1, 2],
        "Avg",
        get_config("WallShears_V2"),
        lambda element_id, result_type, direction, rs: _fetch(rs),
        _Repo(),
    )


def _joint():
    return build_joint_comparison(
        "SoilPressures_Min",
        "F1",
        [1, 2],
        get_config("SoilPressures_Min"),
        lambda result_type, rs: _fetch(rs),
        _Repo(),
    )


@pytest.mark.parametrize("build", [_global, _element, _joint], ids=["global", "element", "joint"])
def test_failed_series_is_marked_and_logged(build, caplog):
    with caplog.at_level(logging.ERROR, logger="services.result_service.comparison_builder"):
        dataset = build()

    failed = [series for series in dataset.series if series.result_set_name == "MCE"]
    assert failed and not failed[0].has_data and "cache unreadable" in failed[0].warning
    assert any(s.has_data for s in dataset.series if s.result_set_name == "DES")
    assert any("MCE" in w and "cache unreadable" in w for w in dataset.warnings)
    [record] = caplog.records
    assert record.exc_info and "MCE" in record.getMessage()


def test_load_case_comparison_logs_a_failed_set(caplog):
    with caplog.at_level(logging.ERROR, logger="services.result_service.comparison_builder"):
        dataset = build_load_case_comparison(
            "Drifts", "X", [1, 2], get_config("Drifts_X"), _fetch, _Repo()
        )

    assert dataset.warnings == ["MCE: Error loading data - cache unreadable"]
    [record] = caplog.records
    assert record.exc_info and "MCE" in record.getMessage()


def _all_joints(fetch):
    from services.result_service.comparison_builder import build_all_joints_comparison

    return build_all_joints_comparison(
        "SoilPressures_Min",
        [1, 2],
        get_config("SoilPressures_Min"),
        lambda result_type, rs: fetch(rs),
        _Repo(),
    )


def test_all_joints_comparison_raises_when_a_set_fails_to_load():
    with pytest.raises(
        RuntimeError, match="^MCE: error loading SoilPressures_Min - cache unreadable$"
    ):
        _all_joints(_fetch)


@pytest.mark.parametrize(
    "empty",
    [None, SimpleNamespace(data=pd.DataFrame(), load_case_columns=[])],
    ids=["none", "empty"],
)
def test_all_joints_comparison_leaves_out_a_set_without_data(empty):
    datasets = _all_joints(lambda rs: empty if rs == 2 else _dataset(rs))

    assert [(name, cases) for name, _, cases in datasets] == [("DES", ["TH01"])]

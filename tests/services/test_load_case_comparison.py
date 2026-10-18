"""Tests for the per-load-case breakdown behind a comparison."""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from config.result_config import get_config
from services.result_service.comparison_builder import build_load_case_comparison


class _StubResultSetRepo:
    def __init__(self, names: dict):
        self._names = names

    def get_by_id(self, result_set_id: int):
        name = self._names.get(result_set_id)
        return SimpleNamespace(id=result_set_id, name=name) if name else None


def _dataset(stories, load_cases, values):
    """Minimal stand-in for ResultDataset: Story column plus one column per load case."""
    data = {"Story": stories}
    for index, load_case in enumerate(load_cases):
        data[load_case] = [row[index] for row in values]
    return SimpleNamespace(data=pd.DataFrame(data), load_case_columns=list(load_cases))


def _build(datasets, names, result_type="Drifts", direction="X"):
    return build_load_case_comparison(
        result_type=result_type,
        direction=direction,
        result_set_ids=list(names),
        config=get_config(f"{result_type}_{direction}"),
        fetch_dataset=lambda rs_id: datasets.get(rs_id),
        result_set_repo=_StubResultSetRepo(names),
    )


NAMES = {1: "DES", 2: "MCE"}


def test_one_panel_per_shared_load_case():
    result = _build(
        {
            1: _dataset(["L02", "L01"], ["TH01", "TH02"], [[0.5, 0.6], [0.3, 0.4]]),
            2: _dataset(["L02", "L01"], ["TH01", "TH02"], [[0.9, 1.0], [0.6, 0.7]]),
        },
        NAMES,
    )

    assert [panel.load_case for panel in result.panels] == ["TH01", "TH02"]
    assert result.result_set_names == ["DES", "MCE"]
    assert result.stories == ["L02", "L01"]
    assert result.warnings == []


def test_values_align_with_stories_per_result_set():
    result = _build(
        {
            1: _dataset(["L02", "L01"], ["TH01"], [[0.5], [0.3]]),
            2: _dataset(["L02", "L01"], ["TH01"], [[0.9], [0.6]]),
        },
        NAMES,
    )

    assert result.panels[0].values == {"DES": [0.5, 0.3], "MCE": [0.9, 0.6]}


def test_load_case_missing_from_one_set_is_excluded():
    """A panel with only one side is not a comparison."""
    result = _build(
        {
            1: _dataset(["L01"], ["TH01", "TH02"], [[0.5, 0.6]]),
            2: _dataset(["L01"], ["TH01"], [[0.9]]),
        },
        NAMES,
    )

    assert [panel.load_case for panel in result.panels] == ["TH01"]
    assert result.warnings == ["Load cases missing from one or more result sets (excluded): TH02"]


def test_story_missing_from_one_set_becomes_none():
    result = _build(
        {
            1: _dataset(["L02", "L01"], ["TH01"], [[0.5], [0.3]]),
            2: _dataset(["L01"], ["TH01"], [[0.6]]),
        },
        NAMES,
    )

    assert result.panels[0].values == {"DES": [0.5, 0.3], "MCE": [None, 0.6]}


def test_result_set_without_data_is_reported_not_fatal():
    result = _build({1: _dataset(["L01"], ["TH01"], [[0.5]]), 2: None}, NAMES)

    assert result.result_set_names == ["DES"]
    assert [panel.load_case for panel in result.panels] == ["TH01"]
    assert "MCE has no data for this result type" in result.warnings


def test_fetch_error_is_captured_as_a_warning():
    def explode(_result_set_id):
        raise RuntimeError("database gone")

    result = build_load_case_comparison(
        result_type="Drifts",
        direction="X",
        result_set_ids=[1],
        config=get_config("Drifts_X"),
        fetch_dataset=explode,
        result_set_repo=_StubResultSetRepo(NAMES),
    )

    assert result.panels == []
    assert result.warnings == ["DES: Error loading data - database gone"]


def test_no_data_at_all_returns_empty_dataset():
    result = _build({1: None, 2: None}, NAMES)

    assert result.panels == []
    assert result.stories == []
    assert result.result_set_names == []


def test_meta_names_the_mode():
    result = _build(
        {
            1: _dataset(["L01"], ["TH01"], [[0.5]]),
            2: _dataset(["L01"], ["TH01"], [[0.9]]),
        },
        NAMES,
    )

    assert result.meta.display_name.startswith("Comparison by load case:")
    assert result.config.unit == "%"


@pytest.mark.parametrize("shared", [["TH01"], ["TH01", "TH02", "TH03"]])
def test_panel_order_follows_the_first_result_set(shared):
    reversed_cases = list(reversed(shared))
    result = _build(
        {
            1: _dataset(["L01"], shared, [[0.1] * len(shared)]),
            2: _dataset(["L01"], reversed_cases, [[0.2] * len(shared)]),
        },
        NAMES,
    )

    assert [panel.load_case for panel in result.panels] == shared

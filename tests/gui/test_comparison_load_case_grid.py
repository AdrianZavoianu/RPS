"""Tests for the per-load-case comparison grid and its mode switch."""

from __future__ import annotations

import pandas as pd
import pyqtgraph as pg
import pytest

from config.result_config import get_config
from gui.result_views.comparison_load_case_grid import (
    ComparisonLoadCaseGrid,
    result_set_color,
)
from gui.result_views.comparison_view import ComparisonResultView
from services.result_service import (
    ComparisonDataset,
    LoadCaseComparisonDataset,
    LoadCaseComparisonPanel,
    ResultDatasetMeta,
)

STORIES = ["L03", "L02", "L01"]


def _load_case_dataset(load_cases=("TH01", "TH02", "TH03"), warnings=None):
    config = get_config("Drifts_X")
    panels = [
        LoadCaseComparisonPanel(
            load_case=name,
            values={
                "DES": [0.5 + index, 0.4 + index, 0.3 + index],
                "MCE": [0.9 + index, 0.8 + index, 0.7 + index],
            },
        )
        for index, name in enumerate(load_cases)
    ]
    return LoadCaseComparisonDataset(
        result_type="Drifts",
        direction="X",
        config=config,
        stories=list(STORIES),
        result_set_names=["DES", "MCE"],
        panels=panels,
        meta=ResultDatasetMeta("Drifts", "X", 1, "Comparison by load case: Drifts"),
        warnings=list(warnings or []),
    )


def _averaged_dataset():
    config = get_config("Drifts_X")
    data = pd.DataFrame({"Story": STORIES, "DES_Avg": [0.5, 0.4, 0.3], "MCE_Avg": [0.9, 0.8, 0.7]})
    return ComparisonDataset(
        result_type="Drifts",
        direction="X",
        metric="Avg",
        config=config,
        series=[],
        data=data,
        meta=ResultDatasetMeta("Drifts", "X", 1, "Comparison: Drifts"),
    )


def _curves(plot):
    return [item for item in plot.getPlotItem().items if isinstance(item, pg.PlotDataItem)]


def _story_labels(plot):
    levels = plot.getAxis("left")._tickLevels
    return [label for _, label in levels[0]] if levels else []


# ---------------------------------------------------------------------------
# Grid
# ---------------------------------------------------------------------------


def test_grid_builds_one_panel_per_load_case(qt_app):
    grid = ComparisonLoadCaseGrid()

    grid.set_dataset(_load_case_dataset())

    assert grid.panel_count() == 3
    titles = [plot.getPlotItem().titleLabel.text for plot in grid._panels]
    assert titles == ["<b>TH01</b>", "<b>TH02</b>", "<b>TH03</b>"]


def test_each_panel_draws_every_result_set(qt_app):
    grid = ComparisonLoadCaseGrid()

    grid.set_dataset(_load_case_dataset())

    for plot in grid._panels:
        curves = _curves(plot)
        assert len(curves) == 2
        assert [c.opts["pen"].color().name() for c in curves] == [
            result_set_color(0),
            result_set_color(1),
        ]


def test_panels_share_one_value_range(qt_app):
    """Panels are only comparable at a glance if their x-axes match."""
    grid = ComparisonLoadCaseGrid()

    grid.set_dataset(_load_case_dataset())

    ranges = [tuple(plot.getViewBox().viewRange()[0]) for plot in grid._panels]
    assert len(set(ranges)) == 1


def test_story_labels_only_on_the_first_column(qt_app):
    grid = ComparisonLoadCaseGrid()
    grid.resize(700, 600)  # two columns at this width

    grid.set_dataset(_load_case_dataset(load_cases=("TH01", "TH02", "TH03", "TH04")))
    grid._arrange(2)

    assert _story_labels(grid._panels[0]) == STORIES
    assert _story_labels(grid._panels[1]) == []
    assert _story_labels(grid._panels[2]) == STORIES
    assert _story_labels(grid._panels[3]) == []


def test_reflow_moves_labels_to_the_new_first_column(qt_app):
    grid = ComparisonLoadCaseGrid()
    grid.set_dataset(_load_case_dataset(load_cases=("TH01", "TH02", "TH03", "TH04")))

    grid._arrange(2)
    assert _story_labels(grid._panels[2]) == STORIES

    grid._arrange(3)
    assert _story_labels(grid._panels[2]) == []
    assert _story_labels(grid._panels[3]) == STORIES


def test_column_count_never_exceeds_the_available_width(qt_app):
    grid = ComparisonLoadCaseGrid()

    grid.resize(300, 600)
    assert grid._desired_columns() == 1

    grid.resize(1600, 600)
    assert grid._desired_columns() == ComparisonLoadCaseGrid.MAX_COLUMNS


def test_panels_keep_the_averaged_plot_proportions(qt_app):
    """Squat panels waste width and cramp the story axis - keep them portrait."""
    grid = ComparisonLoadCaseGrid()
    grid.set_dataset(_load_case_dataset())

    for width in (1800, 900, 620, 400):
        grid.resize(width, 800)
        columns = grid._desired_columns()
        ratio = grid._panel_width(columns) / grid._panel_height(columns)
        assert 0.7 <= ratio <= 1.0, f"{width}px -> ratio {ratio}"


def test_panel_height_follows_panel_width(qt_app):
    grid = ComparisonLoadCaseGrid()
    grid.set_dataset(_load_case_dataset())

    grid.resize(600, 800)
    narrow = grid._panel_height(1)
    grid.resize(1600, 800)
    wide = grid._panel_height(1)

    assert wide > narrow


def test_tall_panels_make_the_page_scroll(qt_app):
    """Vertical scrolling is the trade for readable panels."""
    grid = ComparisonLoadCaseGrid()
    grid.resize(900, 500)
    grid.set_dataset(_load_case_dataset(load_cases=tuple(f"TH{i:02d}" for i in range(1, 12))))
    grid._arrange(grid._desired_columns())

    assert grid._grid_host.sizeHint().height() > grid._scroll.viewport().height()


def test_new_dataset_starts_at_the_top(qt_app):
    """Switching result type must not drop the reader mid-page."""
    grid = ComparisonLoadCaseGrid()
    grid.resize(900, 500)
    grid.set_dataset(_load_case_dataset(load_cases=tuple(f"TH{i:02d}" for i in range(1, 12))))
    grid._arrange(grid._desired_columns())

    scrollbar = grid._scroll.verticalScrollBar()
    scrollbar.setRange(0, 1500)
    scrollbar.setValue(1500)

    grid.set_dataset(_load_case_dataset())

    assert scrollbar.value() == 0


def test_warnings_are_surfaced(qt_app):
    grid = ComparisonLoadCaseGrid()

    grid.set_dataset(_load_case_dataset(warnings=["Load cases missing: TH09"]))

    assert "TH09" in grid._message.text()


def test_empty_dataset_explains_itself(qt_app):
    grid = ComparisonLoadCaseGrid()

    grid.set_dataset(_load_case_dataset(load_cases=()))

    assert grid.panel_count() == 0
    assert "No load cases are shared" in grid._message.text()


def test_clear_removes_panels(qt_app):
    grid = ComparisonLoadCaseGrid()
    grid.set_dataset(_load_case_dataset())

    grid.clear()

    assert grid.panel_count() == 0
    assert grid._grid.count() == 0


# ---------------------------------------------------------------------------
# Mode switch
# ---------------------------------------------------------------------------


def test_mode_buttons_sit_at_the_right(qt_app):
    view = ComparisonResultView()

    layout = view._average_button.parent().layout()
    order = [
        layout.itemAt(i).widget().text() if layout.itemAt(i).widget() else "<stretch>"
        for i in range(layout.count())
    ]

    assert order == ["<stretch>", "Average", "By load case"]


def test_view_starts_on_the_averaged_page(qt_app):
    view = ComparisonResultView()

    view.set_dataset(_averaged_dataset(), _load_case_dataset())

    assert view._pages.currentIndex() == 0
    assert view._load_case_button.isEnabled()


def test_switching_modes_changes_page(qt_app):
    view = ComparisonResultView()
    view.set_dataset(_averaged_dataset(), _load_case_dataset())

    view._set_mode(average=False)
    assert view._pages.currentIndex() == 1
    assert view.load_case_grid.panel_count() == 3

    view._set_mode(average=True)
    assert view._pages.currentIndex() == 0


@pytest.mark.parametrize(
    "load_case_dataset", [None, _load_case_dataset(load_cases=())], ids=["missing", "empty"]
)
def test_mode_is_disabled_without_shared_load_cases(qt_app, load_case_dataset):
    view = ComparisonResultView()

    view.set_dataset(_averaged_dataset(), load_case_dataset)

    assert not view._load_case_button.isEnabled()
    assert view._pages.currentIndex() == 0

"""Tests for the story-scoped joint views (drifts, accelerations, displacements).

Their plot and table show one story at a time, driven by the story selector in
the content header. The selection is shared, so moving between plot and table -
or between result types - keeps the level the user picked.
"""

from __future__ import annotations

from functools import partial

import pandas as pd
import pytest

from config.analysis_types import AnalysisType
from config.result_config import get_config
from gui.project_detail import event_handlers
from gui.project_detail.content import build_content_area
from gui.project_detail.loaders import foundation
from services.result_service import ResultDataset, ResultDatasetMeta

STORIES = ["L07", "L06", "BML"]
LOAD_CASES = ["TH01", "TH02"]


def _joint_dataset(result_type: str) -> ResultDataset:
    """Two joints per story, already ordered top-of-building first."""
    rows = []
    for index, story in enumerate(STORIES):
        for label in ("1", "2"):
            rows.append(
                {
                    "Story": story,
                    "Label": label,
                    "Unique Name": f"{index}{label}",
                    "TH01": 1.0 + index,
                    "TH02": 2.0 + index,
                }
            )
    return ResultDataset(
        meta=ResultDatasetMeta(result_type, "", 1, f"{result_type} display"),
        data=pd.DataFrame(rows),
        config=get_config(result_type),
        load_case_columns=list(LOAD_CASES),
        summary_columns=[],
    )


class _FakeWindow:
    """Minimal stand-in for ProjectDetailWindow for the loader functions."""

    def __init__(self, area, datasets=None):
        self._area = area
        self._datasets = datasets
        self.controller = type(
            "Controller", (), {"get_active_context": lambda self: AnalysisType.NLTHA}
        )()
        self.view_controller = type(
            "ViewController", (), {"apply_mapping_to_headers": lambda self, cols, rs: cols}
        )()
        self.result_service = type(
            "Service",
            (),
            {"get_joint_dataset": lambda self_, rt, rs, is_pushover=False: self._lookup(rt)},
        )()

    def _lookup(self, result_type):
        if self._datasets is None:
            return _joint_dataset(result_type)
        return self._datasets.get(result_type)

    @property
    def content_area(self):
        return self._area


@pytest.fixture
def window(qt_app):
    """Content area wired to the story selector exactly as the real window is."""
    area = build_content_area()
    win = _FakeWindow(area)
    area.story_selector.currentIndexChanged.connect(
        lambda _index: event_handlers.on_story_selection_changed(win, area.current_story())
    )
    return win


def _stories_in_selector(area):
    return [area.story_selector.itemText(i) for i in range(area.story_selector.count())]


# ---------------------------------------------------------------------------
# Story selector
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "loader, result_type",
    [
        (partial(foundation.load_story_joint_plot, result_type="JointDrifts_X"), "JointDrifts_X"),
        (partial(foundation.load_story_joint_table, result_type="JointDrifts_Y"), "JointDrifts_Y"),
        (
            partial(foundation.load_story_joint_plot, result_type="JointAccelerations_X"),
            "JointAccelerations_X",
        ),
        (
            partial(foundation.load_story_joint_table, result_type="JointAccelerations_Y"),
            "JointAccelerations_Y",
        ),
        (
            partial(foundation.load_story_joint_plot, result_type="JointDisplacements_X"),
            "JointDisplacements_X",
        ),
        (
            partial(foundation.load_story_joint_table, result_type="JointDisplacements_Y"),
            "JointDisplacements_Y",
        ),
    ],
)
def test_selector_lists_every_story_in_building_order(window, loader, result_type):
    area = window.content_area

    loader(window, 1, area)

    assert _stories_in_selector(area) == STORIES
    assert area.current_story() == STORIES[0]


def test_plot_shows_only_the_selected_story(window):
    area = window.content_area

    foundation.load_story_joint_plot(window, 1, area, "JointDrifts_X")

    plotted = area.soil_pressure_plot_widget.current_data
    assert set(plotted["Story"]) == {"L07"}
    assert len(plotted) == 2


def test_table_drops_the_story_column_and_labels_the_joint(window):
    area = window.content_area

    foundation.load_story_joint_table(window, 1, area, "JointDrifts_X")

    headers = [
        area.beam_rotations_table.horizontalHeaderItem(i).text()
        for i in range(area.beam_rotations_table.columnCount())
    ]
    assert headers[0] == "Joint"
    assert "Story" not in headers
    assert area.beam_rotations_table.rowCount() == 2


def test_story_carries_from_plot_to_table(window):
    """The whole point of sharing the selector between the two views."""
    area = window.content_area
    foundation.load_story_joint_plot(window, 1, area, "JointDrifts_X")

    area.story_selector.setCurrentIndex(1)  # L06
    assert area.current_story() == "L06"

    foundation.load_story_joint_table(window, 1, area, "JointDrifts_X")

    assert area.current_story() == "L06"
    assert "L06" in area.content_title.text()


@pytest.mark.parametrize(
    "loader",
    [
        partial(foundation.load_story_joint_plot, result_type="JointAccelerations_Y"),
        partial(foundation.load_story_joint_plot, result_type="JointDisplacements_Y"),
    ],
)
def test_story_carries_across_result_types(window, loader):
    """Drifts, accelerations and displacements share one story selection."""
    area = window.content_area
    foundation.load_story_joint_plot(window, 1, area, "JointDrifts_X")
    area.story_selector.setCurrentIndex(2)  # BML

    loader(window, 1, area)

    assert area.current_story() == "BML"
    assert area.soil_pressure_plot_widget.current_data["Story"].unique().tolist() == ["BML"]


def test_changing_story_re_renders_the_active_view(window):
    area = window.content_area
    area.show_beam_table()
    foundation.load_story_joint_table(window, 1, area, "JointDrifts_X")

    area.story_selector.setCurrentIndex(1)

    assert "L06" in area.content_title.text()
    assert area.beam_rotations_table.rowCount() == 2


def test_story_falls_back_when_missing_from_the_new_dataset(window):
    area = window.content_area
    foundation.load_story_joint_plot(window, 1, area, "JointDrifts_X")
    area.story_selector.setCurrentIndex(2)
    assert area.current_story() == "BML"

    # A dataset that only covers the upper level
    limited = _joint_dataset("JointDrifts_Y")
    limited.data = limited.data[limited.data["Story"] == "L07"].reset_index(drop=True)
    window._datasets = {"JointDrifts_Y": limited}

    foundation.load_story_joint_plot(window, 1, area, "JointDrifts_Y")

    assert area.current_story() == "L07"


# ---------------------------------------------------------------------------
# Empty data
# ---------------------------------------------------------------------------


def test_selector_is_hidden_when_there_is_no_data(qt_app):
    area = build_content_area()
    win = _FakeWindow(area, datasets={"JointDrifts_X": None})

    foundation.load_story_joint_plot(win, 1, area, "JointDrifts_X")

    assert area.story_selector_row.isHidden()
    # The status bar is hidden; the message is shown in the content area (R5)
    assert area.message_label.text() == "No joint drifts data available"
    assert not area.message_label.isHidden()


def test_empty_table_explains_itself(qt_app):
    area = build_content_area()
    win = _FakeWindow(area, datasets={"JointAccelerations_X": None})

    foundation.load_story_joint_table(win, 1, area, "JointAccelerations_X")

    assert area.beam_rotations_table.item(0, 0).text() == "No joint accelerations data available"


def test_other_views_hide_the_selector(window):
    area = window.content_area
    foundation.load_story_joint_plot(window, 1, area, "JointDrifts_X")
    assert not area.story_selector_row.isHidden()

    area.show_standard()

    assert area.story_selector_row.isHidden()

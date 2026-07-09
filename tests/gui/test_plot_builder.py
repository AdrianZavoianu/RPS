"""Tests for the PlotBuilder helper (gui.components.plot_builder)."""

import pyqtgraph as pg
import pytest

from config.result_config import get_config
from gui.components.plot_builder import PlotBuilder


@pytest.fixture
def builder(qt_app):
    widget = pg.PlotWidget()
    plot_builder = PlotBuilder(widget, get_config("Drifts"))
    yield plot_builder
    widget.close()


def test_setup_axes_sets_story_ticks_and_default_labels(builder):
    builder.setup_axes(["Base", "L1"])

    # _tickLevels is where AxisItem.setTicks stores its data (pyqtgraph
    # private attr; stable across the pinned version).
    left_axis = builder.plot.getAxis("left")
    assert left_axis._tickLevels == [[(0, "Base"), (1, "L1")]]
    assert left_axis.labelText == "Building Height"
    assert builder.plot.getAxis("bottom").labelText == builder.config.y_label


def test_set_story_range_applies_padding_and_ignores_zero_stories(builder):
    builder.set_story_range(3)
    y_min, y_max = builder.plot.viewRange()[1]
    assert y_min == pytest.approx(-0.08)
    assert y_max == pytest.approx(2.08)

    builder.set_story_range(0)
    assert builder.plot.viewRange()[1] == pytest.approx([y_min, y_max])


def test_set_value_range_applies_asymmetric_padding(builder):
    builder.set_value_range(0.0, 10.0)

    x_min, x_max = builder.plot.viewRange()[0]
    assert x_min == pytest.approx(-0.2)
    assert x_max == pytest.approx(11.5)


def test_dynamic_tick_spacing_uses_1_2_5_pattern_and_small_range_cap(builder):
    axis = builder.plot.getAxis("bottom")

    # 100/6 = 16.7 -> normalized 1.67 -> nice value 2 -> interval 20.
    builder.set_dynamic_tick_spacing("bottom", 0.0, 100.0)
    assert axis._tickSpacing[0][0] == pytest.approx(20.0)
    assert axis._tickSpacing[1][0] == pytest.approx(10.0)

    # 5/3 = 1.67 -> interval 2.0, capped to 0.5 for drift-style ranges <= 5.
    builder.set_dynamic_tick_spacing("bottom", 0.0, 5.0, num_intervals=3)
    assert axis._tickSpacing[0][0] == pytest.approx(0.5)

    # Zero range is a no-op.
    spacing_before = axis._tickSpacing
    builder.set_dynamic_tick_spacing("bottom", 2.0, 2.0)
    assert axis._tickSpacing == spacing_before


def test_set_title_bolds_text(builder):
    builder.set_title("Drifts X")

    assert builder.plot.getPlotItem().titleLabel.text == "<b>Drifts X</b>"

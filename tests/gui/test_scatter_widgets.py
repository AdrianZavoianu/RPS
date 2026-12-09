"""Scatter widgets: the hover crosshair, result-set legend and joint axis labels (plan R19).

Reads only what the user sees (axis labels, legend text and colours, the crosshair's value
format and visibility), so it holds while the widgets move to the shared parts.
"""

from __future__ import annotations

import pandas as pd
import pyqtgraph as pg
import pytest
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QApplication, QLabel

from gui.all_rotations_widget import AllRotationsWidget
from gui.comparison_all_rotations_widget import ComparisonAllRotationsWidget
from gui.comparison_joint_scatter_widget import ComparisonJointScatterWidget
from gui.result_views.comparison_view import ComparisonPlotWidget
from gui.soil_pressure_plot_widget import SoilPressurePlotWidget


def _crosshair(widget):
    [line] = [
        item
        for item in widget.plot_widget.getPlotItem().items
        if isinstance(item, pg.InfiniteLine) and getattr(item, "label", None) is not None
    ]
    return line


def _legend(widget):
    """Legend rows as (names, swatch colours); removed rows are deleted first."""
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    labels = widget.findChildren(QLabel)
    texts = [label.text() for label in labels if label.text()]
    colours = [
        label.styleSheet().split("background-color:")[1].split(";")[0].strip()
        for label in labels
        if not label.text() and "background-color:" in label.styleSheet()
    ]
    return texts, colours


def _rotations(story_values):
    return pd.DataFrame(
        {
            "Story": [story for story, _ in story_values],
            "StoryOrder": [i for i, _ in enumerate(story_values)],
            "Rotation": [value for _, value in story_values],
            "Element": "W1",
        }
    )


@pytest.mark.parametrize("widget_class", [AllRotationsWidget, ComparisonAllRotationsWidget])
def test_crosshair_follows_the_axis_unit_and_survives_a_replot(qt_app, widget_class):
    widget = widget_class()
    line = _crosshair(widget)
    assert not line.isVisible()

    widget.set_x_label("Brace Axial Force (kN)")
    assert line.label.format == "{value:.0f} kN"

    if widget_class is AllRotationsWidget:
        frame = _rotations([("L2", 1.0), ("L1", -2.0)])
        widget.load_dataset(frame, frame)
    else:
        widget.load_comparison_datasets([("DES", _rotations([("L1", 1.0)]))])
    assert _crosshair(widget) is line
    assert widget.plot_widget.getAxis("bottom").labelText == "Brace Axial Force (kN)"

    widget.clear_data()
    assert _crosshair(widget) is line
    assert not line.isVisible()


def test_rotation_comparison_legend_names_each_set_in_its_colour(qt_app):
    widget = ComparisonAllRotationsWidget()
    sets = [(name, _rotations([("L1", 1.0)])) for name in ("DES", "MCE", "SLE")]

    widget.load_comparison_datasets(sets)
    assert _legend(widget) == (["DES", "MCE", "SLE"], ["#f97316", "#3b82f6", "#10b981"])

    widget.load_comparison_datasets(sets[:1])
    assert _legend(widget)[0] == ["DES"]

    widget.clear_data()
    assert _legend(widget) == ([], [])


JOINT_COMPARISON_LABELS = [
    ("SoilPressures", "Soil Pressure (kN/m²)"),
    ("VerticalDisplacements", "Vertical Displacement (mm)"),
    ("JointDrifts", "Joint Drift [%]"),
    ("JointAccelerations", "Joint Acceleration (g)"),
    ("JointDisplacements", "Joint Displacement (mm)"),
    ("JointReactions_Max", "Reaction FZ - Compression (kN)"),
    ("JointReactions_Min", "Reaction FZ - Tension (kN)"),
]


@pytest.mark.parametrize("result_type,label", JOINT_COMPARISON_LABELS)
def test_joint_comparison_axis_and_legend(qt_app, result_type, label):
    widget = ComparisonJointScatterWidget()
    frame = pd.DataFrame({"Shell Object": ["F1"], "Unique Name": ["7"], "TH01": [-1.5]})

    widget.load_comparison_datasets(
        [("DES", frame, ["TH01"]), ("MCE", frame, ["TH01"])], result_type
    )

    assert widget.plot_widget.getAxis("left").labelText == label
    assert widget.plot_widget.getAxis("bottom").labelText == "Load Case"
    assert _legend(widget)[0] == ["DES", "MCE"]


SOIL_PLOT_LABELS = [
    ({}, "Soil Pressure (kN/m²)"),
    ({"result_type": "VerticalDisplacements"}, "Vertical Displacement (mm)"),
    ({"result_type": "JointDrifts_X"}, "Joint Drift X [%]"),
    ({"result_type": "JointDrifts_Y"}, "Joint Drift Y [%]"),
    ({"result_type": "JointDisplacements_X"}, "Joint Displacement UX (mm)"),
    ({"result_type": "JointDisplacements_Y"}, "Joint Displacement UY (mm)"),
    ({"result_type": "JointAccelerations_X"}, "Joint Acceleration UX (g)"),
    ({"result_type": "JointAccelerations_Y"}, "Joint Acceleration UY (g)"),
    ({"value_label": "Reaction FZ - Tension (kN)"}, "Reaction FZ - Tension (kN)"),
]


@pytest.mark.parametrize("options,label", SOIL_PLOT_LABELS)
def test_joint_plot_value_axis(qt_app, options, label):
    widget = SoilPressurePlotWidget()
    frame = pd.DataFrame({"Shell Object": ["F1"], "Unique Name": ["7"], "TH01": [-1.5]})

    widget.load_dataset(frame, ["TH01"], **options)

    assert widget.plot_widget.getAxis("left").labelText == label
    assert widget.histogram_widget.getAxis("bottom").labelText == label


def test_comparison_view_legend(qt_app):
    plot = ComparisonPlotWidget()

    plot._add_legend_item(plot.plot_container, "#f97316", "DES")
    plot._add_legend_item(plot.plot_container, "#3b82f6", "MCE")
    assert _legend(plot) == (["DES", "MCE"], ["#f97316", "#3b82f6"])

    plot.clear_plots()
    assert _legend(plot) == ([], [])

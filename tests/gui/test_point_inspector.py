"""Tests for the scatter-plot point inspection mode."""

from __future__ import annotations

import pandas as pd
import pyqtgraph as pg
import pytest
from PyQt6.QtCore import QPointF, Qt

from gui.all_rotations_widget import AllRotationsWidget
from gui.components.point_inspector import (
    JOINT_IDENTITY_FIELDS,
    PINNED_HIGHLIGHT_ITEM_NAME,
    PINNED_READOUT_ITEM_NAME,
    ROTATION_IDENTITY_FIELDS,
    PointInspector,
    build_row_payloads,
    create_plot_toggle,
    format_crosshair_template,
    format_point_value,
    payload_to_html,
)
from gui.soil_pressure_plot_widget import SoilPressurePlotWidget


def _hover(inspector, plot, x, y):
    """Simulate a hover at data coordinates and return the resolved payload."""
    view_box = plot.getViewBox()
    inspector._on_mouse_moved((view_box.mapViewToScene(QPointF(x, y)),))
    if not inspector._label.isVisible():
        return None
    hit = inspector._nearest_point(x, y, view_box.viewPixelSize())
    return hit[2] if hit else None


class _FakeClickEvent:
    """Mock pyqtgraph MouseClickEvent for testing."""

    def __init__(self, pos, button=Qt.MouseButton.LeftButton, is_double=False):
        self._pos = pos
        self._button = button
        self._double = is_double
        self.accepted = False

    def button(self):
        return self._button

    def double(self):
        return self._double

    def scenePos(self):
        return self._pos

    def pos(self):
        return self._pos

    def accept(self):
        self.accepted = True


def _click(inspector, plot, x, y, button=Qt.MouseButton.LeftButton, is_double=False):
    """Simulate a click at data coordinates."""
    view_box = plot.getViewBox()
    scene_pos = view_box.mapViewToScene(QPointF(x, y))
    ev = _FakeClickEvent(scene_pos, button=button, is_double=is_double)
    inspector._on_mouse_clicked(ev)
    return ev


def _click_label(inspector, label):
    """Simulate a click at the center of a label item's bounding box."""
    center = label.sceneBoundingRect().center()
    ev = _FakeClickEvent(center)
    inspector._on_mouse_clicked(ev)
    return ev


# ---------------------------------------------------------------------------
# Payload construction
# ---------------------------------------------------------------------------


def test_build_row_payloads_uses_available_identity_columns():
    df = pd.DataFrame(
        {
            "Element": ["B29"],
            "UniqueName": ["117"],
            "Story": ["L08"],
            "LoadCase": ["TH03"],
            "Hinge": ["SB8"],
            "GeneratedHinge": ["B29H4"],
            "Rotation": [1.25],
        }
    )

    payload = build_row_payloads(
        df, "Rotation", "R3 Plastic Rotation (%)", ROTATION_IDENTITY_FIELDS
    )[0]

    assert list(payload) == [
        "R3 Plastic Rotation (%)",
        "Element",
        "Unique name",
        "Story",
        "Load case",
        "Hinge",
        "Generated hinge",
    ]
    assert payload["R3 Plastic Rotation (%)"] == "1.25 %"
    assert payload["Generated hinge"] == "B29H4"


def test_build_row_payloads_skips_missing_columns_and_adds_extra():
    df = pd.DataFrame({"Element": ["C1"], "Story": ["L01"], "Rotation": [0.4]})

    payload = build_row_payloads(
        df,
        "Rotation",
        "Column Rotation (%)",
        ROTATION_IDENTITY_FIELDS,
        extra={"Envelope": "Max"},
    )[0]

    assert "Unique name" not in payload  # column absent from the dataset
    assert "Direction" not in payload
    assert payload["Envelope"] == "Max"


def test_build_row_payloads_drops_duplicate_identifiers():
    """Quad gauges use the gauge name as their unique name - show it once."""
    df = pd.DataFrame({"Element": ["P3-6"], "UniqueName": ["P3-6"], "Rotation": [0.05]})

    payload = build_row_payloads(df, "Rotation", "Quad Rotation (%)", ROTATION_IDENTITY_FIELDS)[0]

    assert payload["Element"] == "P3-6"
    assert "Unique name" not in payload


def test_build_row_payloads_omits_empty_values():
    df = pd.DataFrame({"Story": ["L07"], "Label": [None], "Unique Name": ["1292"], "v": [1.0]})

    payload = build_row_payloads(df, "v", "Joint Drift X [%]", JOINT_IDENTITY_FIELDS)[0]

    assert "Joint" not in payload
    assert payload["Unique name"] == "1292"


# ---------------------------------------------------------------------------
# Hover behaviour
# ---------------------------------------------------------------------------


@pytest.fixture
def inspector_plot(qt_app):
    plot = pg.PlotWidget()
    plot.resize(600, 400)
    inspector = PointInspector(plot)
    scatter = pg.ScatterPlotItem(x=[0.0, 5.0], y=[0.0, 5.0])
    plot.addItem(scatter)
    plot.setXRange(-1, 6, padding=0)
    plot.setYRange(-1, 6, padding=0)
    inspector.add_points(
        scatter, [{"Value": "1.0", "Element": "A"}, {"Value": "2.0", "Element": "B"}]
    )
    return inspector, plot


def test_inspector_is_inert_until_enabled(inspector_plot):
    inspector, plot = inspector_plot

    assert not inspector.is_enabled()
    assert _hover(inspector, plot, 0.0, 0.0) is None


def test_inspector_reports_hovered_point(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    payload = _hover(inspector, plot, 5.0, 5.0)

    assert payload == {"Value": "2.0", "Element": "B"}
    assert inspector._marker.isVisible()


def test_inspector_hides_away_from_points(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)
    _hover(inspector, plot, 0.0, 0.0)

    assert _hover(inspector, plot, 2.5, 2.5) is None
    assert not inspector._marker.isVisible()


def test_disabling_hides_the_readout(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)
    _hover(inspector, plot, 0.0, 0.0)
    assert inspector._label.isVisible()

    inspector.set_enabled(False)

    assert not inspector._label.isVisible()


def test_begin_plot_forgets_previous_points(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    inspector.begin_plot()

    assert _hover(inspector, plot, 0.0, 0.0) is None


# ---------------------------------------------------------------------------
# Pinning and click behaviour
# ---------------------------------------------------------------------------


def test_click_pins_inspected_point(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    ev = _click(inspector, plot, 0.0, 0.0)

    assert ev.accepted
    assert inspector.pinned_count() == 1
    assert inspector.pinned_payloads() == [{"Value": "1.0", "Element": "A"}]
    # Transient hover should be hidden
    assert not inspector._label.isVisible()
    assert not inspector._marker.isVisible()

    # Check pinned items are on plot
    pinned_items = [
        item
        for item in plot.items()
        if getattr(item, "objectName", lambda: "")()
        in (
            PINNED_HIGHLIGHT_ITEM_NAME,
            PINNED_READOUT_ITEM_NAME,
        )
    ]
    assert len(pinned_items) == 2


def test_multiple_points_can_be_pinned(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    _click(inspector, plot, 0.0, 0.0)
    _click(inspector, plot, 5.0, 5.0)

    assert inspector.pinned_count() == 2
    payloads = inspector.pinned_payloads()
    assert {"Value": "1.0", "Element": "A"} in payloads
    assert {"Value": "2.0", "Element": "B"} in payloads


def test_second_click_deactivates_pinned_point(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    # First click pins
    _click(inspector, plot, 0.0, 0.0)
    assert inspector.pinned_count() == 1

    # Second click deactivates
    _click(inspector, plot, 0.0, 0.0)
    assert inspector.pinned_count() == 0
    # Hover overlay is restored for the current mouse position
    assert inspector._label.isVisible()
    assert inspector._marker.isVisible()


def test_clicking_pinned_label_deactivates_point(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    _click(inspector, plot, 0.0, 0.0)
    assert inspector.pinned_count() == 1

    pinned_point = list(inspector._pinned.values())[0]
    ev = _click_label(inspector, pinned_point.label)

    assert ev.accepted
    assert inspector.pinned_count() == 0


def test_hover_over_pinned_point_hides_transient_overlay(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    # Pin point at (0, 0)
    _click(inspector, plot, 0.0, 0.0)
    assert inspector.pinned_count() == 1

    # Hover over pinned point (0, 0)
    _hover(inspector, plot, 0.0, 0.0)
    assert not inspector._label.isVisible()

    # Hover over unpinned point (5, 5)
    payload = _hover(inspector, plot, 5.0, 5.0)
    assert payload == {"Value": "2.0", "Element": "B"}
    assert inspector._label.isVisible()


def test_click_on_empty_space_does_not_unpin(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    _click(inspector, plot, 0.0, 0.0)
    assert inspector.pinned_count() == 1

    # Click empty coordinate far from any point
    _click(inspector, plot, 2.5, 2.5)
    assert inspector.pinned_count() == 1


def test_disabling_inspector_clears_pinned_points(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    _click(inspector, plot, 0.0, 0.0)
    _click(inspector, plot, 5.0, 5.0)
    assert inspector.pinned_count() == 2

    inspector.set_enabled(False)
    assert inspector.pinned_count() == 0


def test_begin_plot_clears_pinned_points(inspector_plot):
    inspector, plot = inspector_plot
    inspector.set_enabled(True)

    _click(inspector, plot, 0.0, 0.0)
    assert inspector.pinned_count() == 1

    inspector.begin_plot()
    assert inspector.pinned_count() == 0


def test_click_ignored_when_disabled(inspector_plot):
    inspector, plot = inspector_plot
    assert not inspector.is_enabled()

    _click(inspector, plot, 0.0, 0.0)
    assert inspector.pinned_count() == 0


def test_payload_to_html_pinned_badge():
    html_unpinned = payload_to_html({"Value": "1.0", "Element": "A"}, pinned=False)
    assert "PINNED" not in html_unpinned

    html_pinned = payload_to_html({"Value": "1.0", "Element": "A"}, pinned=True)
    assert "PINNED" in html_pinned


# ---------------------------------------------------------------------------
# Widget integration
# ---------------------------------------------------------------------------


def test_rotations_widget_registers_identified_points(qt_app, rotations_df_max, rotations_df_min):
    widget = AllRotationsWidget()
    widget.set_x_label("Quad Rotation (%)")
    widget.load_dataset(rotations_df_max, rotations_df_min)

    payloads = [p for _, points in widget._inspector._entries for p in points]

    assert payloads
    sample = payloads[0]
    assert "Quad Rotation (%)" in sample
    assert sample["Element"] in set(rotations_df_max["Element"])
    assert sample["Envelope"] in {"Max", "Min"}


def test_joint_widget_registers_identified_points(qt_app):
    df = pd.DataFrame(
        {
            "Story": ["L07", "L07"],
            "Label": ["1", "2"],
            "Unique Name": ["1292", "1518"],
            "TH01": [1.43, 1.55],
        }
    )
    widget = SoilPressurePlotWidget()
    widget.load_dataset(df, ["TH01"], result_type="JointDrifts_X")

    payloads = [p for _, points in widget._inspector._entries for p in points]

    assert len(payloads) == 2
    assert payloads[0] == {
        "Joint Drift X [%]": "1.43 %",
        "Story": "L07",
        "Joint": "1",
        "Unique name": "1292",
        "Load case": "TH01",
    }


def test_create_plot_toggle_starts_checked(qt_app):
    toggle = create_plot_toggle("Inspect", "tooltip")

    assert toggle.text() == "Inspect"
    assert toggle.isChecked()
    assert toggle.toolTip() == "tooltip"

    toggle_unchecked = create_plot_toggle("Inspect", "tooltip", checked=False)
    assert not toggle_unchecked.isChecked()


def test_format_point_value_forces():
    assert format_point_value(1000.4, "Brace Axial Force (kN)") == "1000 kN"
    assert format_point_value(12345.67, "Brace Axial Force (kN)") == "12346 kN"
    assert "," not in format_point_value(12345.67, "Brace Axial Force (kN)")


def test_format_point_value_displacements():
    assert format_point_value(7.123, "Wall Shear Hinge U2 Plastic Displacement (mm)") == "7.1 mm"
    assert format_point_value(7.08, "Vertical Displacement (mm)") == "7.1 mm"


def test_format_point_value_drifts():
    assert format_point_value(0.0234, "Quad Rotation (%)") == "0.02 %"
    assert format_point_value(1.456, "Story Drifts") == "1.46 %"


def test_format_crosshair_template():
    assert format_crosshair_template("Brace Axial Force (kN)") == "{value:.0f} kN"
    assert (
        format_crosshair_template("Wall Shear Hinge U2 Plastic Displacement (mm)")
        == "{value:.1f} mm"
    )
    assert format_crosshair_template("Quad Rotation (%)") == "{value:.2f} %"


def test_payload_to_html_omits_result_type_header():
    html = payload_to_html({"Brace Axial Force (kN)": "1000 kN", "Element": "BR1"})
    assert "1000 kN" in html
    assert "Brace Axial Force (kN)" not in html
    assert "Element" in html
    assert "BR1" in html

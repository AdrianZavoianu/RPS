"""Parts the scatter and comparison plots share: the hover crosshair, the result-set legend
and palette, and the joint value axis labels."""

from __future__ import annotations

from typing import List, Optional

import pyqtgraph as pg
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from gui.components.point_inspector import format_crosshair_template
from gui.design_tokens import PALETTE

# One colour per result set of a point-scatter comparison, in set order. The line
# comparisons use their own palette (result_views/comparison_load_case_grid.py), so a set can
# change colour between the two views.
# TODO: one palette for both once the owner picks it (R19 note); remove this note then.
SCATTER_SET_COLORS = ("#f97316", "#3b82f6", "#10b981", "#ef4444", "#8b5cf6", "#ec4899")


def scatter_set_color(index: int) -> str:
    return SCATTER_SET_COLORS[index % len(SCATTER_SET_COLORS)]


class HoverCrosshair:
    """A dashed vertical line that follows the mouse over a plot and labels its x value.

    Create it before a PointInspector on the same plot: the inspector chains onto the hover
    hook installed here. ``plot.clear()`` removes the line; call ``reattach()`` after it.
    """

    def __init__(self, plot_widget: pg.PlotWidget):
        color = QColor(PALETTE["accent_secondary"])
        self._plot = plot_widget
        self._enabled = True
        self.line = pg.InfiniteLine(
            angle=90,
            movable=False,
            pen=pg.mkPen(color, width=1, style=Qt.PenStyle.DashLine),
            label="{value:.2f} %",
            labelOpts={
                "position": 0.04,  # 0 = bottom of line, 1 = top
                "color": color,
                "fill": pg.mkBrush(QColor(22, 27, 34, 220)),  # dark semi-transparent bg
                "movable": False,
            },
        )
        self.reattach()
        # Rate-limited mouse-move signal (~60 fps)
        self._proxy = pg.SignalProxy(
            plot_widget.scene().sigMouseMoved, rateLimit=60, slot=self._on_mouse_moved
        )
        plot_widget.getViewBox().hoverEvent = self._on_hover

    def reattach(self) -> None:
        """Put the (hidden) line back on the plot after ``plot.clear()``."""
        self._plot.addItem(self.line, ignoreBounds=True)
        self.line.setVisible(False)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        if not enabled:
            self.line.setVisible(False)

    def set_unit(self, axis_label: str) -> None:
        """Format the hover value with the unit of the x-axis label."""
        self.line.label.setFormat(format_crosshair_template(axis_label))

    def _on_mouse_moved(self, evt) -> None:
        if not self._enabled:
            return
        pos = evt[0]  # SignalProxy wraps events in a tuple
        if not self._plot.sceneBoundingRect().contains(pos):
            self.line.setVisible(False)
            return
        self.line.setPos(self._plot.getViewBox().mapSceneToView(pos).x())
        self.line.setVisible(True)

    def _on_hover(self, ev) -> None:
        if ev.isExit():
            self.line.setVisible(False)


class ResultSetLegend(QWidget):
    """Colour square plus name per series, stacked beside a plot."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet("background-color: transparent;")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 0, 0, 0)
        self._layout.setSpacing(8)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.items: List[QWidget] = []

    def add(self, color: str, label: str) -> None:
        item = QWidget()
        row = QHBoxLayout(item)
        row.setContentsMargins(8, 0, 0, 0)
        row.setSpacing(8)

        swatch = QLabel()
        swatch.setStyleSheet(f"""
            QLabel {{
                background-color: {color};
                border: none;
                border-radius: 2px;
                min-width: 12px;
                max-width: 12px;
                min-height: 12px;
                max-height: 12px;
            }}
        """)
        text = QLabel(label)
        text.setStyleSheet("""
            QLabel {
                color: #d1d5db;
                font-size: 11pt;
                font-weight: 600;
                background-color: transparent;
                border: none;
            }
        """)
        row.addWidget(swatch)
        row.addWidget(text)
        row.addStretch()

        self._layout.addWidget(item)
        self.items.append(item)

    def clear(self) -> None:
        for item in self.items:
            self._layout.removeWidget(item)
            item.deleteLater()
        self.items.clear()


def joint_value_label(result_type: str) -> str:
    """Value-axis label of a joint result type, with or without a _X/_Y/_Min/_Max suffix."""
    base, _, suffix = result_type.partition("_")
    if base == "SoilPressures":
        return "Soil Pressure (kN/m²)"
    if base == "VerticalDisplacements":
        return "Vertical Displacement (mm)"
    if base == "JointReactions" and suffix in ("Max", "Min"):
        side = "Compression" if suffix == "Max" else "Tension"
        return f"Reaction FZ - {side} (kN)"
    axis = suffix if suffix in ("X", "Y") else ""
    if base == "JointDrifts":
        return f"Joint Drift {axis} [%]" if axis else "Joint Drift [%]"
    if base == "JointDisplacements":
        return f"Joint Displacement U{axis} (mm)" if axis else "Joint Displacement (mm)"
    if base == "JointAccelerations":
        return f"Joint Acceleration U{axis} (g)" if axis else "Joint Acceleration (g)"
    raise ValueError(f"No value axis label for joint result type {result_type!r}")

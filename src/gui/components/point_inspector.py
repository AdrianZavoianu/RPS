"""Hover inspection for scatter plots of individual data points.

Provides a toggleable "Inspect" mode - the point-level counterpart to the
crosshair - that highlights the data point nearest the cursor and shows its
value together with the identification of its host element/joint (label,
unique name, story, load case, ...).

Usage:
    self._inspector = PointInspector(self.plot_widget)
    ...
    self.plot_widget.clear()
    self._inspector.begin_plot()          # re-attach overlays, forget old points
    scatter = pg.ScatterPlotItem(x=xs, y=ys, ...)
    self.plot_widget.addItem(scatter)
    self._inspector.add_points(scatter, payloads)   # one dict per point
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Union

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QObject, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QCheckBox

from gui.design_tokens import PALETTE
from gui.icons.qss import qss_icon_url

ACCENT = PALETTE["accent_secondary"]  # "#67e8f9"

# Object names for the inspector overlays so callers/tests can tell them apart
# from the plotted data layers.
HIGHLIGHT_ITEM_NAME = "inspect-highlight"
READOUT_ITEM_NAME = "inspect-readout"
PINNED_HIGHLIGHT_ITEM_NAME = "inspect-pinned-highlight"
PINNED_READOUT_ITEM_NAME = "inspect-pinned-readout"
_LABEL_BG = "rgba(22, 27, 34, 0.95)"
_LABEL_BORDER = PALETTE["border_default"]
_LABEL_TEXT = PALETTE["text_primary"]
_LABEL_MUTED = PALETTE["text_muted"]
_LABEL_VALUE = PALETTE["accent_secondary"]


def _get_toggle_style() -> str:
    checkmark_url = qss_icon_url("state.checkmark", "#ffffff")
    return f"""
    QCheckBox {{
        color: {PALETTE['text_secondary']};
        font-size: 11px;
        spacing: 5px;
    }}
    QCheckBox:hover {{
        color: {PALETTE['text_primary']};
    }}
    QCheckBox::indicator {{
        width: 13px; height: 13px;
        border: 1px solid {PALETTE['border_default']};
        border-radius: 3px;
        background: {PALETTE['bg_tertiary']};
    }}
    QCheckBox::indicator:hover {{
        border-color: {PALETTE['accent_primary']};
        background: {PALETTE['bg_secondary']};
    }}
    QCheckBox::indicator:checked {{
        background: {PALETTE['accent_primary']};
        border-color: {PALETTE['accent_primary']};
        image: url("{checkmark_url}");
    }}
"""


# Host identification carried by the all-rotations scatter datasets, in the
# order it appears in the readout. Only the columns present are shown, so the
# same tuple serves quad, column and beam rotations.
ROTATION_IDENTITY_FIELDS = (
    ("Element", "Element"),
    ("UniqueName", "Unique name"),
    ("Story", "Story"),
    ("LoadCase", "Load case"),
    ("Direction", "Direction"),
    ("Hinge", "Hinge"),
    ("GeneratedHinge", "Generated hinge"),
)

# Host identification carried by the joint (foundation) datasets.
JOINT_IDENTITY_FIELDS = (
    ("Story", "Story"),
    ("Label", "Joint"),
    ("Shell Object", "Shell object"),
    ("Unique Name", "Unique name"),
)


def extract_unit(label: str) -> str:
    """Extract unit enclosed in () or [] from a label, e.g. 'Force (kN)' -> 'kN'."""
    if not label:
        return ""
    for open_c, close_c in (("(", ")"), ("[", "]")):
        if open_c in label and close_c in label:
            return label.rsplit(open_c, 1)[1].split(close_c, 1)[0].strip()
    return ""


def get_value_format_info(label: str) -> tuple[int, bool, str]:
    """Determine formatting parameters: (decimal_places, use_comma, unit).

    Rules:
    - Displacements (mm, displacement): 1 decimal, no comma (e.g. '7.1 mm')
    - Drifts & Rotations (%, drift, rotation): 2 decimals (e.g. '0.02 %')
    - Forces (kN, force, shear, axial, reaction): 0 decimals, no comma (e.g. '1000')
    - Pressures: 1 decimal
    - Default: 2 decimals
    """
    unit = extract_unit(label)
    l_lower = (label or "").lower()
    u_lower = unit.lower()

    # 1. Displacements: 1 decimal place (e.g. 7.1 mm)
    if u_lower in ("mm", "in", "cm", "m") or "displacement" in l_lower:
        return 1, False, unit or "mm"

    # 2. Drifts & Rotations: 2 decimal places (e.g. 0.02 %)
    if u_lower == "%" or "drift" in l_lower or "rotation" in l_lower:
        return 2, False, unit or "%"

    # 3. Forces: 0 decimal places, no comma (e.g. 1000)
    if (
        u_lower in ("kn", "n", "kip", "kips")
        or "force" in l_lower
        or "axial" in l_lower
        or "reaction" in l_lower
    ):
        return 0, False, unit or "kN"

    # 4. Pressures / soil pressures
    if "pressure" in l_lower or u_lower == "kn/m²":
        return 1, False, unit or "kN/m²"

    return 2, False, unit


def format_point_value(val: float, label: str) -> str:
    """Format an inspected numerical value according to result type rules."""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return "-"
    decimals, use_comma, unit = get_value_format_info(label)
    if decimals == 0:
        num_str = f"{round(val):d}" if not use_comma else f"{round(val):,d}"
    else:
        num_str = f"{val:,.{decimals}f}" if use_comma else f"{val:.{decimals}f}"

    if unit:
        return f"{num_str} {unit}"
    return num_str


def format_crosshair_template(label: str) -> str:
    """Generate pyqtgraph InfiniteLine format string matching result type rules."""
    decimals, _, unit = get_value_format_info(label)
    unit_suffix = f" {unit}" if unit else ""
    return f"{{value:.{decimals}f}}{unit_suffix}"


def create_plot_toggle(text: str, tooltip: str, checked: bool = True) -> QCheckBox:
    """Create a small toolbar checkbox styled for plot toolbars (checked by default)."""
    box = QCheckBox(text)
    box.setChecked(checked)
    box.setToolTip(tooltip)
    box.setStyleSheet(_get_toggle_style())
    return box


def build_row_payloads(
    df,
    value_column: str,
    value_label: str,
    identity_fields: Sequence[tuple],
    extra: Optional[dict] = None,
    value_format: Optional[Union[str, Callable[[float], str]]] = None,
) -> List[dict]:
    """One readout payload per dataframe row, in row order.

    Args:
        df: Source rows, already ordered the same way as the plotted arrays.
        value_column: Column holding the measured value.
        value_label: Axis label for the value, used as the readout heading.
        identity_fields: (column, readout label) pairs; missing columns are skipped.
        extra: Fields appended to every payload (e.g. envelope or result set).
        value_format: Format applied to the measured value (template string or callable).
            When None, auto-formats using result type rules (forces: integer without comma,
            displacements: 1 decimal with mm, drifts: 2 decimals).
    """
    present = [(col, label) for col, label in identity_fields if col in df.columns]

    payloads: List[dict] = []
    for row in df.to_dict("records"):
        val = row[value_column]
        if value_format is None:
            formatted_val = format_point_value(val, value_label)
        elif callable(value_format):
            formatted_val = value_format(val)
        else:
            formatted_val = value_format.format(val)
        payload = {value_label: formatted_val}
        seen = set()
        for col, label in present:
            value = row.get(col)
            if not _is_present(value):
                continue
            # Some sources repeat the same identifier under two names (quad
            # elements use the gauge name as their unique name) - show it once.
            text = str(value)
            if text in seen:
                continue
            seen.add(text)
            payload[label] = value
        if extra:
            payload.update(extra)
        payloads.append(payload)
    return payloads


def _is_present(value) -> bool:
    if value is None or value == "":
        return False
    return not (isinstance(value, float) and np.isnan(value))


@dataclass
class PinnedPoint:
    """Persistent callout for an inspected data point."""

    marker: pg.ScatterPlotItem
    label: pg.TextItem
    x: float
    y: float
    payload: dict


class PointInspector(QObject):
    """Nearest-point hover and click-pin readout for a pyqtgraph plot.

    Points are registered per scatter item along with a payload describing the
    host element, so the readout can name what was hovered rather than just
    reporting coordinates.

    Clicking a point pins its readout and highlight marker so that multiple
    points can remain inspected simultaneously. Clicking an already pinned point
    or its pinned readout box deactivates / unpins it.
    """

    def __init__(self, plot_widget, max_pixel_distance: float = 18.0, parent=None) -> None:
        super().__init__(parent)
        self._plot = plot_widget
        self._max_px = max_pixel_distance
        self._enabled = False
        self._entries: List[tuple] = []  # (scatter_item, payloads)
        self._pinned: Dict[tuple, PinnedPoint] = {}

        self._label = pg.TextItem(anchor=(0, 1))
        self._label.setObjectName(READOUT_ITEM_NAME)
        self._label.setZValue(1000)
        self._label.setVisible(False)

        self._marker = pg.ScatterPlotItem(
            size=15,
            symbol="o",
            pen=pg.mkPen(QColor(ACCENT), width=2),
            brush=pg.mkBrush(None),
        )
        self._marker.setObjectName(HIGHLIGHT_ITEM_NAME)
        self._marker.setZValue(999)
        self._marker.setVisible(False)

        self._attach_overlays()

        self._proxy = pg.SignalProxy(
            self._plot.scene().sigMouseMoved, rateLimit=60, slot=self._on_mouse_moved
        )
        self._plot.scene().sigMouseClicked.connect(self._on_mouse_clicked)

        # Chain onto any hover handler the host widget already installed
        # (the crosshair uses the same hook).
        vb = self._plot.getViewBox()
        previous = getattr(vb, "hoverEvent", None)

        def _hover(ev, _previous=previous):
            if _previous is not None:
                _previous(ev)
            if ev.isExit():
                self._hide()

        vb.hoverEvent = _hover

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if not self._enabled:
            self._hide()
            self.clear_pinned()

    def is_enabled(self) -> bool:
        return self._enabled

    def begin_plot(self) -> None:
        """Forget previous points and re-attach overlays after a plot clear()."""
        self._entries.clear()
        self._hide()
        self.clear_pinned()
        self._attach_overlays()

    def add_points(self, scatter_item, payloads: Sequence[dict]) -> None:
        """Register a scatter item and the per-point payloads aligned with its data."""
        if scatter_item is None or not payloads:
            return
        self._entries.append((scatter_item, list(payloads)))

    def clear_pinned(self) -> None:
        """Remove all pinned inspection callouts."""
        for pinned in self._pinned.values():
            if pinned.marker.scene() is self._plot.scene():
                self._plot.removeItem(pinned.marker)
            if pinned.label.scene() is self._plot.scene():
                self._plot.removeItem(pinned.label)
        self._pinned.clear()

    def pinned_count(self) -> int:
        """Return the number of currently pinned points."""
        return len(self._pinned)

    def pinned_payloads(self) -> List[dict]:
        """Return the payloads of all currently pinned points."""
        return [p.payload for p in self._pinned.values()]

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _attach_overlays(self) -> None:
        for item in (self._marker, self._label):
            if item.scene() is not self._plot.scene():
                self._plot.addItem(item, ignoreBounds=True)

    def _hide(self) -> None:
        self._label.setVisible(False)
        self._marker.setVisible(False)

    def _on_mouse_moved(self, evt) -> None:
        if not self._enabled or not self._entries:
            return

        pos = evt[0]
        if not self._plot.sceneBoundingRect().contains(pos):
            self._hide()
            return

        vb = self._plot.getViewBox()
        mouse_point = vb.mapSceneToView(pos)
        pixel_size = vb.viewPixelSize()
        if not pixel_size or pixel_size[0] == 0 or pixel_size[1] == 0:
            return

        hit = self._nearest_point(mouse_point.x(), mouse_point.y(), pixel_size)
        if hit is None:
            self._hide()
            return

        x, y, payload, point_key = hit
        if point_key in self._pinned:
            # Pinned point already has its own persistent overlay
            self._hide()
            return

        self._marker.setData(x=[x], y=[y])
        self._marker.setVisible(True)
        self._label.setHtml(payload_to_html(payload))
        self._label.setAnchor(self._anchor_for(x, y, vb))
        self._label.setPos(x, y)
        self._label.setVisible(True)

    def _on_mouse_clicked(self, ev) -> None:
        if not self._enabled or not self._entries:
            return

        # Only process left-clicks and ignore double-click events
        button = getattr(ev, "button", None)
        if callable(button):
            button = button()
        if button != Qt.MouseButton.LeftButton:
            return

        is_double = getattr(ev, "double", None)
        if callable(is_double) and is_double():
            return

        pos = ev.scenePos() if hasattr(ev, "scenePos") else ev.pos()

        # 1. Check if the click hit any pinned readout label to deactivate it
        for key, pinned in list(self._pinned.items()):
            if pinned.label.sceneBoundingRect().contains(pos):
                self._unpin_point(key)
                if hasattr(ev, "accept"):
                    ev.accept()
                return

        # 2. Check if the click was near a data point
        vb = self._plot.getViewBox()
        mouse_point = vb.mapSceneToView(pos)
        pixel_size = vb.viewPixelSize()
        if not pixel_size or pixel_size[0] == 0 or pixel_size[1] == 0:
            return

        hit = self._nearest_point(mouse_point.x(), mouse_point.y(), pixel_size)
        if hit is None:
            return

        x, y, payload, point_key = hit
        if point_key in self._pinned:
            # Second click deactivates it
            self._unpin_point(point_key)
            # Restore transient hover overlay since cursor is still here
            self._marker.setData(x=[x], y=[y])
            self._marker.setVisible(True)
            self._label.setHtml(payload_to_html(payload))
            self._label.setAnchor(self._anchor_for(x, y, vb))
            self._label.setPos(x, y)
            self._label.setVisible(True)
        else:
            # First click pins it!
            self._pin_point(point_key, x, y, payload)
            # Hide transient hover overlay since it is now pinned
            self._hide()

        if hasattr(ev, "accept"):
            ev.accept()

    def _pin_point(self, key: tuple, x: float, y: float, payload: dict) -> None:
        vb = self._plot.getViewBox()
        marker = pg.ScatterPlotItem(
            x=[x],
            y=[y],
            size=15,
            symbol="o",
            pen=pg.mkPen(QColor(ACCENT), width=2),
            brush=pg.mkBrush(QColor(103, 232, 249, 60)),
        )
        marker.setObjectName(PINNED_HIGHLIGHT_ITEM_NAME)
        marker.setZValue(997)

        label = pg.TextItem(anchor=self._anchor_for(x, y, vb))
        label.setObjectName(PINNED_READOUT_ITEM_NAME)
        label.setZValue(998)
        label.setHtml(payload_to_html(payload, pinned=True))
        label.setPos(x, y)

        self._plot.addItem(marker, ignoreBounds=True)
        self._plot.addItem(label, ignoreBounds=True)

        self._pinned[key] = PinnedPoint(marker=marker, label=label, x=x, y=y, payload=payload)

    def _unpin_point(self, key: tuple) -> None:
        pinned = self._pinned.pop(key, None)
        if pinned is not None:
            if pinned.marker.scene() is self._plot.scene():
                self._plot.removeItem(pinned.marker)
            if pinned.label.scene() is self._plot.scene():
                self._plot.removeItem(pinned.label)

    def _nearest_point(self, mx: float, my: float, pixel_size) -> Optional[tuple]:
        """Nearest registered point within the pixel radius, else None."""
        px, py = float(pixel_size[0]), float(pixel_size[1])
        best = None
        best_dist = self._max_px**2

        for scatter_item, payloads in self._entries:
            data = scatter_item.getData()
            if data is None:
                continue
            xs, ys = data
            if xs is None or ys is None or len(xs) == 0:
                continue

            xs = np.asarray(xs, dtype=float)
            ys = np.asarray(ys, dtype=float)
            dx = (xs - mx) / px
            dy = (ys - my) / py
            dist = dx * dx + dy * dy

            idx = int(np.argmin(dist))
            if dist[idx] < best_dist and idx < len(payloads):
                best_dist = float(dist[idx])
                best = (float(xs[idx]), float(ys[idx]), payloads[idx], (scatter_item, idx))

        return best

    def _anchor_for(self, x: float, y: float, vb) -> tuple:
        """Flip the readout box so it stays inside the view."""
        (x_min, x_max), (y_min, y_max) = vb.viewRange()
        x_span = (x_max - x_min) or 1.0
        y_span = (y_max - y_min) or 1.0
        anchor_x = 1.15 if (x - x_min) / x_span > 0.6 else -0.15
        anchor_y = 0.0 if (y - y_min) / y_span > 0.6 else 1.0
        return (anchor_x, anchor_y)


def payload_to_html(payload: dict, pinned: bool = False) -> str:
    """Render a point payload as the readout box markup.

    The first entry is treated as the measured value and shown emphasised without
    displaying the result type name (per app theme).
    The remaining entries identify the host element/joint.
    """
    if not payload:
        return ""

    items = list(payload.items())
    _head_key, head_value = items[0]
    badge = (
        f'<div style="color:{ACCENT};font-size:7.5pt;font-weight:700;'
        'letter-spacing:0.8px;text-transform:uppercase;margin-bottom:3px;">'
        "PINNED</div>"
        if pinned
        else ""
    )
    rows = [
        badge,
        f'<div style="color:{_LABEL_VALUE};font-size:12pt;font-weight:600;margin-bottom:4px;">{head_value}</div>',
    ]
    # NOTE: The result type (_head_key) is omitted from the hover container
    for key, value in items[1:]:
        if value in (None, ""):
            continue
        rows.append(
            f'<div style="font-size:8pt;line-height:1.35;">'
            f'<span style="color:{_LABEL_MUTED};">{key}</span>&nbsp;'
            f'<span style="color:{_LABEL_TEXT};font-weight:500;">{value}</span></div>'
        )

    return (
        f'<div style="background:{_LABEL_BG};border:1px solid {_LABEL_BORDER};'
        f"border-radius:6px;padding:6px 10px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;\">"
        + "".join(rows)
        + "</div>"
    )

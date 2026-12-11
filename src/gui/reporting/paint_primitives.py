"""Shared painting helpers for report/PDF rendering."""

from __future__ import annotations

import math
from typing import List, Tuple

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter

from .constants import PRINT_COLORS


def nice_ticks(data_min: float, data_max: float, num_ticks: int = 5) -> List[float]:
    """Generate nice round tick values covering [data_min, data_max]."""
    data_range = data_max - data_min
    if data_range == 0:
        return [data_min]
    rough_step = data_range / num_ticks
    magnitude = 10 ** np.floor(np.log10(rough_step))
    residual = rough_step / magnitude
    if residual > 5:
        nice_step = 10 * magnitude
    elif residual > 2:
        nice_step = 5 * magnitude
    elif residual > 1:
        nice_step = 2 * magnitude
    else:
        nice_step = magnitude
    start = np.ceil(data_min / nice_step) * nice_step
    ticks = []
    t = start
    while t <= data_max:
        ticks.append(t)
        t += nice_step
    return ticks


def nice_ticks_range(
    vmin: float, vmax: float, n_ticks: int = 5
) -> Tuple[List[float], float, float]:
    """Generate nicely rounded ticks plus extended (nice_min, nice_max) bounds."""
    if vmax <= vmin:
        return [vmin], vmin, vmax
    raw_step = (vmax - vmin) / (n_ticks - 1)
    magnitude = 10 ** np.floor(np.log10(raw_step))
    residual = raw_step / magnitude
    if residual <= 1.5:
        nice_step = magnitude
    elif residual <= 3:
        nice_step = 2 * magnitude
    elif residual <= 7:
        nice_step = 5 * magnitude
    else:
        nice_step = 10 * magnitude
    nice_min = np.floor(vmin / nice_step) * nice_step
    nice_max = np.ceil(vmax / nice_step) * nice_step
    ticks = []
    v = nice_min
    while v <= nice_max + nice_step * 0.01:
        ticks.append(round(v, 10))
        v += nice_step
    return ticks, nice_min, nice_max


def _key_entries(key: dict) -> List[str]:
    return [f"{shorthand} = {name}" for shorthand, name in key.items()]


def _key_grid(metrics: QFontMetrics, width: int, entries: List[str]) -> Tuple[int, int]:
    """(column width, rows) of the key's entries laid out in as many columns as fit."""
    column_w = max(metrics.horizontalAdvance(entry) for entry in entries)
    column_w += metrics.horizontalAdvance("    ")
    columns = max(1, min(len(entries), width // column_w))
    return column_w, math.ceil(len(entries) / columns)


def load_case_key_height(font: QFont, width: int, line_h: int, key: dict) -> int:
    """Height the load-case key takes at `font` and `width` (0 without a key)."""
    if not key:
        return 0
    _, rows = _key_grid(QFontMetrics(font), width, _key_entries(key))
    return rows * line_h


def draw_load_case_key(
    painter: QPainter, x: int, y: int, width: int, font: QFont, line_h: int, key: dict
) -> int:
    """Draw "Px1 = full name" entries in columns, filled top to bottom; return the height."""
    if not key:
        return 0
    entries = _key_entries(key)
    painter.setFont(font)
    painter.setPen(QColor(PRINT_COLORS["text_muted"]))
    column_w, rows = _key_grid(painter.fontMetrics(), width, entries)
    for index, entry in enumerate(entries):
        column, row = divmod(index, rows)
        painter.drawText(
            x + column * column_w,
            y + row * line_h,
            column_w,
            line_h,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            entry,
        )
    return rows * line_h

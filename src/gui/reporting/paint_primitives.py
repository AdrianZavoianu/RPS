"""Shared painting helpers for report/PDF rendering."""

from __future__ import annotations

from typing import List, Tuple

import numpy as np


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

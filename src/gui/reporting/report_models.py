"""Report view models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ReportSection:
    """Data container for a report section."""

    title: str  # "Story Drifts - X Direction"
    result_type: str  # "Drifts"
    direction: str  # "X"
    result_set_id: int
    category: str = "Global"  # "Global", "Element", "Joint", "Curves" (pushover curves)
    element_id: Optional[int] = None
    analysis_context: str = "NLTHA"  # "NLTHA" or "Pushover"
    dataset: Optional[object] = None
    element_data: Optional[object] = None
    joint_data: Optional[object] = None
    curve_data: Optional[object] = None
    # Shorthand -> full load-case name of the headers, in column order (pushover only)
    load_case_key: dict[str, str] = field(default_factory=dict)

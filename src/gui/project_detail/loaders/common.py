"""Shared helpers for project detail view loaders."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtWidgets import QTableWidgetItem

from config.analysis_types import AnalysisType

if TYPE_CHECKING:
    from ..window import ProjectDetailWindow
    from ..content import ContentArea


def _is_pushover_context(window: "ProjectDetailWindow") -> bool:
    """Check if the current analysis context is Pushover."""
    return window.controller.get_active_context() == AnalysisType.PUSHOVER


def is_empty(frame) -> bool:
    """A missing or empty DataFrame."""
    return frame is None or frame.empty


def set_empty_table(area: "ContentArea", title: str, message: str) -> None:
    """Show the shared table with one cell explaining why it is empty."""
    table = area.beam_rotations_table
    table.clear()
    area.content_title.setText(title)
    table.setRowCount(1)
    table.setColumnCount(1)
    table.setHorizontalHeaderLabels(["Message"])
    table.setItem(0, 0, QTableWidgetItem(message))

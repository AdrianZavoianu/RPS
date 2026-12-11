"""Result set summary view: the governing value of every result type the set holds."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PyQt6.QtCore import Qt

from gui.components.results_table_header import NumericTableWidgetItem
from gui.controllers.table_builder import apply_headers
from utils.error_handling import log_exception
from .common import _is_pushover_context, set_empty_table

if TYPE_CHECKING:
    from ..window import ProjectDetailWindow
    from ..content import ContentArea

TITLE = "Summary - Governing Values"
EMPTY_MESSAGE = "No results stored for this result set"
COLUMNS = (
    "Result",
    "Governing Value",
    "Location",
    "Load Case",
    "Mean at Location",
    "Load Cases",
)


def _number(value: Optional[float], decimals: int) -> NumericTableWidgetItem:
    """A value cell; blank (not zero) where there is no value, such as a pushover mean."""
    if value is None:
        return NumericTableWidgetItem("", sort_value=float("-inf"))
    return NumericTableWidgetItem(f"{value:.{decimals}f}", sort_value=value)


def load_result_set_summary(
    window: "ProjectDetailWindow", result_set_id: int, area: "ContentArea"
) -> None:
    """One row per stored result type: governing value, where, under which load case."""
    table = area.beam_rotations_table
    try:
        summary = window.result_service.get_result_set_summary(
            result_set_id, _is_pushover_context(window)
        )

        if not summary.rows:
            set_empty_table(area, TITLE, EMPTY_MESSAGE)
            area.show_message(EMPTY_MESSAGE)
            return

        # Pushover load cases show under the set's shorthand names, as in its other tables
        load_cases = window.view_controller.apply_mapping_to_headers(
            [row.load_case for row in summary.rows], result_set_id
        )

        table.clear()
        area.content_title.setText(TITLE)
        table.setRowCount(len(summary.rows))
        apply_headers(table, COLUMNS)
        for index, (row, load_case) in enumerate(zip(summary.rows, load_cases)):
            decimals = row.decimal_places
            cells = (
                NumericTableWidgetItem(row.label, sort_value=index),
                _number(row.value, decimals),
                NumericTableWidgetItem(row.location),
                NumericTableWidgetItem(load_case),
                _number(row.mean, decimals),
                NumericTableWidgetItem(str(row.load_case_count), sort_value=row.load_case_count),
            )
            for column, item in enumerate(cells):
                alignment = (
                    Qt.AlignmentFlag.AlignLeft if column == 0 else Qt.AlignmentFlag.AlignCenter
                )
                item.setTextAlignment(alignment | Qt.AlignmentFlag.AlignVCenter)
                table.setItem(index, column, item)
        table.resizeColumnsToContents()

    except Exception as exc:
        table.clear()
        area.show_message(f"Error loading summary: {exc}", error=True)
        log_exception(exc, "Error loading result set summary")

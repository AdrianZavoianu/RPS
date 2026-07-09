"""Pure-Python selection/highlight state for the Max/Min view.

Holds all interactive state for MaxMinDriftsWidget so it can be unit tested
without a Qt display:
- per-direction plot item registries ({load_case: {'max_item', 'min_item', 'color'}})
- per-direction selected load cases
- per-table selected row indices (keyed by table id)
"""

from __future__ import annotations

from typing import Dict, Set


class MaxMinSelectionState:
    """Tracks plot and table selection state independently per direction."""

    def __init__(self) -> None:
        self.plot_items: Dict[str, dict] = {"X": {}, "Y": {}}
        self.selected_cases: Dict[str, Set[str]] = {"X": set(), "Y": set()}
        self._table_rows: Dict[int, Set[int]] = {}

    @staticmethod
    def _key(direction: str) -> str:
        return "X" if direction == "X" else "Y"

    # ----- plot state -----

    def items(self, direction: str) -> dict:
        """Plot item registry for a direction (mutated in place by the plot builder)."""
        return self.plot_items[self._key(direction)]

    def selection(self, direction: str) -> Set[str]:
        """Selected load cases for a direction (mutated in place by the plot builder)."""
        return self.selected_cases[self._key(direction)]

    def clear_direction(self, direction: str) -> None:
        key = self._key(direction)
        self.plot_items[key].clear()
        self.selected_cases[key].clear()

    # ----- table row state -----

    def toggle_row(self, table_id: int, row: int) -> bool:
        """Toggle a row's selected state; returns the new state."""
        rows = self._table_rows.setdefault(table_id, set())
        if row in rows:
            rows.remove(row)
            return False
        rows.add(row)
        return True

    def is_row_selected(self, table_id: int, row: int) -> bool:
        return row in self._table_rows.get(table_id, set())

    def drop_table(self, table_id: int) -> None:
        self._table_rows.pop(table_id, None)

    def clear_tables(self) -> None:
        self._table_rows.clear()

    def clear_all(self) -> None:
        for key in ("X", "Y"):
            self.plot_items[key].clear()
            self.selected_cases[key].clear()
        self._table_rows.clear()

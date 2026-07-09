"""Tests for MaxMinSelectionState (pure Python, no Qt required)."""

from gui.maxmin_state import MaxMinSelectionState


class TestPlotState:
    def test_directions_are_independent(self):
        state = MaxMinSelectionState()
        state.items("X")["LC1"] = {"color": "#fff"}
        state.selection("X").add("LC1")

        assert state.items("Y") == {}
        assert state.selection("Y") == set()

    def test_clear_direction_only_clears_that_direction(self):
        state = MaxMinSelectionState()
        state.items("X")["LC1"] = {}
        state.selection("X").add("LC1")
        state.items("Y")["LC2"] = {}

        state.clear_direction("X")

        assert state.items("X") == {}
        assert state.selection("X") == set()
        assert "LC2" in state.items("Y")

    def test_items_returns_live_reference(self):
        """The plot builder mutates the registry in place; it must be live."""
        state = MaxMinSelectionState()
        ref = state.items("X")
        ref["LC1"] = {}
        assert "LC1" in state.items("X")


class TestTableRowState:
    def test_toggle_row_selects_then_deselects(self):
        state = MaxMinSelectionState()
        assert state.toggle_row(1, 5) is True
        assert state.is_row_selected(1, 5)
        assert state.toggle_row(1, 5) is False
        assert not state.is_row_selected(1, 5)

    def test_tables_are_independent(self):
        state = MaxMinSelectionState()
        state.toggle_row(1, 0)
        assert not state.is_row_selected(2, 0)

    def test_drop_table_removes_only_that_table(self):
        state = MaxMinSelectionState()
        state.toggle_row(1, 0)
        state.toggle_row(2, 0)
        state.drop_table(1)
        assert not state.is_row_selected(1, 0)
        assert state.is_row_selected(2, 0)

    def test_clear_all(self):
        state = MaxMinSelectionState()
        state.items("X")["LC1"] = {}
        state.selection("Y").add("LC2")
        state.toggle_row(1, 0)

        state.clear_all()

        assert state.items("X") == {}
        assert state.selection("Y") == set()
        assert not state.is_row_selected(1, 0)

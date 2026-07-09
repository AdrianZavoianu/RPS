"""Tests for shared report painting helpers."""

from gui.reporting.paint_primitives import nice_ticks, nice_ticks_range


class TestNiceTicks:
    def test_returns_round_steps_within_range(self):
        ticks = nice_ticks(0.0, 10.0, 5)
        assert ticks == [0.0, 2.0, 4.0, 6.0, 8.0, 10.0]

    def test_symmetric_range_includes_zero(self):
        ticks = nice_ticks(-1.1, 1.1, 6)
        assert 0.0 in ticks
        assert all(-1.1 <= t <= 1.1 for t in ticks)

    def test_zero_range_returns_single_tick(self):
        assert nice_ticks(5.0, 5.0) == [5.0]

    def test_small_decimal_range(self):
        ticks = nice_ticks(0.0, 0.025, 5)
        assert ticks[0] == 0.0
        assert ticks[-1] <= 0.025
        assert len(ticks) >= 3


class TestNiceTicksRange:
    def test_extends_bounds_to_nice_values(self):
        ticks, nice_min, nice_max = nice_ticks_range(0.13, 9.7, 5)
        assert nice_min <= 0.13
        assert nice_max >= 9.7
        assert ticks[0] == nice_min
        assert ticks[-1] >= 9.7

    def test_degenerate_range_returns_input(self):
        ticks, vmin, vmax = nice_ticks_range(3.0, 3.0)
        assert ticks == [3.0]
        assert (vmin, vmax) == (3.0, 3.0)

    def test_ticks_are_rounded(self):
        ticks, _, _ = nice_ticks_range(0.0, 1.0, 5)
        assert all(t == round(t, 10) for t in ticks)

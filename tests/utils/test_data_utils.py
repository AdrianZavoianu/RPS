"""Tests for data parsing and conversion utilities."""

from utils.data_utils import parse_percentage_value


class TestParsePercentageValue:
    """Tests for parse_percentage_value function."""

    def test_parses_percentage_string(self):
        """Should parse percentage strings correctly."""
        assert parse_percentage_value("1.23%") == 1.23
        assert parse_percentage_value("0.5%") == 0.5
        assert parse_percentage_value("100%") == 100.0

    def test_parses_percentage_string_with_spaces(self):
        """Should handle percentage strings with spaces."""
        assert parse_percentage_value("1.5 %") == 1.5

    def test_converts_decimal_to_percentage(self):
        """Should convert decimal values to percentage."""
        assert parse_percentage_value(0.0123) == 1.23
        assert parse_percentage_value(0.5) == 50.0
        assert parse_percentage_value(1.0) == 100.0

    def test_handles_zero(self):
        """Should handle zero values."""
        assert parse_percentage_value(0) == 0.0
        assert parse_percentage_value("0%") == 0.0

    def test_handles_negative_values(self):
        """Should handle negative values."""
        assert parse_percentage_value(-0.01) == -1.0
        assert parse_percentage_value("-1%") == -1.0

    def test_returns_zero_for_invalid_input(self):
        """Should return 0.0 for invalid input."""
        assert parse_percentage_value(None) == 0.0
        assert parse_percentage_value("invalid") == 0.0
        assert parse_percentage_value([1, 2, 3]) == 0.0

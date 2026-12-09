"""Data parsing and conversion utilities."""


def parse_percentage_value(val) -> float:
    """
    Parse a value that might be a percentage string or numeric.

    Args:
        val: Value to parse (can be "1.23%" or 0.0123)

    Returns:
        Float value as percentage (1.23 for "1.23%" or 0.0123)
    """
    if isinstance(val, str) and "%" in val:
        return float(val.replace("%", ""))
    try:
        return float(val) * 100  # Convert decimal to percentage
    except (ValueError, TypeError):
        return 0.0

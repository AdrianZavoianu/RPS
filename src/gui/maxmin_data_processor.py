"""Data transformation helpers for Max/Min result views."""

from __future__ import annotations

import math
from typing import Optional

import pandas as pd

from config.result_config import RESULT_CONFIGS

MAX_PREFIX = "Max_"
MIN_PREFIX = "Min_"


class MaxMinDataProcessor:
    """Pure data helpers for max/min datasets."""

    @staticmethod
    def infer_base_result_type(result_type: Optional[str]) -> str:
        """Infer the base result type name from a Max/Min identifier."""
        if not result_type:
            return "Drifts"
        if result_type.startswith("MaxMin"):
            base = result_type.replace("MaxMin", "", 1)
            return base or "Drifts"
        return result_type

    @staticmethod
    def create_direction_map(available_directions: tuple) -> dict:
        """Create a mapping from display directions (X/Y) to data directions (X/Y/V2/V3/R2/R3/empty)."""
        if "V2" in available_directions and "V3" in available_directions:
            return {"X": "V2", "Y": "V3"}
        if "R2" in available_directions and "R3" in available_directions:
            return {"X": "R2", "Y": "R3"}
        if "" in available_directions or (
            len(available_directions) == 1 and not available_directions[0]
        ):
            return {"X": "", "Y": ""}
        return {"X": "X", "Y": "Y"}

    @staticmethod
    def get_config_key(base_result_type: str, direction: str) -> str:
        """Return the configuration key for a result type/direction."""
        if not direction or direction == "":
            return base_result_type

        key = f"{base_result_type}_{direction}"
        if key in RESULT_CONFIGS:
            return key
        return base_result_type

    @staticmethod
    def split_direction_columns(df: pd.DataFrame, direction: str) -> tuple[list[str], list[str]]:
        """Return the sorted Max and Min columns of one data direction.

        Columns are ``Max_<load case>_<direction>`` / ``Min_<load case>_<direction>``, or
        ``Max_<load case>`` / ``Min_<load case>`` when ``direction`` is empty. Callers pass
        an empty direction only for a dataset that declares itself directionless, so every
        Max/Min column belongs to it; load-case names are never searched for direction
        tokens (``DES_X`` is a valid load case).
        """
        max_cols = sorted(col for col in df.columns if _is_column_of(col, MAX_PREFIX, direction))
        min_cols = sorted(col for col in df.columns if _is_column_of(col, MIN_PREFIX, direction))
        return max_cols, min_cols

    @staticmethod
    def has_signed_min_values(df: pd.DataFrame, min_cols: list[str]) -> bool:
        """Return True when Min columns already include negative values."""
        return any(
            col in df.columns and (pd.to_numeric(df[col], errors="coerce") < 0).any()
            for col in min_cols
        )

    @staticmethod
    def extract_load_case_name(col: str, direction: str) -> str:
        """Return the full load-case name of a Max/Min column of ``direction``."""
        for prefix in (MAX_PREFIX, MIN_PREFIX):
            if _is_column_of(col, prefix, direction):
                name = col[len(prefix) :]
                return name.removesuffix(f"_{direction}") if direction else name
        raise ValueError(f"'{col}' is not a Max/Min column of direction '{direction}'")

    @staticmethod
    def pair_load_cases(
        max_cols: list[str], min_cols: list[str], direction: str
    ) -> list[tuple[str, Optional[str], Optional[str]]]:
        """Return ``(load case, Max column, Min column)`` per load case.

        Load cases come in Max-column order, then the Min-only ones. The result models
        allow a null Max or Min, and the dataset builders then write only the other
        column, so a missing side is ``None`` rather than a reason to drop the load case.
        """
        max_by_case = {
            MaxMinDataProcessor.extract_load_case_name(c, direction): c for c in max_cols
        }
        min_by_case = {
            MaxMinDataProcessor.extract_load_case_name(c, direction): c for c in min_cols
        }
        cases = list(max_by_case) + [case for case in min_by_case if case not in max_by_case]
        return [(case, max_by_case.get(case), min_by_case.get(case)) for case in cases]

    @staticmethod
    def calculate_row_average(values: list[float]) -> Optional[float]:
        """Return the mean of valid numeric values, ignoring None/NaN."""
        valid = [
            val
            for val in values
            if val is not None and not (isinstance(val, float) and math.isnan(val))
        ]
        if not valid:
            return None
        return sum(valid) / len(valid)

    @staticmethod
    def compute_average_series(
        df: pd.DataFrame, columns: list[str], absolute: bool = False
    ) -> Optional[pd.Series]:
        """Return a per-story average series for the provided columns.

        A story with no value in any column has no average (NaN), not 0.
        """
        if not columns:
            return None

        valid_cols = [col for col in columns if col in df.columns]
        if not valid_cols:
            return None

        numeric_df = df[valid_cols].apply(pd.to_numeric, errors="coerce")
        if numeric_df.empty:
            return None

        if absolute:
            numeric_df = numeric_df.abs()

        avg_series = numeric_df.mean(axis=1, skipna=True)
        if avg_series.isna().all():
            return None

        return avg_series


def _is_column_of(col: str, prefix: str, direction: str) -> bool:
    """True when ``col`` is ``<prefix><load case>[_<direction>]`` with a non-empty load case."""
    suffix = f"_{direction}" if direction else ""
    return col.startswith(prefix) and col.endswith(suffix) and len(col) > len(prefix) + len(suffix)

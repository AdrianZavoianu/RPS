"""Column parsing and averaging for the Max/Min views (pure pandas, no Qt).

Load-case names are user data: they contain underscores, direction-like tokens and
even the words Max/Min, so a column is read by its exact prefix and the dataset's
own direction suffix, never by searching inside the name.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from gui.maxmin_data_processor import MaxMinDataProcessor as P

AWKWARD_CASES = ["DES_TH01", "MCE_TH01", "MCE_X_01", "DES_X", "Max_EQ", "Min_EQ", "TH02"]


def _frame(columns: dict) -> pd.DataFrame:
    return pd.DataFrame({"Story": ["L2", "L1"], **columns})


def _directional(cases, direction):
    columns = {}
    for case in cases:
        columns[f"Max_{case}_{direction}"] = [1.0, 2.0]
        columns[f"Min_{case}_{direction}"] = [0.5, 0.7]
    return columns


class TestExtractLoadCaseName:
    @pytest.mark.parametrize("case", AWKWARD_CASES + ["Push_Mas_X+_Ec+"])
    @pytest.mark.parametrize("direction", ["X", "Y", "V2", "R3"])
    def test_keeps_the_full_load_case_name(self, case, direction):
        assert P.extract_load_case_name(f"Max_{case}_{direction}", direction) == case
        assert P.extract_load_case_name(f"Min_{case}_{direction}", direction) == case

    @pytest.mark.parametrize("case", AWKWARD_CASES + ["DES_V2", "LC_Y"])
    def test_directionless_column_keeps_everything_after_the_prefix(self, case):
        assert P.extract_load_case_name(f"Max_{case}", "") == case
        assert P.extract_load_case_name(f"Min_{case}", "") == case

    def test_rejects_a_column_without_a_max_min_prefix(self):
        with pytest.raises(ValueError, match="Story"):
            P.extract_load_case_name("Story", "")

    def test_rejects_a_column_of_another_direction(self):
        with pytest.raises(ValueError, match="Max_DES_Y"):
            P.extract_load_case_name("Max_DES_Y", "X")


class TestSplitDirectionColumns:
    def test_classifies_by_prefix_not_by_substring(self):
        df = _frame(_directional(AWKWARD_CASES, "X"))

        max_cols, min_cols = P.split_direction_columns(df, "X")

        assert sorted(max_cols) == sorted(f"Max_{case}_X" for case in AWKWARD_CASES)
        assert sorted(min_cols) == sorted(f"Min_{case}_X" for case in AWKWARD_CASES)

    def test_takes_only_the_requested_direction(self):
        # "DES_X" in direction Y is the column Max_DES_X_Y: it belongs to Y, not to X.
        df = _frame({**_directional(["DES_X"], "Y"), **_directional(["TH01"], "X")})

        assert P.split_direction_columns(df, "X") == (["Max_TH01_X"], ["Min_TH01_X"])
        assert P.split_direction_columns(df, "Y") == (["Max_DES_X_Y"], ["Min_DES_X_Y"])

    def test_directionless_keeps_load_cases_that_end_in_a_direction_token(self):
        cases = ["DES_X", "MCE_Y", "LC_V2", "LC_V3", "Max_EQ"]
        columns = {}
        for case in cases:
            columns[f"Max_{case}"] = [1.0, 2.0]
            columns[f"Min_{case}"] = [-1.0, -2.0]
        df = _frame(columns)

        max_cols, min_cols = P.split_direction_columns(df, "")

        assert sorted(max_cols) == sorted(f"Max_{case}" for case in cases)
        assert sorted(min_cols) == sorted(f"Min_{case}" for case in cases)


class TestPairLoadCases:
    def test_pairs_by_parsed_load_case(self):
        df = _frame(_directional(AWKWARD_CASES, "X"))
        max_cols, min_cols = P.split_direction_columns(df, "X")

        pairs = P.pair_load_cases(max_cols, min_cols, "X")

        assert sorted(pairs) == sorted(
            (case, f"Max_{case}_X", f"Min_{case}_X") for case in AWKWARD_CASES
        )

    def test_labels_are_unique_when_names_share_a_tail(self):
        df = _frame(_directional(["DES_TH01", "MCE_TH01"], "X"))
        max_cols, min_cols = P.split_direction_columns(df, "X")

        labels = [case for case, _, _ in P.pair_load_cases(max_cols, min_cols, "X")]

        assert labels == ["DES_TH01", "MCE_TH01"]

    def test_a_side_the_dataset_lacks_is_none(self):
        # Min values are nullable in the result models; the dataset builders then
        # write only the Max column for that load case (and vice versa).
        df = _frame({"Max_A_X": [1.0, 2.0], "Min_B_X": [0.5, 0.7]})
        max_cols, min_cols = P.split_direction_columns(df, "X")

        pairs = P.pair_load_cases(max_cols, min_cols, "X")

        assert pairs == [("A", "Max_A_X", None), ("B", None, "Min_B_X")]


class TestComputeAverageSeries:
    def test_a_story_without_values_has_no_average(self):
        df = pd.DataFrame({"Max_A_X": [1.0, None], "Max_B_X": [2.0, None]})

        avg = P.compute_average_series(df, ["Max_A_X", "Max_B_X"])

        assert avg.iloc[0] == pytest.approx(1.5)
        assert math.isnan(avg.iloc[1])

    def test_average_ignores_missing_values_of_single_load_cases(self):
        df = pd.DataFrame({"Max_A_X": [1.0, 4.0], "Max_B_X": [2.0, None]})

        avg = P.compute_average_series(df, ["Max_A_X", "Max_B_X"])

        assert avg.tolist() == pytest.approx([1.5, 4.0])

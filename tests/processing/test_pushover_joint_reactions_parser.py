"""Tests for pushover joint reaction (FZ) parsing."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

from processing.pushover.pushover_joint_reactions_parser import PushoverJointReactionsParser


def _sheet_df(rows) -> pd.DataFrame:
    return pd.DataFrame(
        rows,
        columns=["Story", "Label", "Unique Name", "Output Case", "Step Type", "FZ"],
    )


def _parser_with_sheet(
    df: pd.DataFrame,
    foundation_joints=("1001", "1002"),
    sheet_names=("Joint Reactions", "FOU"),
) -> PushoverJointReactionsParser:
    excel_stub = SimpleNamespace(sheet_names=list(sheet_names))
    with patch(
        "processing.pushover.pushover_base_parser.pd.ExcelFile", return_value=excel_stub
    ):
        parser = PushoverJointReactionsParser(Path("joint_reactions.xlsx"))
    parser._sheet_cache[("Joint Reactions", 1, True)] = df
    if foundation_joints is not None:
        parser._foundation_joints = list(foundation_joints)
    return parser


def test_max_step_type_takes_largest_fz_per_joint_and_case():
    df = _sheet_df(
        [
            ("Base", "1", "1001", "Push_X+", "Max", 50.0),
            ("Base", "1", "1001", "Push_X+", "Max", 80.0),
        ]
    )
    parser = _parser_with_sheet(df)

    results = parser.parse("X")

    assert results.max_reactions.loc[0, "Push_X+"] == 80.0


def test_min_step_type_takes_smallest_fz_per_joint_and_case():
    df = _sheet_df(
        [
            ("Base", "1", "1001", "Push_X+", "Min", -5.0),
            ("Base", "1", "1001", "Push_X+", "Min", -30.0),
        ]
    )
    parser = _parser_with_sheet(df)

    results = parser.parse("X")

    assert results.min_reactions.loc[0, "Push_X+"] == -30.0


def test_direction_filter_excludes_other_direction_cases():
    df = _sheet_df(
        [
            ("Base", "1", "1001", "Push_X+", "Max", 10.0),
            ("Base", "1", "1001", "Push_Y+", "Max", 20.0),
        ]
    )
    parser = _parser_with_sheet(df)

    max_df = parser.parse("X").max_reactions

    assert "Push_X+" in max_df.columns
    assert "Push_Y+" not in max_df.columns


def test_joints_missing_from_fou_sheet_are_excluded():
    df = _sheet_df(
        [
            ("Base", "1", "1001", "Push_X+", "Max", 10.0),
            ("Base", "2", "9999", "Push_X+", "Max", 99.0),
        ]
    )
    parser = _parser_with_sheet(df, foundation_joints=("1001",))

    max_df = parser.parse("X").max_reactions

    assert list(max_df["Unique Name"]) == ["1001"]


def test_unique_name_decimal_suffix_stripped():
    df = _sheet_df([("Base", "1", 1001.0, "Push_X+", "Max", 10.0)])
    parser = _parser_with_sheet(df, foundation_joints=("1001",))

    max_df = parser.parse("X").max_reactions

    assert list(max_df["Unique Name"]) == ["1001"]


def test_missing_fou_sheet_yields_empty_dataframes():
    df = _sheet_df([("Base", "1", "1001", "Push_X+", "Max", 10.0)])
    parser = _parser_with_sheet(
        df, foundation_joints=None, sheet_names=("Joint Reactions",)
    )

    results = parser.parse("X")

    assert results.max_reactions.empty
    assert results.min_reactions.empty


def test_get_foundation_joints_handles_blank_leading_row_and_dedupes(tmp_path):
    # Real xlsx: get_foundation_joints reads via pd.read_excel, which the
    # ExcelFile stub cannot intercept. Sheet named 'fou' checks the
    # case-insensitive lookup; mixed int/float values check decimal stripping.
    path = tmp_path / "reactions.xlsx"
    fou = pd.DataFrame([[None], ["Unique Name"], [1001], [1002.0], [1001]])
    with pd.ExcelWriter(path) as writer:
        fou.to_excel(writer, sheet_name="fou", index=False, header=False)

    parser = PushoverJointReactionsParser(path)

    assert parser.get_foundation_joints() == ["1001", "1002"]


def test_excel_row_order_preserved_for_stories():
    # 'Roof' sorts after 'Base' alphabetically; output must keep Excel order.
    df = _sheet_df(
        [
            ("Roof", "9", "1002", "Push_X+", "Max", 5.0),
            ("Base", "1", "1001", "Push_X+", "Max", 10.0),
        ]
    )
    parser = _parser_with_sheet(df)

    max_df = parser.parse("X").max_reactions

    assert list(max_df["Story"]) == ["Roof", "Base"]

"""
Pushover Joint Results Parser

Parses pushover joint displacements from Excel files.
Extracts Ux, Uy, Uz displacements for joints at each pushover step.
"""

import pandas as pd
from dataclasses import dataclass
from typing import List, Optional
import logging

from processing.pushover.pushover_base_parser import BasePushoverParser

logger = logging.getLogger(__name__)


@dataclass
class PushoverJointResults:
    """Container for pushover joint displacement data."""

    displacements_ux: Optional[pd.DataFrame] = None  # Ux displacements
    displacements_uy: Optional[pd.DataFrame] = None  # Uy displacements
    displacements_uz: Optional[pd.DataFrame] = None  # Uz displacements
    direction: str = ""  # 'X' or 'Y'


class PushoverJointParser(BasePushoverParser):
    """Parser for pushover joint displacement Excel files.

    Extracts displacement values (Ux, Uy, Uz) for each joint at pushover steps.

    Like the other joint parsers, only uni-directional cases are supported; the
    direction is matched in the Output Case name by `_filter_by_direction_regex`, so
    "Push Modal X" and "Push_Mod_X+Ecc+" are both X cases.
    """

    PRIMARY_SHEET = "Joint Displacements"
    VALID_DIRECTIONS = ("X", "Y")

    def _parse_direction(self, direction: str) -> PushoverJointResults:
        results = PushoverJointResults(direction=direction)
        for attr, column in (
            ("displacements_ux", "Ux"),
            ("displacements_uy", "Uy"),
            ("displacements_uz", "Uz"),
        ):
            setattr(
                results,
                attr,
                self._extract_if_present(
                    self.PRIMARY_SHEET, self._extract_joint_displacements, direction, column
                ),
            )
        return results

    def _extract_joint_displacements(
        self, direction: str, displacement_column: str
    ) -> pd.DataFrame:
        """Extract joint displacements for specified direction and displacement type.

        Reads "Joint Displacements" sheet and calculates maximum displacement per
        joint/case.

        Returns:
            DataFrame with columns: Story, Label, Unique Name, [Output Cases...]
        """
        df = self._read_sheet(self.PRIMARY_SHEET)
        df = df[["Story", "Label", "Unique Name", "Output Case", "Step Type", displacement_column]]
        df = self._filter_by_direction_regex(df, direction)

        # Preserve joint order from Excel
        story_order = df["Story"].unique().tolist()
        label_order = df["Label"].unique().tolist()
        unique_name_order = df["Unique Name"].unique().tolist()

        # Absolute max across step types (Max/Min) per joint/case
        max_displacements = self._aggregate_max_abs(
            df, ["Story", "Label", "Unique Name", "Output Case"], displacement_column
        )

        max_displacements["Story"] = pd.Categorical(
            max_displacements["Story"], categories=story_order, ordered=True
        )
        max_displacements["Label"] = pd.Categorical(
            max_displacements["Label"], categories=label_order, ordered=True
        )
        max_displacements["Unique Name"] = pd.Categorical(
            max_displacements["Unique Name"], categories=unique_name_order, ordered=True
        )
        max_displacements = max_displacements.sort_values(
            ["Story", "Label", "Unique Name"]
        ).reset_index(drop=True)

        return max_displacements

    def get_available_directions(self) -> List[str]:
        """Detect available pushover directions from output cases."""
        df = self._read_sheet(self.PRIMARY_SHEET)
        output_cases = df["Output Case"].dropna().unique()

        directions = []
        if any("X" in str(case) for case in output_cases):
            directions.append("X")
        if any("Y" in str(case) for case in output_cases):
            directions.append("Y")

        return directions

    def get_output_cases(self, direction: str) -> List[str]:
        """Get list of output cases for a direction."""
        df = self._read_sheet(self.PRIMARY_SHEET)
        cases = self._filter_by_direction_regex(df, direction.upper())["Output Case"].unique()
        return sorted(cases.tolist())

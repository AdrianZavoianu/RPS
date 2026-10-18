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

    Unlike most pushover parsers, joints support only uni-directional cases and
    match direction via the `[_/]X[+-]` pattern in the Output Case name.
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
            try:
                setattr(results, attr, self._extract_joint_displacements(direction, column))
            except Exception as e:
                logger.warning(f"Failed to extract {column} displacements for {direction}: {e}")
                setattr(results, attr, None)

        return results

    def _filter_direction_pattern(self, df: pd.DataFrame, direction: str) -> pd.DataFrame:
        """Filter rows whose Output Case matches the `[_/]{direction}[+-]` pattern."""
        pattern = f"[_/]{direction}[+-]"  # Matches _X+, _X-, /Y+ etc.
        return df[df["Output Case"].str.contains(pattern, na=False, regex=True)]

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
        df = self._filter_direction_pattern(df, direction)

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
        cases = self._filter_direction_pattern(df, direction.upper())["Output Case"].unique()
        return sorted(cases.tolist())

    def get_joints(self) -> List[str]:
        """Get list of all unique joints in the file.

        Returns:
            List of unique joint identifiers (Story-Label-UniqueName)
        """
        df = self._read_sheet(self.PRIMARY_SHEET)

        joints = (
            df.apply(
                lambda row: f"{row['Story']}-{row['Label']}-{int(float(row['Unique Name']))}",
                axis=1,
            )
            .unique()
            .tolist()
        )

        return sorted(joints)

"""
Pushover Vertical Displacement Parser

Parses pushover vertical displacement results from Excel files.
Extracts Uz (vertical) displacements for foundation joints specified in Fou sheet
or auto-detected from Joint Displacements.
"""

import pandas as pd
from dataclasses import dataclass
from typing import List, Optional
import logging

from processing.pushover.pushover_base_parser import BasePushoverParser
from processing.excel_parser import (
    detect_foundation_joints,
    normalize_joint_names,
    read_foundation_joint_list,
)

logger = logging.getLogger(__name__)


@dataclass
class PushoverVertDisplacementResults:
    """Container for pushover vertical displacement data."""

    vert_displacements: Optional[pd.DataFrame] = None  # Uz displacements
    direction: str = ""  # 'X' or 'Y'


class PushoverVertDisplacementParser(BasePushoverParser):
    """Parser for pushover vertical displacement Excel files.

    Extracts vertical displacement (Uz) values for foundation joints at pushover steps.
    Uses Fou sheet when available; otherwise auto-detects foundation joints
    from the Joint Displacements sheet.

    Based on NLTHA pattern:
    - Resolves foundation joints from Fou or Joint Displacements
    - Filters Joint Displacements to those joints only
    - Filters to pushover direction
    - Groups by Story, Label, Unique Name, Output Case
    - Takes minimum Uz per joint/case (from Min step type)
    """

    PRIMARY_SHEET = "Joint Displacements"
    VALID_DIRECTIONS = ("X", "Y")

    def __init__(self, file_path):
        super().__init__(file_path)
        self._foundation_joints = None

    def _parse_direction(self, direction: str) -> PushoverVertDisplacementResults:
        results = PushoverVertDisplacementResults(direction=direction)

        try:
            results.vert_displacements = self._extract_vert_displacements(direction)
        except Exception as e:
            logger.warning(f"Failed to extract vertical displacements for {direction}: {e}")
            results.vert_displacements = None

        return results

    def _extract_vert_displacements(self, direction: str) -> pd.DataFrame:
        """Extract vertical displacements for specified direction.

        Reads Joint Displacements filtered to explicit or auto-detected foundation joints.
        Calculates minimum Uz per joint/case.

        Returns:
            DataFrame with columns: Story, Label, Unique Name, [Output Cases...]
        """
        foundation_joints = self.get_foundation_joints()

        if not foundation_joints:
            logger.warning("No foundation joints found in Fou or Joint Displacements")
            return pd.DataFrame()

        df = self._read_sheet(self.PRIMARY_SHEET)
        df = df[["Story", "Label", "Unique Name", "Output Case", "Step Type", "Uz"]]

        # Convert Unique Name to string for filtering (drop decimal part)
        df["Unique Name"] = normalize_joint_names(df["Unique Name"])

        # Filter to foundation joints only
        df = df[df["Unique Name"].isin(foundation_joints)]

        if df.empty:
            logger.warning(f"No foundation joint data found for direction {direction}")
            return pd.DataFrame()

        df = self._filter_by_direction_regex(df, direction)

        # Numeric safety
        df["Uz"] = pd.to_numeric(df["Uz"], errors="coerce")

        # Filter to only Min step type (get minimum vertical displacement)
        df = df[df["Step Type"] == "Min"].copy()

        # Preserve joint order from Excel
        story_order = df["Story"].unique().tolist()
        label_order = df["Label"].unique().tolist()
        unique_name_order = df["Unique Name"].unique().tolist()

        # Min Uz per (Story, Label, Unique Name, Output Case)
        min_displacements = (
            df.groupby(["Story", "Label", "Unique Name", "Output Case"], sort=False)["Uz"]
            .min()
            .unstack()
            .reset_index()
        )
        min_displacements.columns.name = None

        min_displacements["Story"] = pd.Categorical(
            min_displacements["Story"], categories=story_order, ordered=True
        )
        min_displacements["Label"] = pd.Categorical(
            min_displacements["Label"], categories=label_order, ordered=True
        )
        min_displacements["Unique Name"] = pd.Categorical(
            min_displacements["Unique Name"], categories=unique_name_order, ordered=True
        )
        min_displacements = min_displacements.sort_values(
            ["Story", "Label", "Unique Name"]
        ).reset_index(drop=True)

        return min_displacements

    def get_foundation_joints(self) -> List[str]:
        """Identify foundation joints for vertical displacement analysis.

        Resolution order:
        1. If a ``Fou`` sheet exists (case-insensitive) and is populated, use it.
        2. Otherwise, auto-detect from ``Joint Displacements`` via
           :func:`~processing.excel_parser.detect_foundation_joints`.

        Returns:
            List of foundation joint unique names.
        """
        if self._foundation_joints is not None:
            return self._foundation_joints

        joints = read_foundation_joint_list(self.excel_data)
        if joints:
            self._foundation_joints = joints
            return joints

        # --- Priority 2: auto-detect from Joint Displacements ------------
        if self.validate_sheet_exists(self.PRIMARY_SHEET):
            try:
                df = self._read_sheet(self.PRIMARY_SHEET)
                joints = detect_foundation_joints(df)
                if joints:
                    self._foundation_joints = joints
                    return joints
            except Exception as e:
                logger.debug(f"Auto-detection of foundation joints failed: {e}")

        logger.warning("No foundation joints found (Fou empty or absent, auto-detect empty)")
        self._foundation_joints = []
        return []

    def get_available_directions(self) -> List[str]:
        """Detect available pushover directions from output cases."""
        df = self._read_sheet(self.PRIMARY_SHEET)

        if "Output Case" not in df.columns:
            return []

        output_cases = df["Output Case"].dropna().unique()

        directions = []
        if any("X" in str(case).upper() for case in output_cases):
            directions.append("X")
        if any("Y" in str(case).upper() for case in output_cases):
            directions.append("Y")

        return directions

    def get_output_cases(self, direction: str) -> List[str]:
        """Get list of output cases for a direction."""
        df = self._read_sheet(self.PRIMARY_SHEET)

        if "Output Case" not in df.columns:
            return []

        cases = self._filter_by_direction_regex(df, direction.upper())["Output Case"].unique()
        return sorted(cases.tolist())

    def get_foundation_joints_with_data(self) -> List[str]:
        """Get list of foundation joints that have displacement data."""
        foundation_joints = self.get_foundation_joints()

        if not foundation_joints:
            return []

        df = self._read_sheet(self.PRIMARY_SHEET)

        if "Unique Name" not in df.columns:
            return []

        df["Unique Name"] = normalize_joint_names(df["Unique Name"])
        joints_with_data = (
            df[df["Unique Name"].isin(foundation_joints)]["Unique Name"].unique().tolist()
        )

        return sorted(joints_with_data)

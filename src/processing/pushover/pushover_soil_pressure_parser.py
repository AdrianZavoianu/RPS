"""
Pushover Soil Pressure Parser

Parses pushover soil pressure results from Excel files.
Extracts minimum soil pressure per foundation element for each pushover step.
"""

import pandas as pd
from dataclasses import dataclass
from typing import List, Optional
import logging

from processing.pushover.pushover_base_parser import BasePushoverParser

logger = logging.getLogger(__name__)


@dataclass
class PushoverSoilPressureResults:
    """Container for pushover soil pressure data."""

    soil_pressures: Optional[pd.DataFrame] = None  # Min soil pressures per element
    direction: str = ""  # 'X' or 'Y'


class PushoverSoilPressureParser(BasePushoverParser):
    """Parser for pushover soil pressure Excel files.

    Extracts minimum soil pressure values for each foundation element at pushover steps.

    Based on NLTHA pattern:
    - Filters to pushover direction
    - Groups by Shell Object, Unique Name, Output Case
    - Takes minimum soil pressure per element/case (from Min step type)
    """

    PRIMARY_SHEET = "Soil Pressures"
    VALID_DIRECTIONS = ("X", "Y")

    def _parse_direction(self, direction: str) -> PushoverSoilPressureResults:
        results = PushoverSoilPressureResults(direction=direction)

        try:
            results.soil_pressures = self._extract_soil_pressures(direction)
        except Exception as e:
            logger.warning(f"Failed to extract soil pressures for {direction}: {e}")
            results.soil_pressures = None

        return results

    def _extract_soil_pressures(self, direction: str) -> pd.DataFrame:
        """Extract soil pressures for specified direction.

        Reads "Soil Pressures" sheet and calculates minimum pressure per element/case.

        Returns:
            DataFrame with columns: Shell Object, Unique Name, [Output Cases...]
        """
        df = self._read_sheet(self.PRIMARY_SHEET)

        expected_cols = [
            "Story",
            "Shell Object",
            "Unique Name",
            "Shell Element",
            "Joint",
            "Output Case",
            "Case Type",
            "Step Type",
            "Soil Pressure",
            "Global X",
            "Global Y",
            "Global Z",
        ]

        if not all(col in df.columns for col in expected_cols):
            raise ValueError("Soil Pressures sheet missing expected columns")

        df = df[expected_cols]
        df = self._filter_by_direction_regex(df, direction)

        # Numeric safety
        df["Soil Pressure"] = pd.to_numeric(df["Soil Pressure"], errors="coerce")

        # Filter to only Min step type (discard Max entries)
        df = df[df["Step Type"] == "Min"].copy()

        # Preserve element order from Excel
        shell_object_order = df["Shell Object"].unique().tolist()
        unique_name_order = df["Unique Name"].unique().tolist()

        # Min soil pressure per (Shell Object, Unique Name, Output Case)
        min_pressures = (
            df.groupby(["Shell Object", "Unique Name", "Output Case"], sort=False)["Soil Pressure"]
            .min()
            .unstack()
            .reset_index()
        )
        min_pressures.columns.name = None

        min_pressures["Shell Object"] = pd.Categorical(
            min_pressures["Shell Object"], categories=shell_object_order, ordered=True
        )
        min_pressures["Unique Name"] = pd.Categorical(
            min_pressures["Unique Name"], categories=unique_name_order, ordered=True
        )
        min_pressures = min_pressures.sort_values(["Shell Object", "Unique Name"]).reset_index(
            drop=True
        )

        return min_pressures

    def get_available_directions(self) -> List[str]:
        """Detect available pushover directions from output cases."""
        if not self.validate_sheet_exists(self.PRIMARY_SHEET):
            return []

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
        if not self.validate_sheet_exists(self.PRIMARY_SHEET):
            return []

        df = self._read_sheet(self.PRIMARY_SHEET)

        if "Output Case" not in df.columns:
            return []

        cases = self._filter_by_direction_regex(df, direction.upper())["Output Case"].unique()
        return sorted(cases.tolist())

    def get_foundation_elements(self) -> List[str]:
        """Get list of all foundation elements in the file (Unique Name)."""
        if not self.validate_sheet_exists(self.PRIMARY_SHEET):
            return []

        df = self._read_sheet(self.PRIMARY_SHEET)

        if "Unique Name" not in df.columns:
            return []

        elements = df["Unique Name"].dropna().astype(str).unique().tolist()
        return sorted(elements)

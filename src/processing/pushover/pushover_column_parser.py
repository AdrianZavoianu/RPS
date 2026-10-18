"""
Pushover Column Results Parser

Parses pushover column hinge rotations from Excel files.
Based on the approach from Old_scripts/ETPS/ETPS_Library/ETPS_Responses.py (get_columns_hinges)
"""

import pandas as pd
from dataclasses import dataclass
from typing import List, Optional
import logging

from processing.pushover.pushover_base_parser import BasePushoverParser

logger = logging.getLogger(__name__)


@dataclass
class PushoverColumnResults:
    """Container for pushover column results data."""

    rotations_r2: Optional[pd.DataFrame] = None  # R2 rotations
    rotations_r3: Optional[pd.DataFrame] = None  # R3 rotations
    direction: str = ""  # 'X' or 'Y'


class PushoverColumnParser(BasePushoverParser):
    """Parser for pushover column hinge rotation Excel files.

    Extracts rotation values (R2 and R3) for each column hinge location.

    Based on ETPS_Responses.py approach:
    - Filters to pushover direction
    - Groups by Frame/Wall, Unique Name, Output Case, Step Type
    - Extracts Max/Min values per hinge location
    """

    PRIMARY_SHEET = "Fiber Hinge States"

    def _parse_direction(self, direction: str) -> PushoverColumnResults:
        results = PushoverColumnResults(direction=direction)

        for attr, rotation_column in (("rotations_r2", "R2"), ("rotations_r3", "R3")):
            try:
                setattr(results, attr, self._extract_column_rotations(direction, rotation_column))
            except Exception as e:
                logger.warning(
                    f"Failed to extract {rotation_column} rotations for {direction}: {e}"
                )
                setattr(results, attr, None)

        return results

    def _extract_column_rotations(self, direction: str, rotation_column: str) -> pd.DataFrame:
        """Extract column rotations for specified direction and rotation type.

        Reads "Fiber Hinge States" sheet and calculates maximum rotation per
        column/hinge/case.

        Returns:
            DataFrame with columns: Frame/Wall, Unique Name, [Output Cases...]
        """
        df = self._read_sheet(self.PRIMARY_SHEET)
        df = df[["Frame/Wall", "Unique Name", "Output Case", "Step Type", rotation_column]]
        df = self._filter_by_direction(df, direction)

        # Preserve column and hinge order from Excel
        column_order = df["Frame/Wall"].unique().tolist()
        unique_name_order = df["Unique Name"].unique().tolist()

        # Absolute max across step types (Max/Min) per column/hinge/case
        max_rotations = self._aggregate_max_abs(
            df, ["Frame/Wall", "Unique Name", "Output Case"], rotation_column
        )

        max_rotations["Frame/Wall"] = pd.Categorical(
            max_rotations["Frame/Wall"], categories=column_order, ordered=True
        )
        max_rotations["Unique Name"] = pd.Categorical(
            max_rotations["Unique Name"], categories=unique_name_order, ordered=True
        )
        max_rotations = max_rotations.sort_values(["Frame/Wall", "Unique Name"]).reset_index(
            drop=True
        )

        return max_rotations

    def get_columns(self) -> List[str]:
        """Get list of all columns in the file."""
        df = self._read_sheet(self.PRIMARY_SHEET)
        return sorted(df["Frame/Wall"].unique().tolist())

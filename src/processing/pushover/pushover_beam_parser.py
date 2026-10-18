"""
Pushover Beam Results Parser

Parses pushover beam hinge rotations from Excel files.
Based on the approach from Old_scripts/ETPS/ETPS_Library/ETPS_Responses.py (get_beams_hinges)
"""

import pandas as pd
from dataclasses import dataclass
from typing import List, Optional
import logging

from processing.pushover.pushover_base_parser import BasePushoverParser

logger = logging.getLogger(__name__)


@dataclass
class PushoverBeamResults:
    """Container for pushover beam results data."""

    rotations: Optional[pd.DataFrame] = None  # R3 Plastic rotations
    direction: str = ""  # 'X' or 'Y'


class PushoverBeamParser(BasePushoverParser):
    """Parser for pushover beam hinge rotation Excel files.

    Extracts plastic rotation values (R3 Plastic) for each beam hinge location.

    Based on ETPS_Responses.py approach:
    - Filters to pushover direction
    - Groups by Frame/Wall, Unique Name, Output Case, Step Type
    - Extracts R3 Plastic values per hinge location
    """

    PRIMARY_SHEET = "Hinge States"

    def _parse_direction(self, direction: str) -> PushoverBeamResults:
        results = PushoverBeamResults(direction=direction)

        try:
            results.rotations = self._extract_beam_rotations(direction)
        except Exception as e:
            logger.warning(f"Failed to extract R3 Plastic rotations for {direction}: {e}")
            results.rotations = None

        return results

    def _extract_beam_rotations(self, direction: str) -> pd.DataFrame:
        """Extract beam rotations for specified direction.

        Reads "Hinge States" sheet and calculates maximum rotation per
        beam/hinge/case.

        Returns:
            DataFrame with columns: Frame/Wall, Unique Name, [Output Cases...]
        """
        df = self._read_sheet(self.PRIMARY_SHEET)
        df = df[["Frame/Wall", "Unique Name", "Output Case", "Step Type", "R3 Plastic"]]
        df = self._filter_by_direction(df, direction)

        # Preserve beam and hinge order from Excel
        beam_order = df["Frame/Wall"].unique().tolist()
        unique_name_order = df["Unique Name"].unique().tolist()

        # Absolute max across step types (Max/Min) per beam/hinge/case
        max_rotations = self._aggregate_max_abs(
            df, ["Frame/Wall", "Unique Name", "Output Case"], "R3 Plastic"
        )

        max_rotations = self._restore_order(max_rotations, "Frame/Wall", beam_order)
        max_rotations["Unique Name"] = pd.Categorical(
            max_rotations["Unique Name"], categories=unique_name_order, ordered=True
        )
        max_rotations = max_rotations.sort_values(["Frame/Wall", "Unique Name"]).reset_index(
            drop=True
        )

        return max_rotations

    def get_beams(self) -> List[str]:
        """Get list of all beams in the file."""
        df = self._read_sheet(self.PRIMARY_SHEET)
        return sorted(df["Frame/Wall"].unique().tolist())

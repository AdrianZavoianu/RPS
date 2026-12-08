"""
Pushover Beam Results Parser

Parses pushover beam hinge rotations from Excel files.
Based on the approach from Old_scripts/ETPS/ETPS_Library/ETPS_Responses.py (get_beams_hinges)
"""

from dataclasses import dataclass
from math import isfinite
from typing import List, Optional

import pandas as pd

from processing.pushover.pushover_base_parser import BasePushoverParser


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
    - Preserves host, hinge, and step type identity across output cases
    - Extracts R3 Plastic values per hinge location
    """

    PRIMARY_SHEET = "Hinge States"
    IDENTITY_COLUMNS = [
        "Frame/Wall",
        "Unique Name",
        "Step Type",
        "Hinge",
        "Generated Hinge",
        "Story",
    ]

    def _parse_direction(self, direction: str) -> PushoverBeamResults:
        return PushoverBeamResults(
            direction=direction, rotations=self._extract_beam_rotations(direction)
        )

    def _extract_beam_rotations(self, direction: str) -> pd.DataFrame:
        """Extract beam rotations for specified direction.

        Retains signed rotations separately for each hinge and step type.
        Repeated samples of the same identity use the signed absolute maximum.

        Returns:
            Identity columns followed by Rel Dist and output case values in radians.
        """
        df = self._read_sheet(self.PRIMARY_SHEET)
        required = self.IDENTITY_COLUMNS + ["Output Case", "R3 Plastic"]
        missing = [column for column in required if column not in df.columns]
        if missing:
            raise ValueError(f"Hinge States is missing required columns: {', '.join(missing)}")
        df = df[df["Frame/Wall"].astype(str).str.upper().str.startswith("B")].copy()
        df = self._filter_by_direction(df, direction)
        if df[required].isna().any().any():
            raise ValueError("Hinge States contains missing beam identity or rotation values")
        df["R3 Plastic"] = pd.to_numeric(df["R3 Plastic"], errors="raise")
        if not df["R3 Plastic"].map(isfinite).all():
            raise ValueError("Hinge States contains non-finite R3 Plastic values")
        df["Unique Name"] = df["Unique Name"].map(
            lambda value: (
                str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)
            )
        )
        identity = self.IDENTITY_COLUMNS.copy()
        if "Rel Dist" in df.columns:
            df["Rel Dist"] = pd.to_numeric(df["Rel Dist"], errors="raise")
            identity.append("Rel Dist")
        if df.empty:
            return pd.DataFrame(columns=identity)
        grouped = df.groupby(identity + ["Output Case"], sort=False, dropna=False)["R3 Plastic"]
        rotations = grouped.agg(lambda values: values.iloc[values.abs().argmax()])
        result = (
            rotations.unstack("Output Case")
            .reindex(
                index=rotations.index.droplevel("Output Case").drop_duplicates(),
                columns=df["Output Case"].unique(),
            )
            .reset_index()
        )
        result.columns.name = None
        return result

    def get_beams(self) -> List[str]:
        """Get list of all beams in the file."""
        df = self._read_sheet(self.PRIMARY_SHEET)
        names = df["Frame/Wall"].astype(str)
        return sorted(names[names.str.upper().str.startswith("B")].unique().tolist())

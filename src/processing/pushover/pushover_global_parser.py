"""
Pushover Global Results Parser

Parses pushover global results from Excel files (Story Drifts, Displacements, Forces).
Based on the approach from Old_scripts/ETPS/ETPS_Library/ETPS_Responses.py
"""

import pandas as pd
from dataclasses import dataclass
from typing import List, Optional
import logging

from processing.pushover.pushover_base_parser import BasePushoverParser

logger = logging.getLogger(__name__)


@dataclass
class PushoverGlobalResults:
    """Container for pushover global results data."""

    drifts: Optional[pd.DataFrame] = None
    displacements: Optional[pd.DataFrame] = None
    forces: Optional[pd.DataFrame] = None
    direction: str = ""  # 'X' or 'Y'


class PushoverGlobalParser(BasePushoverParser):
    """Parser for pushover global results Excel files.

    Extracts maximum values per story and output case for:
    - Story Drifts (max drift per story/case)
    - Story Displacements (max absolute displacement per story/case)
    - Story Forces (max absolute shear per story/case)

    Based on ETPS_Responses.py approach.
    """

    PRIMARY_SHEET = "Story Drifts"

    def _parse_direction(self, direction: str) -> PushoverGlobalResults:
        results = PushoverGlobalResults(direction=direction)

        for attr, extractor in (
            ("drifts", self._extract_drifts),
            ("displacements", self._extract_displacements),
            ("forces", self._extract_forces),
        ):
            try:
                setattr(results, attr, extractor(direction))
            except Exception as e:
                logger.warning(f"Failed to extract {attr} for {direction}: {e}")
                setattr(results, attr, None)

        return results

    def _extract_drifts(self, direction: str) -> pd.DataFrame:
        """Extract story drifts for specified direction.

        Reads "Story Drifts" sheet and calculates maximum drift per story/case.

        Returns:
            DataFrame with columns: Story, [Output Cases...]
        """
        df = self._read_sheet(self.PRIMARY_SHEET)
        df = df[["Story", "Output Case", "Step Type", "Direction", "Drift"]]

        # Filter by pushover direction (not drift component direction!)
        df = self._filter_by_direction(df, direction)

        if direction == "XY":
            # For XY, we need both X and Y components to compute the resultant
            df_x = df[df["Direction"] == "X"].rename(columns={"Drift": "Drift_X"})
            df_y = df[df["Direction"] == "Y"].rename(columns={"Drift": "Drift_Y"})

            df_merged = pd.merge(
                df_x[["Story", "Output Case", "Step Type", "Drift_X"]],
                df_y[["Story", "Output Case", "Step Type", "Drift_Y"]],
                on=["Story", "Output Case", "Step Type"],
                how="inner",
            )

            # Resultant drift: sqrt(Drift_X^2 + Drift_Y^2)
            df_merged["Drift"] = (df_merged["Drift_X"] ** 2 + df_merged["Drift_Y"] ** 2) ** 0.5
            df = df_merged[["Story", "Output Case", "Step Type", "Drift"]]
        else:
            # Only the primary drift component (Direction matches pushover direction)
            df = df[df["Direction"] == direction]

        # Preserve story order from Excel (first occurrence order)
        story_order = df["Story"].unique().tolist()

        max_drifts = (
            df.groupby(["Story", "Output Case"], sort=False)["Drift"]
            .apply(lambda x: x.max())
            .unstack()
            .reset_index()
        )
        max_drifts.columns.name = None

        max_drifts["Story"] = pd.Categorical(
            max_drifts["Story"], categories=story_order, ordered=True
        )
        max_drifts = max_drifts.sort_values("Story").reset_index(drop=True)

        return max_drifts

    def _extract_displacements(self, direction: str) -> pd.DataFrame:
        """Extract story displacements for specified direction.

        Reads "Joint Displacements" sheet and calculates maximum absolute
        displacement per story/case.

        Returns:
            DataFrame with columns: Story, [Output Cases...]
        """
        df = self._read_sheet("Joint Displacements")

        if direction == "XY":
            df = self._filter_by_direction(df, "XY")
            df = df[["Story", "Output Case", "Step Type", "Ux", "Uy"]]

            # Resultant displacement
            df["Disp"] = (df["Ux"] ** 2 + df["Uy"] ** 2) ** 0.5
            col_disp = "Disp"
        else:
            col_disp = "Ux" if direction == "X" else "Uy"
            df = df[["Story", "Output Case", "Step Type", col_disp]]
            df = self._filter_by_direction(df, direction)

        # Preserve story order from Excel (first occurrence order)
        story_order = df["Story"].unique().tolist()

        max_abs_disp = self._aggregate_max_abs(df, ["Story", "Output Case"], col_disp)

        max_abs_disp["Story"] = pd.Categorical(
            max_abs_disp["Story"], categories=story_order, ordered=True
        )
        max_abs_disp = max_abs_disp.sort_values("Story").reset_index(drop=True)

        return max_abs_disp

    def _extract_forces(self, direction: str) -> pd.DataFrame:
        """Extract story forces (shears) for specified direction.

        Reads "Story Forces" sheet and calculates maximum absolute shear
        per story/case (bottom location only).

        Returns:
            DataFrame with columns: Story, [Output Cases...]
        """
        df = self._read_sheet("Story Forces")

        # Filter to Bottom location only (exclude Top)
        df = df[~df["Location"].str.contains("Top", na=False)]

        if direction == "XY":
            df = self._filter_by_direction(df, "XY")
            df = df[["Story", "Output Case", "Step Type", "Location", "VX", "VY"]]

            # Resultant shear
            df["Shear"] = (df["VX"] ** 2 + df["VY"] ** 2) ** 0.5
            col_shear = "Shear"
        else:
            col_shear = "VX" if direction == "X" else "VY"
            df = df[["Story", "Output Case", "Step Type", "Location", col_shear]]
            df = self._filter_by_direction(df, direction)

        # Preserve story order from Excel (first occurrence order)
        story_order = df["Story"].unique().tolist()

        max_shears = self._aggregate_max_abs(df, ["Story", "Output Case"], col_shear)

        max_shears["Story"] = pd.Categorical(
            max_shears["Story"], categories=story_order, ordered=True
        )
        max_shears = max_shears.sort_values("Story").reset_index(drop=True)

        return max_shears

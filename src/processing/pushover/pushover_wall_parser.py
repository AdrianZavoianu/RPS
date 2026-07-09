"""
Pushover Wall Results Parser

Parses pushover wall (pier) forces from Excel files.
Based on the approach from Old_scripts/ETPS/ETPS_Library/ETPS_Responses.py (get_walls_piers_forces)
"""

import pandas as pd
from dataclasses import dataclass
from typing import List, Optional
import logging

from processing.pushover.pushover_base_parser import BasePushoverParser

logger = logging.getLogger(__name__)


@dataclass
class PushoverWallResults:
    """Container for pushover wall results data."""

    shears_v2: Optional[pd.DataFrame] = None  # V2 shear forces
    shears_v3: Optional[pd.DataFrame] = None  # V3 shear forces
    rotations: Optional[pd.DataFrame] = None  # Quad rotations
    direction: str = ""  # 'X' or 'Y'


class PushoverWallParser(BasePushoverParser):
    """Parser for pushover wall (pier) forces Excel files.

    Extracts maximum and minimum force values per pier, story, and output case for:
    - V2 shear (in-plane direction 2)
    - V3 shear (in-plane direction 3)

    Based on ETPS_Responses.py approach:
    - Filters to Bottom location only
    - Groups by Pier, Story, Output Case
    - Extracts Max/Min step type values
    """

    PRIMARY_SHEET = "Pier Forces"
    QUAD_SHEET = "Quad Strain Gauge - Rotation"

    def _parse_direction(self, direction: str) -> PushoverWallResults:
        results = PushoverWallResults(direction=direction)

        for attr, force_column in (("shears_v2", "V2"), ("shears_v3", "V3")):
            try:
                setattr(results, attr, self._extract_pier_forces(direction, force_column))
            except Exception as e:
                logger.warning(f"Failed to extract {force_column} shears for {direction}: {e}")
                setattr(results, attr, None)

        try:
            results.rotations = self._extract_quad_rotations(direction)
        except Exception as e:
            logger.warning(f"Failed to extract rotations for {direction}: {e}")
            results.rotations = None

        return results

    def _extract_pier_forces(self, direction: str, force_column: str) -> pd.DataFrame:
        """Extract pier forces for specified direction and force type.

        Reads "Pier Forces" sheet and calculates maximum force per pier/story/case.

        Returns:
            DataFrame with columns: Pier, Story, [Output Cases...]
        """
        df = self._read_sheet(self.PRIMARY_SHEET)
        df = df[["Story", "Pier", "Output Case", "Step Type", "Location", force_column]]
        df = self._filter_by_direction(df, direction)

        # Filter to Bottom location only (per ETPS pattern)
        df = df[df["Location"] == "Bottom"]

        # Preserve pier and story order from Excel
        pier_order = df["Pier"].unique().tolist()
        story_order = df["Story"].unique().tolist()

        # Absolute max across step types (Max/Min) per pier/story/case
        max_forces = self._aggregate_max_abs(df, ["Pier", "Story", "Output Case"], force_column)

        max_forces["Pier"] = pd.Categorical(max_forces["Pier"], categories=pier_order, ordered=True)
        max_forces["Story"] = pd.Categorical(
            max_forces["Story"], categories=story_order, ordered=True
        )
        max_forces = max_forces.sort_values(["Pier", "Story"]).reset_index(drop=True)

        return max_forces

    @staticmethod
    def _format_quad_label(value) -> str:
        """Normalize ETABS numeric ids while preserving named quad labels."""
        if pd.isna(value):
            return ""
        text = str(value).strip()
        try:
            numeric = float(text)
            if numeric.is_integer():
                return str(int(numeric))
        except (TypeError, ValueError):
            pass
        return text

    def _quad_label_series(self, df: pd.DataFrame) -> pd.Series:
        """Return per-row quad labels with a numeric id fallback for blank names."""
        name_labels = df["Name"].apply(self._format_quad_label)
        if "PropertyName" not in df.columns:
            return name_labels

        property_labels = df["PropertyName"].apply(self._format_quad_label)
        return property_labels.where(property_labels != "", name_labels)

    def _extract_quad_rotations(self, direction: str) -> pd.DataFrame:
        """Extract quad rotations for specified direction.

        Reads "Quad Strain Gauge - Rotation" sheet and calculates maximum rotation
        per quad/story/case.

        Returns:
            DataFrame with columns: Quad, Story, [Output Cases...]
        """
        df = self._read_sheet(self.QUAD_SHEET)

        required_cols = ["Story", "Name", "Output Case", "StepType", "Rotation"]
        if "PropertyName" in df.columns:
            required_cols.append("PropertyName")
        df = df[required_cols].copy()
        df["Quad"] = self._quad_label_series(df)

        df = self._filter_by_direction(df, direction)

        # Preserve element and story order from Excel
        element_order = df["Quad"].unique().tolist()
        story_order = df["Story"].unique().tolist()

        # Absolute max across step types (Max/Min) per quad/story/case
        max_rotations = self._aggregate_max_abs(df, ["Quad", "Story", "Output Case"], "Rotation")

        max_rotations["Quad"] = pd.Categorical(
            max_rotations["Quad"], categories=element_order, ordered=True
        )
        max_rotations["Story"] = pd.Categorical(
            max_rotations["Story"], categories=story_order, ordered=True
        )
        max_rotations = max_rotations.sort_values(["Quad", "Story"]).reset_index(drop=True)

        return max_rotations

    def get_piers(self) -> List[str]:
        """Get list of all piers in the file."""
        df = self._read_sheet(self.PRIMARY_SHEET)
        return sorted(df["Pier"].unique().tolist())

    def get_quads(self) -> List[str]:
        """Get list of all quad elements in the file."""
        try:
            df = self._read_sheet(self.QUAD_SHEET)
            return sorted(self._quad_label_series(df).dropna().unique().tolist())
        except Exception:
            return []

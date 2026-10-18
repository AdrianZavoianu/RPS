"""
Pushover Column Shear Parser

Parses pushover column shear forces (V2, V3) from "Element Forces - Columns" sheet.
"""

import pandas as pd
from dataclasses import dataclass
from typing import List, Optional
import logging

from processing.pushover.pushover_base_parser import BasePushoverParser

logger = logging.getLogger(__name__)


@dataclass
class PushoverColumnShearResults:
    """Container for pushover column shear results data."""

    shears_v2: Optional[pd.DataFrame] = None  # V2 shear forces
    shears_v3: Optional[pd.DataFrame] = None  # V3 shear forces
    direction: str = ""  # 'X' or 'Y'


class PushoverColumnShearParser(BasePushoverParser):
    """Parser for pushover column shear force Excel files.

    Extracts shear force values (V2, V3) for each column from "Element Forces - Columns" sheet.
    """

    PRIMARY_SHEET = "Element Forces - Columns"

    def _parse_direction(self, direction: str) -> PushoverColumnShearResults:
        results = PushoverColumnShearResults(direction=direction)

        for attr, shear_direction in (("shears_v2", "V2"), ("shears_v3", "V3")):
            try:
                setattr(results, attr, self._extract_column_shears(direction, shear_direction))
            except Exception as e:
                logger.warning(f"Failed to extract {shear_direction} shears for {direction}: {e}")
                setattr(results, attr, None)

        return results

    def _extract_column_shears(self, direction: str, shear_direction: str) -> pd.DataFrame:
        """Extract column shears for specified pushover and shear directions.

        Reads "Element Forces - Columns" sheet and calculates maximum shear per
        column/story/case.

        Returns:
            DataFrame with columns: Column, Story, [Output Cases...]
        """
        df = self._read_sheet(self.PRIMARY_SHEET)
        df = df[["Story", "Column", "Output Case", "Step Type", shear_direction]]
        df = self._filter_by_direction(df, direction)

        # Preserve column and story order from Excel
        column_order = df["Column"].unique().tolist()
        story_order = df["Story"].unique().tolist()

        # Absolute max across step types (Max/Min) per column/story/case.
        # fill_value keeps a 0.0 where a case has no row for a column/story pair.
        max_shears = (
            df.groupby(["Column", "Story", "Output Case"], sort=False)[shear_direction]
            .apply(lambda x: x.abs().max())
            .unstack(fill_value=0.0)
            .reset_index()
        )
        max_shears.columns.name = None

        max_shears["Column"] = pd.Categorical(
            max_shears["Column"], categories=column_order, ordered=True
        )
        max_shears["Story"] = pd.Categorical(
            max_shears["Story"], categories=story_order, ordered=True
        )
        max_shears = max_shears.sort_values(["Column", "Story"]).reset_index(drop=True)

        return max_shears

    def get_columns(self) -> List[str]:
        """Get list of all columns in the file."""
        df = self._read_sheet(self.PRIMARY_SHEET)
        return sorted(df["Column"].unique().tolist())

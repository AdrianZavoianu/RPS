"""
Pushover Brace Forces Parser.

Parses pushover brace axial forces from "Element Forces - Braces" sheets.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Optional

import pandas as pd

from processing.pushover.pushover_base_parser import BasePushoverParser

logger = logging.getLogger(__name__)


@dataclass
class PushoverBraceResults:
    """Container for pushover brace axial force data."""

    axials: Optional[pd.DataFrame] = None
    direction: str = ""


class PushoverBraceParser(BasePushoverParser):
    """Parser for pushover brace axial force Excel files."""

    PRIMARY_SHEET = "Element Forces - Braces"

    def _parse_direction(self, direction: str) -> PushoverBraceResults:
        results = PushoverBraceResults(direction=direction)
        try:
            results.axials = self._extract_brace_axials(direction)
        except Exception as exc:
            logger.warning("Failed to extract brace axials for %s: %s", direction, exc)
            results.axials = None
        return results

    def _extract_brace_axials(self, direction: str) -> pd.DataFrame:
        """Extract min/max brace axial forces per brace, story, and output case."""
        df = self._read_sheet(self.PRIMARY_SHEET)

        required_cols = ["Story", "Brace", "Output Case", "P"]
        df = df[required_cols].copy()

        df = self._filter_by_direction(df, direction)
        if df.empty:
            return pd.DataFrame(columns=["Brace", "Story", "Output Case", "MinAxial", "MaxAxial"])

        brace_order = df["Brace"].unique().tolist()
        story_order = df["Story"].unique().tolist()

        df["P"] = pd.to_numeric(df["P"], errors="coerce")
        df = df.dropna(subset=["P"])
        if df.empty:
            return pd.DataFrame(columns=["Brace", "Story", "Output Case", "MinAxial", "MaxAxial"])

        grouped = (
            df.groupby(["Brace", "Story", "Output Case"], sort=False)["P"]
            .agg(["min", "max"])
            .reset_index()
        )
        grouped = grouped.rename(columns={"min": "MinAxial", "max": "MaxAxial"})
        grouped["MinAxial"] = grouped["MinAxial"].round(1)
        grouped["MaxAxial"] = grouped["MaxAxial"].round(1)

        grouped["Brace"] = pd.Categorical(grouped["Brace"], categories=brace_order, ordered=True)
        grouped["Story"] = pd.Categorical(grouped["Story"], categories=story_order, ordered=True)
        grouped = grouped.sort_values(["Brace", "Story"]).reset_index(drop=True)

        return grouped[["Brace", "Story", "Output Case", "MinAxial", "MaxAxial"]]

    def get_braces(self) -> List[str]:
        """Get brace names from the file."""
        df = self._read_sheet(self.PRIMARY_SHEET)
        return sorted(df["Brace"].unique().tolist())

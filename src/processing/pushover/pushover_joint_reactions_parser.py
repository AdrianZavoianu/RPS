"""
Pushover Joint Reactions Parser

Parses pushover joint reaction results (FZ) from Excel files.
Extracts vertical reaction (FZ) per foundation joint specified in the FOU sheet
or auto-detected from Joint Displacements, keeping both Max (Compression)
and Min (Tension) step envelopes.
"""

import pandas as pd
from dataclasses import dataclass
from typing import List, Optional
import logging

from processing.pushover.pushover_base_parser import BasePushoverParser
from processing.excel_parser import detect_foundation_joints

logger = logging.getLogger(__name__)


@dataclass
class PushoverJointReactionsResults:
    """Container for pushover joint reaction data (FZ)."""

    max_reactions: Optional[pd.DataFrame] = None  # Max FZ (Compression) per joint
    min_reactions: Optional[pd.DataFrame] = None  # Min FZ (Tension) per joint
    direction: str = ""  # 'X' or 'Y'


class PushoverJointReactionsParser(BasePushoverParser):
    """Parser for pushover joint reaction Excel files.

    Extracts FZ reaction values for foundation joints at pushover steps.
    Uses the FOU sheet when available; otherwise auto-detects foundation
    joints from Joint Displacements.

    Two envelopes are produced per joint/output-case:
    - Max (Compression): maximum FZ from the 'Max' step rows
    - Min (Tension): minimum FZ from the 'Min' step rows
    """

    PRIMARY_SHEET = "Joint Reactions"
    VALID_DIRECTIONS = ("X", "Y")
    VALUE_COLUMN = "FZ"

    def __init__(self, file_path):
        super().__init__(file_path)
        self._foundation_joints = None

    def _parse_direction(self, direction: str) -> PushoverJointReactionsResults:
        results = PushoverJointReactionsResults(direction=direction)

        try:
            results.max_reactions = self._extract_reactions(direction, "Max")
        except Exception as e:
            logger.warning(f"Failed to extract Max joint reactions for {direction}: {e}")
            results.max_reactions = None

        try:
            results.min_reactions = self._extract_reactions(direction, "Min")
        except Exception as e:
            logger.warning(f"Failed to extract Min joint reactions for {direction}: {e}")
            results.min_reactions = None

        return results

    def _extract_reactions(self, direction: str, step_type: str) -> pd.DataFrame:
        """Extract FZ reactions for a direction and step type (Max/Min).

        Reads the "Joint Reactions" sheet filtered to foundation joints from the
        FOU sheet and aggregates FZ per joint/output-case.

        Args:
            direction: 'X' or 'Y'
            step_type: 'Max' (compression envelope) or 'Min' (tension envelope)

        Returns:
            Wide-format DataFrame: Story, Label, Unique Name, [Output Cases...]
        """
        foundation_joints = self.get_foundation_joints()

        if not foundation_joints:
            logger.warning("No foundation joints found in FOU sheet")
            return pd.DataFrame()

        df = self._read_sheet(self.PRIMARY_SHEET)
        df = df[["Story", "Label", "Unique Name", "Output Case", "Step Type", self.VALUE_COLUMN]]

        # Convert Unique Name to string for filtering (drop decimal part)
        df["Unique Name"] = df["Unique Name"].astype(str).str.split(".").str[0]

        # Filter to foundation joints only
        df = df[df["Unique Name"].isin(foundation_joints)]

        if df.empty:
            logger.warning(f"No foundation joint data found for direction {direction}")
            return pd.DataFrame()

        df = self._filter_by_direction_regex(df, direction)

        # Numeric safety
        df[self.VALUE_COLUMN] = pd.to_numeric(df[self.VALUE_COLUMN], errors="coerce")

        # Keep only the requested step type
        df = df[df["Step Type"] == step_type].copy()
        if df.empty:
            return pd.DataFrame()

        # Preserve joint order from Excel
        story_order = df["Story"].unique().tolist()
        label_order = df["Label"].unique().tolist()
        unique_name_order = df["Unique Name"].unique().tolist()

        # Compression keeps the largest FZ; tension keeps the smallest FZ.
        agg = "max" if step_type == "Max" else "min"
        reactions = (
            df.groupby(["Story", "Label", "Unique Name", "Output Case"], sort=False)[
                self.VALUE_COLUMN
            ]
            .agg(agg)
            .unstack()
            .reset_index()
        )
        reactions.columns.name = None

        reactions["Story"] = pd.Categorical(
            reactions["Story"], categories=story_order, ordered=True
        )
        reactions["Label"] = pd.Categorical(
            reactions["Label"], categories=label_order, ordered=True
        )
        reactions["Unique Name"] = pd.Categorical(
            reactions["Unique Name"], categories=unique_name_order, ordered=True
        )
        reactions = reactions.sort_values(["Story", "Label", "Unique Name"]).reset_index(drop=True)

        return reactions

    def get_foundation_joints(self) -> List[str]:
        """Identify foundation joints for reaction analysis.

        Resolution order:
        1. If a ``FOU`` / ``Fou`` sheet exists (case-insensitive), use it.
        2. Otherwise, auto-detect from ``Joint Displacements`` via
           :func:`~processing.excel_parser.detect_foundation_joints`.

        Returns:
            List of foundation joint unique names (as strings).
        """
        if self._foundation_joints is not None:
            return self._foundation_joints

        # --- Priority 1: explicit FOU sheet (case-insensitive) -----------
        sheet_name = self._find_fou_sheet()
        if sheet_name:
            try:
                raw = pd.read_excel(self.excel_data, sheet_name=sheet_name, header=None)
            except Exception as e:
                logger.error(f"Failed to read FOU sheet: {e}")
                raw = None

            if raw is not None:
                joints: List[str] = []
                for col in raw.columns:
                    series = raw[col].astype(str).str.strip()
                    header_rows = series[series.str.lower() == "unique name"].index
                    if len(header_rows) == 0:
                        continue
                    start = header_rows[0] + 1
                    values = raw[col].iloc[start:].dropna()
                    joints = [
                        str(v).split(".")[0] for v in values if str(v).strip() not in ("", "nan")
                    ]
                    break

                # Dedupe while preserving order
                seen = set()
                ordered = []
                for j in joints:
                    if j not in seen:
                        seen.add(j)
                        ordered.append(j)

                if ordered:
                    self._foundation_joints = ordered
                    return ordered

        # --- Priority 2: auto-detect from Joint Displacements ------------
        jd_sheet = "Joint Displacements"
        if self.validate_sheet_exists(jd_sheet):
            try:
                df = self._read_sheet(jd_sheet)
                detected = detect_foundation_joints(df)
                if detected:
                    self._foundation_joints = detected
                    return detected
            except Exception as e:
                logger.debug(f"Auto-detection of foundation joints failed: {e}")

        logger.warning("No foundation joints found (FOU sheet absent, auto-detect empty)")
        return []

    def _find_fou_sheet(self) -> Optional[str]:
        """Return the actual sheet name matching 'fou' case-insensitively."""
        for name in self.excel_data.sheet_names:
            if str(name).strip().lower() == "fou":
                return name
        return None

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
        df = self._read_sheet(self.PRIMARY_SHEET)

        if "Output Case" not in df.columns:
            return []

        cases = self._filter_by_direction_regex(df, direction.upper())["Output Case"].unique()
        return sorted(cases.tolist())

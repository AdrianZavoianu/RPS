"""
Pushover Joint Reactions Importer

Imports pushover joint reaction (FZ) results into the database.
Stores Max (Compression) and Min (Tension) FZ envelopes for each foundation
joint directly in JointResultsCache for fast retrieval.
"""

import logging
from typing import Dict, List, Set

import pandas as pd

from .pushover_joint_base import BasePushoverJointImporter
from .pushover_joint_reactions_parser import PushoverJointReactionsParser

logger = logging.getLogger(__name__)


class PushoverJointReactionsImporter(BasePushoverJointImporter):
    """Importer for pushover joint reactions (FZ).

    Produces two cached result types:
    - JointReactions_Max (Compression): max FZ per joint/case
    - JointReactions_Min (Tension): min FZ per joint/case
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # (story, label, unique_name) -> {load_case: value}
        self.max_data: Dict[tuple, Dict] = {}
        self.min_data: Dict[tuple, Dict] = {}

    def _create_parser(self) -> PushoverJointReactionsParser:
        return PushoverJointReactionsParser(self.file_path)

    def _get_result_types(self) -> List[str]:
        return ['JointReactions_Max', 'JointReactions_Min']

    def _get_stats_template(self) -> Dict:
        return {
            'x_joint_reactions': 0,
            'y_joint_reactions': 0,
            'errors': []
        }

    def _validate_required_sheets(self) -> bool:
        parser = self._create_parser()
        if not parser.validate_sheet_exists('Joint Reactions'):
            logger.warning("Joint Reactions sheet not found, skipping")
            return False
        if not parser._find_fou_sheet():
            logger.warning("FOU sheet not found, skipping joint reactions")
            return False
        return True

    def _import_direction(self, parser: PushoverJointReactionsParser, direction: str, selected_load_cases: Set[str]) -> Dict:
        stats = {'joint_reactions': 0}

        results = parser.parse(direction)

        if results.max_reactions is not None and not results.max_reactions.empty:
            stats['joint_reactions'] += self._import_reactions(
                results.max_reactions, selected_load_cases, self.max_data
            )

        if results.min_reactions is not None and not results.min_reactions.empty:
            stats['joint_reactions'] += self._import_reactions(
                results.min_reactions, selected_load_cases, self.min_data
            )

        return stats

    def _import_reactions(self, df: pd.DataFrame, selected_load_cases: Set[str], target: Dict[tuple, Dict]) -> int:
        """Accumulate reaction values from a wide-format DataFrame into target dict."""
        count = 0

        story_col = df.columns[0]       # 'Story'
        label_col = df.columns[1]       # 'Label'
        unique_name_col = df.columns[2]  # 'Unique Name'

        for _, row in df.iterrows():
            story_name = str(row[story_col])
            label = str(row[label_col]).split('.')[0]
            unique_name = str(row[unique_name_col]).split('.')[0]

            joint_key = (story_name, label, unique_name)
            if joint_key not in target:
                target[joint_key] = {}

            for load_case_name in df.columns[3:]:
                if load_case_name not in selected_load_cases:
                    continue

                value = row[load_case_name]
                if pd.isna(value):
                    continue

                self._get_or_create_load_case(load_case_name)
                target[joint_key][load_case_name] = float(value)
                count += 1

        return count

    def _build_cache(self) -> None:
        """Build joint results cache for both reaction envelopes."""
        self._delete_existing_cache(self._get_result_types())

        total = 0
        for result_type, data in (
            ("JointReactions_Max", self.max_data),
            ("JointReactions_Min", self.min_data),
        ):
            for (story, label, unique_name), reaction_data in data.items():
                if not reaction_data:
                    continue
                shell_object = f"{story}-{label}"
                cache_entry = self._create_cache_entry(
                    shell_object=shell_object,
                    unique_name=unique_name,
                    result_type=result_type,
                    results_matrix=reaction_data,
                )
                self.session.add(cache_entry)
                total += 1

        logger.info(f"Created {total} cache entries for joint reactions (Max/Min)")

"""
Pushover Column Shear Importer (v2 - using Template Method pattern)

Imports pushover column shear forces into the database.
This version extends BasePushoverImporter for reduced code duplication.
"""

import logging
from typing import Dict, Set, Any

import pandas as pd

from database.models import ColumnShear
from processing.pushover.pushover_base_importer import BasePushoverImporter, delete_scoped_rows
from processing.pushover.pushover_column_shear_parser import PushoverColumnShearParser

logger = logging.getLogger(__name__)


class PushoverColumnShearImporter(BasePushoverImporter):
    """Importer for pushover column shear forces.

    Imports column shear values (V2 and V3) from Excel files
    for both X and Y directions.

    This is a refactored version using the Template Method pattern,
    reducing ~390 lines to ~150 lines.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._parser = None

    def _get_parser(self) -> PushoverColumnShearParser:
        """Get or create parser instance (cached)."""
        if self._parser is None:
            self._parser = PushoverColumnShearParser(self.file_path)
        return self._parser

    def _create_stats_dict(self) -> Dict[str, Any]:
        """Create statistics dictionary for column shears."""
        return {
            "x_v2_shears": 0,
            "x_v3_shears": 0,
            "y_v2_shears": 0,
            "y_v3_shears": 0,
            "errors": [],
            "result_set_id": self.result_set_id,
        }

    def _ensure_entities(self):
        """Ensure all stories and column elements from data exist in database."""
        parser = self._get_parser()

        # Get columns and stories from first available direction
        if self.selected_load_cases_x:
            results = parser.parse("X")
        elif self.selected_load_cases_y:
            results = parser.parse("Y")
        else:
            return

        if results.shears_v2 is None:
            return

        df = results.shears_v2

        # Extract and create column elements (first column)
        column_names = df.iloc[:, 0].unique().tolist()
        for column_name in column_names:
            column_name_str = str(column_name)
            self._get_or_create_element(column_name_str, "Column")

        # Extract and create stories (second column)
        story_names = df.iloc[:, 1].unique().tolist()
        for story_name in story_names:
            story_name_str = str(story_name)
            self._get_or_create_story(story_name_str)

    def _import_direction(self, direction: str, selected_load_cases: Set[str]) -> Dict:
        """Import data for one direction."""
        stats = {"v2_shears": 0, "v3_shears": 0, "errors": []}
        parser = self._get_parser()
        results = parser.parse(direction)

        # Import V2 shears
        if results.shears_v2 is not None:
            stats["v2_shears"] = self._import_shears(results.shears_v2, "V2", selected_load_cases)

        # Import V3 shears
        if results.shears_v3 is not None:
            stats["v3_shears"] = self._import_shears(results.shears_v3, "V3", selected_load_cases)

        return stats

    def _import_shears(
        self, df: pd.DataFrame, direction: str, selected_load_cases: Set[str]
    ) -> int:
        """Import column shears from DataFrame.

        Args:
            df: DataFrame with columns: Column, Story, [Load Cases...]
            direction: 'V2' or 'V3'
            selected_load_cases: Set of load cases to import

        Returns:
            Count of imported records
        """
        count = 0
        category_id = self._get_or_create_result_category_id()
        delete_scoped_rows(
            self.session,
            ColumnShear,
            category_id,
            self.project_id,
            selected_load_cases,
            ColumnShear.direction == direction,
        )
        column_col = df.columns[0]  # 'Column'
        story_col = df.columns[1]  # 'Story'

        for _, row in df.iterrows():
            column_name = str(row[column_col])
            story_name = str(row[story_col])

            # Look up element and story from cache
            element = self.elements_cache.get(f"Column:{column_name}")
            story = self.stories_cache.get(story_name)

            if not element or not story:
                continue

            # Import each load case column
            for load_case_name in df.columns[2:]:
                if load_case_name not in selected_load_cases:
                    continue

                value = row[load_case_name]
                if pd.isna(value):
                    continue

                load_case = self._get_or_create_load_case(load_case_name)

                shear = ColumnShear(
                    element_id=element.id,
                    story_id=story.id,
                    load_case_id=load_case.id,
                    result_category_id=category_id,
                    direction=direction,
                    force=float(value),
                    story_sort_order=story.sort_order,
                )
                self.session.add(shear)
                count += 1

        return count

    def _build_cache(self):
        """Build element results cache for column shears."""
        self._delete_element_cache(["ColumnShears_V2", "ColumnShears_V3"])
        for direction in ("V2", "V3"):
            self._cache_element_values(
                ColumnShear,
                f"ColumnShears_{direction}",
                "force",
                ColumnShear.direction == direction,
            )
        logger.info("Built element cache for column shears")

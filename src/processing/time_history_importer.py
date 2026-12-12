"""Importer for time-history data into the database.

Handles importing parsed time series data into the TimeSeriesGlobalCache table.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set

from sqlalchemy.orm import Session

from database.models import ResultSet, Story, TimeSeriesGlobalCache
from database.repositories import MaterializationRepository, StoryRepository
from utils.provenance import file_source

from .time_history_parser import TimeHistoryParser, TimeSeriesData

logger = logging.getLogger(__name__)


@dataclass
class TimeHistoryImportResult:
    """What one file's import wrote, and the series it could not place."""

    load_case_name: str
    records: int
    # Series per story the Story Drifts sheet does not list; such series are not imported
    dropped_stories: Dict[str, int] = field(default_factory=dict)


class TimeHistoryImporter:
    """Imports time history data into the database."""

    def __init__(
        self,
        session: Session,
        project_id: int,
        result_set_id: int,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ):
        self.session = session
        self.project_id = project_id
        self.result_set_id = result_set_id
        self.progress_callback = progress_callback

        self._story_lookup: dict[str, int] = {}
        self._dropped: Counter[str] = Counter()  # series per unplaced story, per import_file
        self._story_repo = StoryRepository(session)

    def import_file(
        self,
        file_path: str | Path,
        selected_load_cases: Optional[Set[str]] = None,
    ) -> TimeHistoryImportResult:
        """Import a single time history file and commit it.

        Args:
            file_path: Path to the Excel file
            selected_load_cases: Optional set of load case names to import.
                                 If None, imports all load cases found.

        Returns:
            The records written and the series dropped per story; stories come from the
            Story Drifts sheet, so a series of any other story (e.g. 'Base') is dropped.
        """
        self._report_progress(0, "Parsing time history file...")

        parser = TimeHistoryParser(file_path)
        result = parser.parse()

        # Check if the load case should be imported
        if selected_load_cases and result.load_case_name not in selected_load_cases:
            self._report_progress(
                100, f"Skipping load case '{result.load_case_name}' (not selected)"
            )
            return TimeHistoryImportResult(result.load_case_name, records=0)

        self._dropped.clear()
        self._report_progress(20, f"Creating stories for {result.load_case_name}...")
        self._ensure_stories(result.stories)

        self._report_progress(30, "Importing drifts...")
        count = 0
        count += self._import_series(result.drifts_x, result.load_case_name, "Drifts", "X")
        count += self._import_series(result.drifts_y, result.load_case_name, "Drifts", "Y")

        self._report_progress(50, "Importing forces...")
        count += self._import_series(result.forces_x, result.load_case_name, "Forces", "X")
        count += self._import_series(result.forces_y, result.load_case_name, "Forces", "Y")

        self._report_progress(70, "Importing displacements...")
        count += self._import_series(
            result.displacements_x, result.load_case_name, "Displacements", "X"
        )
        count += self._import_series(
            result.displacements_y, result.load_case_name, "Displacements", "Y"
        )

        self._report_progress(85, "Importing accelerations...")
        count += self._import_series(
            result.accelerations_x, result.load_case_name, "Accelerations", "X"
        )
        count += self._import_series(
            result.accelerations_y, result.load_case_name, "Accelerations", "Y"
        )

        self._report_progress(95, "Committing to database...")
        scope = {
            "load_cases": [result.load_case_name],
            "families": ["Drifts", "Forces", "Displacements", "Accelerations"],
            "directions": ["X", "Y"],
        }
        if self._dropped:
            scope["series_not_imported_by_story"] = dict(self._dropped)
        MaterializationRepository(self.session).record(
            result_set=self.session.get(ResultSet, self.result_set_id),
            operation="time_history_import",
            scope=scope,
            sources=[file_source(file_path)],
            outcome="complete",
        )
        self.session.commit()

        self._report_progress(
            100, f"Imported {count} time series records for {result.load_case_name}"
        )
        if self._dropped:
            logger.warning(
                "%s: series of stories absent from the Story Drifts sheet not imported: %s",
                result.load_case_name,
                dict(self._dropped),
            )
        return TimeHistoryImportResult(result.load_case_name, count, dict(self._dropped))

    def _ensure_stories(self, story_names: List[str]) -> None:
        """Ensure all stories exist in the database and build lookup."""
        existing_stories = self._story_repo.get_by_project(self.project_id)
        existing_lookup = {s.name: s.id for s in existing_stories}

        for idx, name in enumerate(story_names):
            if name in existing_lookup:
                self._story_lookup[name] = existing_lookup[name]
            else:
                # Create new story
                story = Story(
                    project_id=self.project_id,
                    name=name,
                    sort_order=idx,
                )
                self.session.add(story)
                self.session.flush()
                self._story_lookup[name] = story.id

    def _import_series(
        self,
        series_list: List[TimeSeriesData],
        load_case_name: str,
        result_type: str,
        direction: str,
    ) -> int:
        """Import a list of time series for a result type.

        Args:
            series_list: List of TimeSeriesData objects
            load_case_name: Name of the load case (e.g., 'TH02')
            result_type: Type of result ('Drifts', 'Forces', etc.)
            direction: Direction ('X' or 'Y')

        Returns:
            Number of records imported
        """
        count = 0

        for series in series_list:
            story_id = self._story_lookup.get(series.story)
            if not story_id:
                self._dropped[series.story] += 1
                continue

            # Check if entry already exists
            existing = (
                self.session.query(TimeSeriesGlobalCache)
                .filter_by(
                    project_id=self.project_id,
                    result_set_id=self.result_set_id,
                    load_case_name=load_case_name,
                    result_type=result_type,
                    direction=direction,
                    story_id=story_id,
                )
                .first()
            )

            if existing:
                # Update existing entry
                existing.time_steps = series.time_steps
                existing.values = series.values
                existing.story_sort_order = series.story_sort_order
            else:
                # Create new entry
                cache_entry = TimeSeriesGlobalCache(
                    project_id=self.project_id,
                    result_set_id=self.result_set_id,
                    load_case_name=load_case_name,
                    result_type=result_type,
                    direction=direction,
                    story_id=story_id,
                    time_steps=series.time_steps,
                    values=series.values,
                    story_sort_order=series.story_sort_order,
                )
                self.session.add(cache_entry)

            count += 1

        return count

    def _report_progress(self, percent: int, message: str) -> None:
        """Report progress to callback if available."""
        if self.progress_callback:
            self.progress_callback(percent, message)
        logger.debug(f"Import progress: {percent}% - {message}")

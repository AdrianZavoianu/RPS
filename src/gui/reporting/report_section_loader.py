"""Report section data loader with caching."""

from __future__ import annotations

from typing import Iterable, Optional

import pandas as pd

from services.result_service.providers import JOINT_STORY_SCOPED_PREFIXES

from .report_models import ReportSection

# Joint result types with one row per joint, drawn as a scatter by load case
JOINT_TYPES = (
    "SoilPressures_Min",
    "VerticalDisplacements_Min",
    "JointReactions_Max",
    "JointReactions_Min",
)
# Story-scoped joint result types, drawn as a story scatter like the generic element sections
STORY_JOINT_TYPES = tuple(
    f"{base}_{axis}" for base in JOINT_STORY_SCOPED_PREFIXES for axis in ("X", "Y")
)
# Joint result types this loader can fetch; the report tree offers no others
REPORTABLE_JOINT_TYPES = JOINT_TYPES + STORY_JOINT_TYPES

# The soil pressure table drawers print abs() of every cell, so the report keeps soil pressures
# in magnitudes throughout (the app's table shows them signed).
# TODO: report signed soil pressures once draw_soil_pressures_table and the PDF soil pressure
# table stop printing abs(); remove this set then.
MAGNITUDE_JOINT_TYPES = {"SoilPressures_Min"}


class ReportSectionLoader:
    """Fetch and cache datasets for report sections."""

    def __init__(
        self, result_service, reporting_service, project_id: int, analysis_context: str
    ) -> None:
        self.result_service = result_service
        self.reporting_service = reporting_service
        self.project_id = project_id
        self.analysis_context = analysis_context
        self._cache: dict[tuple, object] = {}

    @property
    def _is_pushover(self) -> bool:
        return self.analysis_context == "Pushover"

    def needs_fetch(self, sections: Iterable[ReportSection]) -> bool:
        """Return True if any section is missing in the cache."""
        for section in sections:
            cache_key = self._cache_key(section)
            if cache_key and cache_key not in self._cache:
                return True
        return False

    def load_sections(self, sections: Iterable[ReportSection]) -> list[ReportSection]:
        """Load datasets for sections, using cache where possible."""
        loaded_sections = list(sections)
        for section in loaded_sections:
            cache_key = self._cache_key(section)
            if cache_key in self._cache:
                self._apply_cached(section, self._cache[cache_key])
                continue

            data = self._fetch_section_data(section)
            if cache_key:
                self._cache[cache_key] = data
            self._apply_cached(section, data)
        return loaded_sections

    def get_sections_with_data(self, sections: Iterable[ReportSection]) -> list[ReportSection]:
        """Return sections that have data available after loading."""
        loaded_sections = self.load_sections(sections)
        return [section for section in loaded_sections if self._has_data(section)]

    def _cache_key(self, section: ReportSection) -> Optional[tuple]:
        if section.category == "Global":
            return ("Global", section.result_type, section.direction, section.result_set_id)
        if section.category == "Element":
            return ("Element", section.result_type, section.result_set_id)
        if section.category == "Joint":
            return ("Joint", section.result_type, section.result_set_id)
        return None

    @staticmethod
    def _apply_cached(section: ReportSection, data: object) -> None:
        if section.category == "Global":
            section.dataset = data
        elif section.category == "Element":
            section.element_data = data
        elif section.category == "Joint":
            section.joint_data = data

    @staticmethod
    def _has_data(section: ReportSection) -> bool:
        if section.category == "Global":
            return section.dataset is not None
        if section.category == "Element":
            return section.element_data is not None
        if section.category == "Joint":
            return section.joint_data is not None
        return False

    def _fetch_section_data(self, section: ReportSection) -> object:
        if section.category == "Global":
            return self.result_service.get_standard_dataset(
                section.result_type,
                section.direction,
                section.result_set_id,
                is_pushover=self._is_pushover,
            )

        if section.category == "Element":
            if section.result_type == "BeamRotations":
                return self.reporting_service.get_beam_rotation_data(
                    self.project_id,
                    section.result_set_id,
                    self.analysis_context,
                )
            if section.result_type == "ColumnRotations":
                return self.reporting_service.get_column_rotation_data(
                    self.project_id,
                    section.result_set_id,
                    self.analysis_context,
                )
            if section.result_type == "WallShears":
                return self.reporting_service.get_wall_shear_data(
                    self.project_id,
                    section.result_set_id,
                    self.analysis_context,
                )
            if section.result_type == "QuadRotations":
                return self.reporting_service.get_quad_rotation_data(
                    self.project_id,
                    section.result_set_id,
                    self.analysis_context,
                )
            if section.result_type == "ColumnShears":
                return self.reporting_service.get_column_shear_data(
                    self.project_id,
                    section.result_set_id,
                    self.analysis_context,
                )
            if section.result_type == "ColumnAxials":
                return self.reporting_service.get_column_axial_data(
                    self.project_id,
                    section.result_set_id,
                    self.analysis_context,
                )
            if section.result_type == "BraceAxials":
                return self.reporting_service.get_brace_axial_data(
                    self.project_id,
                    section.result_set_id,
                    self.analysis_context,
                )
            if section.result_type == "WallShearHinges":
                return self.reporting_service.get_wall_shear_hinge_data(
                    self.project_id,
                    section.result_set_id,
                    self.analysis_context,
                )
            if section.result_type == "BraceAxialHinges":
                return self.reporting_service.get_brace_axial_hinge_data(
                    self.project_id,
                    section.result_set_id,
                    self.analysis_context,
                )
            return None

        if section.category == "Joint":
            if section.result_type in STORY_JOINT_TYPES:
                return self._fetch_story_joint_data(section.result_type, section.result_set_id)
            if section.result_type in JOINT_TYPES:
                return self._fetch_joint_data(section.result_type, section.result_set_id)
            return None

        return None

    def _fetch_joint_data(self, result_type: str, result_set_id: int) -> Optional[dict]:
        """One row per joint: the top 10 table and the load-case scatter of a joint section."""
        table = self._joint_table(result_type, result_set_id)
        if table is None:
            return None
        df, values, load_cases = table

        # The scatter plot's value axis starts at zero, so it plots magnitudes (as the app does)
        plot_data = [
            (lc_idx, abs(value))
            for lc_idx, load_case in enumerate(load_cases)
            for value in values[load_case].dropna()
        ]

        return {
            "all_data": df,
            "top_10": self._top_10(df, values),
            "load_cases": load_cases,
            "plot_data": plot_data,
        }

    def _fetch_story_joint_data(self, result_type: str, result_set_id: int) -> Optional[dict]:
        """One row per story and joint, shaped like the generic element data (story scatter)."""
        table = self._joint_table(result_type, result_set_id)
        if table is None:
            return None
        df, values, load_cases = table
        df = df.rename(columns={"Label": "Joint"})  # the app's joint table header

        # The provider sorts rows in building order, top story first; the plot lists the
        # stories bottom first, as the element sections do.
        top_first = list(dict.fromkeys(df["Story"]))
        story_order = {story: index for index, story in enumerate(top_first)}
        plot_data = [
            (story, story_order[story], value)
            for load_case in load_cases
            for story, value in zip(df["Story"], values[load_case])
            if pd.notna(value)
        ]

        return {
            "all_data": df,
            "top_10": self._top_10(df, values),
            "load_cases": load_cases,
            "stories": list(reversed(top_first)),
            "plot_data_max": plot_data,
            "plot_data_min": [],
        }

    def _joint_table(self, result_type: str, result_set_id: int):
        """The joint dataset as (table, load-case values, load cases), or None without data.

        Load cases and the Avg/Max/Min columns share one sign convention: the signed values
        of the app's joint table, except soil pressures (see MAGNITUDE_JOINT_TYPES). The
        provider's own Average/Maximum/Minimum columns are dropped so that the table does
        not print them as identity columns.
        """
        dataset = self.result_service.get_joint_dataset(
            result_type, result_set_id, is_pushover=self._is_pushover
        )
        if dataset is None or dataset.data is None or dataset.data.empty:
            return None

        load_cases = list(dataset.load_case_columns)
        if not load_cases:
            return None

        df = dataset.data.drop(columns=list(dataset.summary_columns))
        values = df[load_cases].astype(float)
        if result_type in MAGNITUDE_JOINT_TYPES:
            values = values.abs()
        df[load_cases] = values
        if not self._is_pushover:
            df["Avg"] = values.mean(axis=1)
        df["Max"] = values.max(axis=1)
        df["Min"] = values.min(axis=1)
        return df, values, load_cases

    @staticmethod
    def _top_10(df: pd.DataFrame, values: pd.DataFrame) -> pd.DataFrame:
        """The ten rows with the largest mean magnitude across load cases."""
        return df.loc[values.abs().mean(axis=1).nlargest(10).index]

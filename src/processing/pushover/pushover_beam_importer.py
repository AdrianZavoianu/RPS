"""
Pushover Beam Results Importer (v2 - using Template Method pattern)

Imports pushover beam hinge rotations into the database.
This version extends PushoverElementBaseImporter for reduced code duplication.
"""

from typing import List, Set

import pandas as pd

from database.models import (
    Element,
    Story,
    LoadCase,
    BeamRotation,
    ElementResultsCache,
    ResultCategory,
)
from processing.pushover.pushover_element_base import (
    PushoverElementBaseImporter,
    ResultTypeConfig,
)
from processing.pushover.pushover_beam_parser import PushoverBeamParser


class PushoverBeamImporter(PushoverElementBaseImporter):
    """Importer for pushover beam hinge rotations.

    Imports beam plastic rotation values (R3 Plastic) from Excel files
    for both X and Y directions.

    Source identity and signed step envelopes are retained in raw records.
    The over-height cache contains absolute maxima per beam label and story.
    """

    def _get_element_type(self) -> str:
        return "Beam"

    def _create_parser(self):
        return PushoverBeamParser(self.file_path)

    def _get_story_mapping_sheet(self) -> str:
        return "Hinge States"

    def _get_result_types(self) -> List[ResultTypeConfig]:
        return [
            ResultTypeConfig(
                name="rotations",
                attr_name="rotations",
                cache_suffix="",  # BeamRotations (no suffix)
                model_field="r3_plastic",
                model_class=BeamRotation,
            )
        ]

    def _create_result_record(
        self,
        config: ResultTypeConfig,
        element: Element,
        story: Story,
        load_case: LoadCase,
        value: float,
        story_sort_order: int,
    ) -> BeamRotation:
        return BeamRotation(
            element_id=element.id,
            story_id=story.id,
            load_case_id=load_case.id,
            r3_plastic=value,
            story_sort_order=story_sort_order,
        )

    def _get_cache_base_name(self) -> str:
        return "BeamRotations"

    def _ensure_entities(self) -> None:
        for direction, selected in (
            ("X", self.selected_load_cases_x),
            ("Y", self.selected_load_cases_y),
        ):
            if not selected:
                continue
            df = self._get_parser().parse(direction).rotations
            for _, row in df.iterrows():
                self._get_or_create_element(str(row["Frame/Wall"]), "Beam")
                self._get_or_create_story(str(row["Story"]), len(self.stories_cache))

        category = (
            self.session.query(ResultCategory)
            .filter_by(
                result_set_id=self.result_set_id,
                category_name="Pushover",
                category_type="Elements",
            )
            .first()
        )
        if category is None:
            category = ResultCategory(
                result_set_id=self.result_set_id,
                category_name="Pushover",
                category_type="Elements",
            )
            self.session.add(category)
            self.session.flush()
        self._result_category_id = category.id

    def _import_result_type(
        self, df: pd.DataFrame, config: ResultTypeConfig, selected_load_cases: Set[str]
    ) -> int:
        load_case_ids = self.session.query(LoadCase.id).filter(
            LoadCase.project_id == self.project_id, LoadCase.name.in_(selected_load_cases)
        )
        self.session.query(BeamRotation).filter(
            BeamRotation.result_category_id == self._result_category_id,
            BeamRotation.load_case_id.in_(load_case_ids),
        ).delete(synchronize_session=False)
        count = 0
        for _, row in df.iterrows():
            element = self.elements_cache[f"Beam:{row['Frame/Wall']}"]
            story = self.stories_cache[str(row["Story"])]
            for case_name in df.columns:
                if case_name not in selected_load_cases or pd.isna(row[case_name]):
                    continue
                record = self._create_result_record(
                    config,
                    element,
                    story,
                    self._get_or_create_load_case(case_name),
                    float(row[case_name]),
                    story.sort_order,
                )
                record.result_category_id = self._result_category_id
                record.frame_unique_name = str(row["Unique Name"])
                record.step_type = str(row["Step Type"])
                record.hinge = str(row["Hinge"])
                record.generated_hinge = str(row["Generated Hinge"])
                rel_dist = row.get("Rel Dist")
                record.rel_dist = float(rel_dist) if pd.notna(rel_dist) else None
                self.session.add(record)
                count += 1
        return count

    def _build_cache_for_type(self, config: ResultTypeConfig) -> None:
        records = (
            self.session.query(BeamRotation, LoadCase.name)
            .join(LoadCase, BeamRotation.load_case_id == LoadCase.id)
            .filter(BeamRotation.result_category_id == self._result_category_id)
            .all()
        )
        entries = {}
        for record, case_name in records:
            key = (record.element_id, record.story_id)
            if key not in entries:
                entries[key] = ElementResultsCache(
                    project_id=self.project_id,
                    result_set_id=self.result_set_id,
                    element_id=record.element_id,
                    story_id=record.story_id,
                    result_type=self._get_cache_base_name(),
                    story_sort_order=record.story_sort_order,
                    results_matrix={},
                )
            matrix = entries[key].results_matrix
            matrix[case_name] = max(matrix.get(case_name, 0.0), abs(record.r3_plastic))
        self.session.add_all(entries.values())

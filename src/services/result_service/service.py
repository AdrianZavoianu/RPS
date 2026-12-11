from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

import pandas as pd
from sqlalchemy import or_

from config.result_config import get_config
from database.repositories.element_results import ElementResultQueryRepository
from utils.timing import timed

from .comparison_builder import (
    build_element_comparison,
    build_global_comparison,
    build_joint_comparison,
    build_load_case_comparison,
)
from .maxmin_builder import build_drift_maxmin_dataset, build_generic_maxmin_dataset
from .metadata import build_display_label
from .rotation_builder import (
    result_set_scope,
    build_brace_axial_hinge_displacements_dataset,
    build_beam_rotations_dataset,
    build_column_rotations_dataset,
    build_quad_rotations_dataset,
    build_wall_shear_hinge_displacements_dataset,
)
from .models import (
    ComparisonDataset,
    LoadCaseComparisonDataset,
    MaxMinDataset,
    ResultDataset,
    ResultDatasetMeta,
)
from .providers import (
    ElementDatasetProvider,
    JointDatasetProvider,
    ResultCategory,
    StandardDatasetProvider,
)
from .story_loader import StoryProvider
from .summary_builder import ResultSetSummary, build_result_set_summary


class ResultDataService:
    """Fetches and caches result datasets for UI presentation."""

    def __init__(
        self,
        project_id: int,
        cache_repo,
        story_repo,
        load_case_repo,
        abs_maxmin_repo=None,
        element_cache_repo=None,
        element_repo=None,
        joint_cache_repo=None,
        session=None,
    ) -> None:
        self.project_id = project_id
        self.cache_repo = cache_repo
        self.story_repo = story_repo
        self.load_case_repo = load_case_repo
        self.abs_maxmin_repo = abs_maxmin_repo
        self.element_cache_repo = element_cache_repo
        self.element_repo = element_repo
        self.joint_cache_repo = joint_cache_repo
        self.session = session

        self._maxmin_cache: Dict[Tuple[str, int], Optional[MaxMinDataset]] = {}
        self._category_cache: Dict[int, Optional[int]] = {}
        self._comparison_cache: Dict[Tuple, Optional[ComparisonDataset]] = {}
        self._load_case_comparison_cache: Dict[Tuple, Optional[LoadCaseComparisonDataset]] = {}

        self._stories = StoryProvider(self.story_repo, self.project_id)
        self._dataset_providers = {
            ResultCategory.GLOBAL: StandardDatasetProvider(
                project_id=self.project_id,
                cache_repo=self.cache_repo,
                story_provider=self._stories,
            ),
            ResultCategory.ELEMENT: ElementDatasetProvider(
                project_id=self.project_id,
                element_cache_repo=self.element_cache_repo,
                story_provider=self._stories,
            ),
            ResultCategory.JOINT: JointDatasetProvider(
                project_id=self.project_id,
                joint_cache_repo=self.joint_cache_repo,
                story_provider=self._stories,
            ),
        }
        self._element_result_query_repo = (
            ElementResultQueryRepository(self.session) if self.session else None
        )

    # ------------------------------------------------------------------
    # Standard datasets
    # ------------------------------------------------------------------

    @timed
    def get_standard_dataset(
        self, result_type: str, direction: str, result_set_id: int, is_pushover: bool = False
    ) -> Optional[ResultDataset]:
        provider = self._dataset_providers[ResultCategory.GLOBAL]
        return provider.get(result_type, direction, result_set_id, is_pushover=is_pushover)

    def invalidate_standard_dataset(
        self, result_type: str, direction: str, result_set_id: int
    ) -> None:
        provider = self._dataset_providers[ResultCategory.GLOBAL]
        provider.invalidate(result_type, direction, result_set_id)

    # ------------------------------------------------------------------
    # Element datasets
    # ------------------------------------------------------------------

    @timed
    def get_element_dataset(
        self,
        element_id: int,
        result_type: str,
        direction: str,
        result_set_id: int,
        is_pushover: bool = False,
    ) -> Optional[ResultDataset]:
        provider = self._dataset_providers[ResultCategory.ELEMENT]
        return provider.get(
            element_id, result_type, direction, result_set_id, is_pushover=is_pushover
        )

    def invalidate_element_dataset(
        self, element_id: int, result_type: str, direction: str, result_set_id: int
    ) -> None:
        provider = self._dataset_providers[ResultCategory.ELEMENT]
        provider.invalidate(element_id, result_type, direction, result_set_id)

    # ------------------------------------------------------------------
    # Joint datasets (for soil pressures and other joint-based results)
    # ------------------------------------------------------------------

    @timed
    def get_joint_dataset(
        self, result_type: str, result_set_id: int, is_pushover: bool = False
    ) -> Optional[ResultDataset]:
        provider = self._dataset_providers[ResultCategory.JOINT]
        return provider.get(result_type, result_set_id, is_pushover=is_pushover)

    # ------------------------------------------------------------------
    # Result set summary
    # ------------------------------------------------------------------

    @timed
    def get_result_set_summary(self, result_set_id: int, is_pushover: bool) -> ResultSetSummary:
        """Governing value, location and load case of every result type the set caches."""
        if not (self.element_cache_repo and self.joint_cache_repo and self.element_repo):
            raise ValueError("The result set summary needs the element and joint repositories")
        project_id = self.project_id
        return build_result_set_summary(
            result_set_id=result_set_id,
            is_pushover=is_pushover,
            global_types=self.cache_repo.get_result_types(project_id, result_set_id),
            element_types=self.element_cache_repo.get_result_types(project_id, result_set_id),
            joint_types=self.joint_cache_repo.get_result_types(project_id, result_set_id),
            get_standard_dataset=self.get_standard_dataset,
            get_joint_dataset=self.get_joint_dataset,
            get_element_entries=lambda cache_type: self.element_cache_repo.get_all_for_type(
                project_id, result_set_id, cache_type
            ),
            element_names={e.id: e.name for e in self.element_repo.get_by_project(project_id)},
            story_names={story.id: story.name for story in self._stories.stories},
        )

    # ------------------------------------------------------------------
    # Max/min datasets
    # ------------------------------------------------------------------

    def get_maxmin_dataset(
        self,
        result_set_id: int,
        base_result_type: str = "Drifts",
    ) -> Optional[MaxMinDataset]:
        cache_key = (base_result_type, result_set_id)
        if cache_key in self._maxmin_cache:
            return self._maxmin_cache[cache_key]

        if base_result_type == "Drifts":
            if not self.abs_maxmin_repo:
                return None
            dataset = build_drift_maxmin_dataset(
                project_id=self.project_id,
                result_set_id=result_set_id,
                abs_maxmin_repo=self.abs_maxmin_repo,
                story_provider=self._stories,
                load_case_repo=self.load_case_repo,
                cache_repo=self.cache_repo,
            )
        else:
            if not self.session:
                return None
            dataset = build_generic_maxmin_dataset(
                project_id=self.project_id,
                result_set_id=result_set_id,
                base_result_type=base_result_type,
                session=self.session,
                category_id_provider=self._get_global_category_id,
                story_provider=self._stories,
            )

        self._maxmin_cache[cache_key] = dataset
        return dataset

    def invalidate_maxmin_dataset(
        self, result_set_id: int, base_result_type: str = "Drifts"
    ) -> None:
        cache_key = (base_result_type, result_set_id)
        self._maxmin_cache.pop(cache_key, None)

    # ------------------------------------------------------------------
    # Element max/min + rotation helpers
    # ------------------------------------------------------------------

    def get_element_maxmin_dataset(
        self,
        element_id: int,
        result_set_id: int,
        base_result_type: str = "WallShears",
    ) -> Optional[MaxMinDataset]:
        """Return absolute max/min dataset for element-specific results."""
        if not self.session or not self.element_repo or not self._element_result_query_repo:
            return None

        element = self.element_repo.get_by_id(element_id)
        if not element:
            return None

        query_result = self._element_result_query_repo.fetch_records(
            base_result_type=base_result_type,
            project_id=self.project_id,
            element_id=element_id,
            result_set_id=result_set_id,
        )

        if not query_result:
            return None

        records, model_info = query_result
        if not records:
            return None

        self._stories.ensure_loaded()
        story_lookup = {story.id: story for story in self._stories.stories}

        data_by_story: Dict[int, Dict[str, object]] = {}
        story_sort_orders: Dict[int, int] = {}
        directions_seen: Set[str] = set()

        for record, load_case, story in records:
            story_obj = story_lookup.get(story.id)
            if not story_obj:
                continue

            if story.id not in story_sort_orders:
                story_sort_orders[story.id] = getattr(record, "story_sort_order", None) or 0

            if model_info.direction_attr:
                direction = getattr(record, model_info.direction_attr, "") or ""
                directions_seen.add(direction)
            else:
                direction = ""
                directions_seen.add(direction)

            max_val = getattr(record, model_info.max_attr, None)
            min_val = getattr(record, model_info.min_attr, None)
            if max_val is None and min_val is None:
                continue

            row = data_by_story.setdefault(story.id, {"Story": story_obj.name})
            load_case_name = load_case.name

            # Several records can share a story and load case (the quads of a pier): the
            # cells are envelopes, so keep the max of Max and the min of Min.
            if max_val is not None:
                key = f"Max_{load_case_name}_{direction}" if direction else f"Max_{load_case_name}"
                value = max_val * model_info.multiplier
                row[key] = max(row.get(key, value), value)
            if min_val is not None:
                key = f"Min_{load_case_name}_{direction}" if direction else f"Min_{load_case_name}"
                value = min_val * model_info.multiplier
                row[key] = min(row.get(key, value), value)

        if not data_by_story:
            return None

        ordered_rows: List[Dict[str, object]] = [
            data_by_story[story_id]
            for story_id in sorted(
                data_by_story.keys(),
                key=lambda sid: (story_sort_orders.get(sid, 0), story_lookup[sid].name or ""),
            )
        ]

        df = pd.DataFrame(ordered_rows)
        result_type_key = f"MaxMin{base_result_type}"

        return MaxMinDataset(
            meta=ResultDatasetMeta(
                result_type=result_type_key,
                direction=None,
                result_set_id=result_set_id,
                display_name=build_display_label(result_type_key, None),
            ),
            data=df,
            directions=tuple(sorted(directions_seen)) or ("",),
            source_type=base_result_type,
        )

    def get_all_quad_rotations_dataset(
        self, result_set_id: int, max_min: str = "Max"
    ) -> Optional[pd.DataFrame]:
        """Return quad rotation points (all elements) for scatter visuals."""
        if not self.session or not self.element_repo:
            return None
        return build_quad_rotations_dataset(self.session, self.project_id, result_set_id, max_min)

    def get_all_wall_shear_hinge_displacements_dataset(
        self, result_set_id: int, max_min: str = "Max"
    ) -> Optional[pd.DataFrame]:
        """Return wall shear-hinge displacement points for the all-walls view."""
        if not self.session or not self.element_repo:
            return None
        return build_wall_shear_hinge_displacements_dataset(
            self.session, self.project_id, result_set_id, max_min
        )

    def get_all_brace_axial_hinge_displacements_dataset(
        self, result_set_id: int, max_min: str = "Max"
    ) -> Optional[pd.DataFrame]:
        """Return brace axial-hinge displacement points for the all-braces view."""
        if not self.session or not self.element_repo:
            return None
        return build_brace_axial_hinge_displacements_dataset(
            self.session, self.project_id, result_set_id, max_min
        )

    def get_all_column_rotations_dataset(
        self, result_set_id: int, max_min: str = "Max"
    ) -> Optional[pd.DataFrame]:
        """Return column rotation points (all elements) for scatter visuals."""
        if not self.session or not self.element_repo:
            return None
        return build_column_rotations_dataset(self.session, self.project_id, result_set_id, max_min)

    def get_all_beam_rotations_dataset(
        self, result_set_id: int, max_min: str = "Max"
    ) -> Optional[pd.DataFrame]:
        """Return beam rotation points (all elements) for scatter visuals."""
        if not self.session or not self.element_repo:
            return None
        return build_beam_rotations_dataset(self.session, self.project_id, result_set_id, max_min)

    def get_beam_rotations_table_dataset(self, result_set_id: int) -> Optional[pd.DataFrame]:
        """Return beam rotation data in wide format for table display."""
        if not self.session or not self.element_repo:
            return None

        from database.models import BeamRotation, LoadCase, Story, Element, ResultCategory

        records = (
            self.session.query(BeamRotation, LoadCase, Story, Element, ResultCategory)
            .join(LoadCase, BeamRotation.load_case_id == LoadCase.id)
            .join(Story, BeamRotation.story_id == Story.id)
            .join(Element, BeamRotation.element_id == Element.id)
            .outerjoin(ResultCategory, BeamRotation.result_category_id == ResultCategory.id)
            .filter(
                Story.project_id == self.project_id,
                result_set_scope(BeamRotation, result_set_id),
            )
            .order_by(Story.sort_order, Element.name, LoadCase.name)
            .all()
        )

        if not records:
            return None

        load_cases = sorted({lc.name for _, lc, *_, in records})
        data_dict: Dict[Tuple, Dict[str, object]] = {}

        for rotation, load_case, story, element, *_ in records:
            key = (
                story.name,
                element.name,
                rotation.frame_unique_name or "",
                rotation.step_type or "",
                rotation.hinge or "",
                rotation.generated_hinge or "",
                rotation.rel_dist,
            )
            entry = data_dict.setdefault(
                key,
                {
                    "Story": story.name,
                    "Frame/Wall": element.name,
                    "Unique Name": rotation.frame_unique_name or "",
                    "Step Type": rotation.step_type or "",
                    "Hinge": rotation.hinge or "",
                    "Generated Hinge": rotation.generated_hinge or "",
                    "Rel Dist": rotation.rel_dist,
                },
            )
            entry[load_case.name] = rotation.r3_plastic * 100.0

        df = pd.DataFrame(list(data_dict.values()))
        if df.empty:
            return None

        # Reorder columns: metadata first, then load cases in sorted order, then summary
        meta_cols = [
            "Story",
            "Frame/Wall",
            "Unique Name",
            "Step Type",
            "Hinge",
            "Generated Hinge",
            "Rel Dist",
        ]
        load_case_cols = [lc for lc in load_cases if lc in df.columns]

        if load_case_cols:
            df["Avg"] = df[load_case_cols].mean(axis=1)
            df["Max"] = df[load_case_cols].max(axis=1)
            df["Min"] = df[load_case_cols].min(axis=1)

        # Reorder columns
        ordered_cols = [c for c in meta_cols if c in df.columns] + load_case_cols
        if "Avg" in df.columns:
            ordered_cols += ["Avg", "Max", "Min"]
        df = df[ordered_cols]

        return df

    def get_all_brace_axials_dataset(
        self, result_set_id: int, max_min: str = "Max"
    ) -> Optional[pd.DataFrame]:
        """Return brace axial force points (all braces) for floor scatter visuals."""
        if not self.session or not self.element_repo:
            return None

        from database.models import BraceAxial, LoadCase, Story, Element, ResultCategory

        records = (
            self.session.query(BraceAxial, LoadCase, Story, Element, ResultCategory)
            .join(LoadCase, BraceAxial.load_case_id == LoadCase.id)
            .join(Story, BraceAxial.story_id == Story.id)
            .join(Element, BraceAxial.element_id == Element.id)
            .outerjoin(ResultCategory, BraceAxial.result_category_id == ResultCategory.id)
            .filter(
                Story.project_id == self.project_id,
                or_(
                    ResultCategory.result_set_id == result_set_id,
                    ResultCategory.result_set_id.is_(None),
                ),
            )
            .all()
        )

        if not records:
            return None

        data_rows: List[Dict[str, object]] = []
        for axial, load_case, story, element, _ in records:
            value = axial.max_axial if max_min == "Max" else axial.min_axial
            if value is None:
                continue

            story_order = axial.story_sort_order
            if story_order is None:
                story_order = story.sort_order or 0

            data_rows.append(
                {
                    "Element": element.name,
                    "Story": story.name,
                    "LoadCase": load_case.name,
                    "Rotation": value,
                    "StoryOrder": story_order,
                    "StoryIndex": story_order,
                }
            )

        if not data_rows:
            return None

        df = pd.DataFrame(data_rows)
        return df.sort_values(by="StoryOrder", ascending=True).reset_index(drop=True)

    def get_brace_axials_table_dataset(self, result_set_id: int) -> Optional[pd.DataFrame]:
        """Return brace axial force envelopes in wide format for table display."""
        if not self.session or not self.element_repo:
            return None

        from database.models import BraceAxial, LoadCase, Story, Element, ResultCategory

        records = (
            self.session.query(BraceAxial, LoadCase, Story, Element, ResultCategory)
            .join(LoadCase, BraceAxial.load_case_id == LoadCase.id)
            .join(Story, BraceAxial.story_id == Story.id)
            .join(Element, BraceAxial.element_id == Element.id)
            .outerjoin(ResultCategory, BraceAxial.result_category_id == ResultCategory.id)
            .filter(
                Story.project_id == self.project_id,
                or_(
                    ResultCategory.result_set_id == result_set_id,
                    ResultCategory.result_set_id.is_(None),
                ),
            )
            .order_by(Story.sort_order, Element.name, LoadCase.name)
            .all()
        )

        if not records:
            return None

        load_cases = sorted({load_case.name for _, load_case, *_, in records})
        data_dict: Dict[Tuple[str, str], Dict[str, object]] = {}
        story_orders: Dict[Tuple[str, str], int] = {}

        for axial, load_case, story, element, *_ in records:
            key = (story.name, element.name)
            story_orders.setdefault(
                key,
                (
                    axial.story_sort_order
                    if axial.story_sort_order is not None
                    else story.sort_order or 0
                ),
            )
            entry = data_dict.setdefault(
                key,
                {
                    "Story": story.name,
                    "Brace": element.name,
                },
            )
            entry[f"{load_case.name}_Min"] = axial.min_axial
            if axial.max_axial is not None:
                entry[f"{load_case.name}_Max"] = axial.max_axial

        rows = sorted(
            data_dict.values(),
            key=lambda row: (story_orders.get((row["Story"], row["Brace"]), 0), row["Brace"]),
        )
        df = pd.DataFrame(rows)
        if df.empty:
            return None

        load_case_cols = []
        for load_case in load_cases:
            for suffix in ("Min", "Max"):
                col = f"{load_case}_{suffix}"
                if col in df.columns:
                    load_case_cols.append(col)

        # Tension (_Max) and compression (_Min) are separate envelopes: summarising them
        # together would average a tension peak with a compression peak. Each envelope gets
        # its average ("Avg Max"/"Avg Min", as the Max/Min plots label them) and its extreme.
        max_cols = [col for col in load_case_cols if col.endswith("_Max")]
        min_cols = [col for col in load_case_cols if col.endswith("_Min")]
        summary_cols = []
        for name, cols, stat in (
            ("Avg Max", max_cols, "mean"),
            ("Avg Min", min_cols, "mean"),
            ("Max", max_cols, "max"),
            ("Min", min_cols, "min"),
        ):
            if cols:
                df[name] = df[cols].agg(stat, axis=1)
                summary_cols.append(name)

        return df[["Story", "Brace"] + load_case_cols + summary_cols]

    # ------------------------------------------------------------------
    # Comparison datasets
    # ------------------------------------------------------------------

    def get_comparison_dataset(
        self,
        result_type: str,
        direction: Optional[str],
        result_set_ids: List[int],
        metric: str = "Avg",
        element_id: Optional[int] = None,
        unique_name: Optional[str] = None,
    ) -> Optional[ComparisonDataset]:
        """
        Get comparison dataset for multiple result sets.

        Args:
            result_type: Result type (e.g., 'Drifts', 'WallShears', 'SoilPressures_Min')
            direction: Direction (e.g., 'X', 'V2')
            result_set_ids: List of result set IDs to compare
            metric: Metric to extract ('Avg', 'Max', 'Min')
            element_id: Element ID for element comparisons (None for global)
            unique_name: Unique name for joint comparisons (e.g., foundation element name)

        Returns:
            ComparisonDataset with merged data and warnings
        """
        if not result_set_ids:
            return None

        # Determine scope type
        if unique_name is not None:
            scope = "joint"
        elif element_id is not None:
            scope = "element"
        else:
            scope = "global"

        # Ordered: the ratio column divides the last set by the first
        cache_key = (
            scope,
            result_type,
            direction,
            element_id,
            unique_name,
            tuple(result_set_ids),
            metric,
        )

        if cache_key in self._comparison_cache:
            return self._comparison_cache[cache_key]

        # Get result type config
        transformer_key = f"{result_type}_{direction}" if direction else result_type
        config = get_config(transformer_key)

        # Get result set repository
        if not self.session:
            return None

        from database.repositories import ResultSetRepository

        result_set_repo = ResultSetRepository(self.session)

        # Build comparison dataset based on scope
        if unique_name is not None:
            # Joint comparison (soil pressures, vertical displacements)
            dataset = build_joint_comparison(
                result_type=result_type,
                unique_name=unique_name,
                result_set_ids=result_set_ids,
                config=config,
                get_dataset_func=self.get_joint_dataset,
                result_set_repo=result_set_repo,
            )
        elif element_id is not None:
            # Element comparison
            dataset = build_element_comparison(
                result_type=result_type,
                direction=direction,
                element_id=element_id,
                result_set_ids=result_set_ids,
                metric=metric,
                config=config,
                get_dataset_func=self.get_element_dataset,
                result_set_repo=result_set_repo,
            )
        else:
            # Global comparison
            dataset = build_global_comparison(
                result_type=result_type,
                direction=direction,
                result_set_ids=result_set_ids,
                metric=metric,
                config=config,
                get_dataset_func=self.get_standard_dataset,
                result_set_repo=result_set_repo,
            )

        self._comparison_cache[cache_key] = dataset
        return dataset

    def get_load_case_comparison(
        self,
        result_type: str,
        direction: Optional[str],
        result_set_ids: List[int],
        element_id: Optional[int] = None,
    ) -> Optional[LoadCaseComparisonDataset]:
        """Per-load-case breakdown of a comparison (one panel per load case).

        Companion to :meth:`get_comparison_dataset`, which averages the load
        cases into a single line per result set.

        Args:
            result_type: Result type (e.g., 'Drifts', 'WallShears')
            direction: Direction (e.g., 'X', 'V2') or None
            result_set_ids: Result sets to compare
            element_id: Element ID for element comparisons (None for global)
        """
        if not result_set_ids or not self.session:
            return None

        scope = "element" if element_id is not None else "global"
        cache_key = (scope, result_type, direction, element_id, tuple(result_set_ids))
        if cache_key in self._load_case_comparison_cache:
            return self._load_case_comparison_cache[cache_key]

        transformer_key = f"{result_type}_{direction}" if direction else result_type
        config = get_config(transformer_key)

        from database.repositories import ResultSetRepository

        if element_id is not None:

            def fetch(result_set_id: int):
                return self.get_element_dataset(element_id, result_type, direction, result_set_id)

        else:

            def fetch(result_set_id: int):
                return self.get_standard_dataset(result_type, direction, result_set_id)

        dataset = build_load_case_comparison(
            result_type=result_type,
            direction=direction,
            result_set_ids=result_set_ids,
            config=config,
            fetch_dataset=fetch,
            result_set_repo=ResultSetRepository(self.session),
        )

        self._load_case_comparison_cache[cache_key] = dataset
        return dataset

    def invalidate_comparison_cache(self) -> None:
        """Clear all comparison cache entries."""
        self._comparison_cache.clear()
        self._load_case_comparison_cache.clear()

    # ------------------------------------------------------------------
    # Cache controls
    # ------------------------------------------------------------------

    def invalidate_all(self) -> None:
        for provider in self._dataset_providers.values():
            provider.clear()
        self._maxmin_cache.clear()
        self._comparison_cache.clear()
        self._load_case_comparison_cache.clear()
        self._category_cache.clear()
        self._stories.clear()

    def invalidate_result_set(self, result_set_id: int) -> None:
        """Invalidate all caches associated with a specific result set."""
        for provider in self._dataset_providers.values():
            clear_fn = getattr(provider, "clear_for_result_set", None)
            if callable(clear_fn):
                clear_fn(result_set_id)

        # Drop max/min and comparison caches involving this result set
        maxmin_keys = [k for k in self._maxmin_cache if k[1] == result_set_id]
        for key in maxmin_keys:
            self._maxmin_cache.pop(key, None)

        # Comparison keys hold their result set ids as the only tuple part
        for cache in (self._comparison_cache, self._load_case_comparison_cache):
            stale = [
                key
                for key in cache
                if any(isinstance(part, tuple) and result_set_id in part for part in key)
            ]
            for key in stale:
                del cache[key]

        self._category_cache.pop(result_set_id, None)
        self._stories.clear()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_global_category_id(self, result_set_id: int) -> Optional[int]:
        if result_set_id in self._category_cache:
            return self._category_cache[result_set_id]

        if not self.session:
            self._category_cache[result_set_id] = None
            return None

        from database.models import ResultCategory

        category = (
            self.session.query(ResultCategory)
            .filter(
                ResultCategory.result_set_id == result_set_id,
                ResultCategory.category_name == "Envelopes",
                ResultCategory.category_type == "Global",
            )
            .first()
        )

        category_id = category.id if category else None
        self._category_cache[result_set_id] = category_id
        return category_id

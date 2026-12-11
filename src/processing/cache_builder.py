"""Cache generation helpers for wide-format result views.

This module generates wide-format cache tables for fast retrieval of result data.
The caches denormalize data into JSON matrices keyed by load case names.

Configuration-Driven Caching:
    The module supports config-driven caching via cache_builder_config.py.
    Use `_cache_global_result_type()` or `_cache_element_result_type()` for
    new result types instead of creating individual methods.

Performance Note:
    All cache methods use batched queries to minimize database round trips.
    Avoid per-record queries in cache building code.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, Tuple, Type

from sqlalchemy.orm import Session
from sqlalchemy import and_

from utils.timing import timed

from database.repositories import (
    CacheRepository,
    AbsoluteMaxMinDriftRepository,
    ElementRepository,
    ElementCacheRepository,
    JointCacheRepository,
)
from database.models import (
    StoryDrift,
    WallShear,
    WallShearHinge,
    BraceAxialHinge,
    ColumnShear,
    ColumnAxial,
    BraceAxial,
    ColumnRotation,
    QuadRotation,
    BeamRotation,
    SoilPressure,
    VerticalDisplacement,
    JointDrift,
    JointAcceleration,
    JointDisplacement,
    LoadCase,
    Story,
    Element,
)

logger = logging.getLogger(__name__)


class CacheBuilder:
    """Generates wide-format cache tables for a project/result set."""

    def __init__(
        self,
        *,
        session: Session,
        project_id: int,
        result_set_id: int,
        result_category_id: int,
    ) -> None:
        self.session = session
        self.project_id = project_id
        self.result_set_id = result_set_id
        self.result_category_id = result_category_id

        self._cache_repo = CacheRepository(session)
        self._abs_repo = AbsoluteMaxMinDriftRepository(session)
        self._element_repo = ElementRepository(session)
        self._element_cache_repo = ElementCacheRepository(session)
        self._joint_cache_repo = JointCacheRepository(session)

    @timed
    def generate_all(self) -> None:
        """Generate cache rows for all supported result types."""
        # Global caches are config-driven; update cache_builder_config.py to add new types.
        for config_name in ["drifts", "accelerations", "forces", "displacements"]:
            self.cache_from_config(config_name)

        # Element caches: declarative dispatch into the two generic builders.
        self._cache_element_results(
            WallShear,
            "Wall",
            "WallShears_{direction}",
            lambda r: r.force,
            directions=("V2", "V3"),
        )
        self._cache_element_results(
            WallShearHinge,
            "Wall",
            "WallShearHinges_Displacement",
            # The profile view is the absolute envelope. Signed Max/Min values
            # remain available through the dedicated Max/Min and All views.
            lambda r: r.displacement,
        )
        self._cache_element_results(
            BraceAxialHinge,
            "Brace",
            "BraceAxialHinges_Displacement",
            # Signed Max/Min values remain in the normalized rows; the profile
            # uses the governing absolute U1 displacement envelope.
            lambda r: r.displacement,
        )
        self._cache_element_results(
            ColumnShear,
            "Column",
            "ColumnShears_{direction}",
            lambda r: r.force,
            directions=("V2", "V3"),
        )
        self._cache_element_minmax(ColumnAxial, "Column", "ColumnAxials")
        self._cache_element_minmax(BraceAxial, "Brace", "BraceAxials")
        # Rotations use the NLTHA envelope value, falling back to the raw
        # value for pushover/single-case data (consistent with All Rotations view).
        self._cache_element_results(
            ColumnRotation,
            "Column",
            "ColumnRotations_{direction}",
            lambda r: r.max_rotation if r.max_rotation is not None else r.rotation,
            directions=("R2", "R3"),
        )
        self._cache_element_results(
            BeamRotation,
            "Beam",
            "BeamRotations_R3Plastic",
            lambda r: r.max_r3_plastic if r.max_r3_plastic is not None else r.r3_plastic,
            preserve_source_order=True,
        )
        self._cache_element_results(
            QuadRotation,
            "Quad",
            "QuadRotations_Pier",
            lambda r: r.max_rotation if r.max_rotation is not None else r.rotation,
        )

        self._cache_soil_pressures()
        self._cache_vertical_displacements()
        self._cache_joint_drifts()
        self._cache_joint_accelerations()
        self._cache_joint_displacements()
        self._calculate_absolute_maxmin()

    def _replace_global_cache_entries(
        self,
        result_type: str,
        story_matrices: Dict[int, Dict[str, Any]],
        story_sort_orders: Dict[int, int],
    ) -> None:
        timestamp = datetime.utcnow()
        entries = [
            {
                "project_id": self.project_id,
                "result_set_id": self.result_set_id,
                "result_type": result_type,
                "story_id": story_id,
                "results_matrix": results_matrix,
                "story_sort_order": story_sort_orders.get(story_id),
                "last_updated": timestamp,
            }
            for story_id, results_matrix in story_matrices.items()
        ]
        self._cache_repo.replace_cache_entries(
            project_id=self.project_id,
            result_set_id=self.result_set_id,
            result_type=result_type,
            entries=entries,
        )

    def _replace_element_cache_entries(
        self,
        result_type: str,
        entries: list[dict],
    ) -> None:
        self._element_cache_repo.replace_cache_entries(
            project_id=self.project_id,
            result_set_id=self.result_set_id,
            result_type=result_type,
            entries=entries,
        )

    def _replace_joint_cache_entries(
        self,
        result_type: str,
        entries: list[dict],
    ) -> None:
        self._joint_cache_repo.replace_cache_entries(
            project_id=self.project_id,
            result_set_id=self.result_set_id,
            result_type=result_type,
            entries=entries,
        )

    # ------------------------------------------------------------------
    # Generic Config-Driven Caching
    # ------------------------------------------------------------------

    def _cache_global_result_type(
        self,
        model_class: Type,
        result_type: str,
        value_field: str,
        has_direction: bool = True,
    ) -> None:
        """Generic method for caching story-level global results.

        This method can replace individual _cache_* methods for global results
        (drifts, accelerations, forces, displacements) by using configuration.

        Args:
            model_class: SQLAlchemy model class (e.g., StoryDrift)
            result_type: Cache result type name (e.g., "Drifts")
            value_field: Name of the value field on the model (e.g., "drift")
            has_direction: Whether the model has a direction field

        Example:
            # Instead of _cache_drifts():
            self._cache_global_result_type(
                model_class=StoryDrift,
                result_type="Drifts",
                value_field="drift",
                has_direction=True,
            )
        """
        # Build query
        query = (
            self.session.query(model_class, LoadCase.name)
            .join(LoadCase, model_class.load_case_id == LoadCase.id)
            .join(Story, model_class.story_id == Story.id)
            .filter(Story.project_id == self.project_id)
        )

        # Add result_category filter if model has it
        if hasattr(model_class, "result_category_id"):
            query = query.filter(model_class.result_category_id == self.result_category_id)

        records = query.all()

        # Group by story
        story_matrices: Dict[int, Dict[str, Any]] = {}
        story_sort_orders: Dict[int, int] = {}

        for record, load_case_name in records:
            story_id = record.story_id

            if story_id not in story_matrices:
                story_matrices[story_id] = {}
                story_sort_orders[story_id] = getattr(record, "story_sort_order", 0)

            # Build key with optional direction
            if has_direction and hasattr(record, "direction"):
                key = f"{load_case_name}_{record.direction}"
            else:
                key = load_case_name

            # Get value from the specified field
            value = getattr(record, value_field)
            story_matrices[story_id][key] = value

        self._replace_global_cache_entries(result_type, story_matrices, story_sort_orders)
        logger.debug(f"Cached {len(story_matrices)} stories for {result_type}")

    def cache_from_config(self, config_name: str) -> None:
        """Cache a result type using configuration from cache_builder_config.py.

        Covers the story-level global result types; element and joint caches have
        their own builder methods.

        Args:
            config_name: Name of the cache config (e.g., "drifts", "accelerations")

        Example:
            # Cache drifts using config
            builder.cache_from_config("drifts")

            # Or cache multiple types
            for config_name in ["drifts", "accelerations", "forces"]:
                builder.cache_from_config(config_name)
        """
        from processing.cache_builder_config import get_cache_config

        config = get_cache_config(config_name)

        # Get the model class dynamically
        import importlib

        model_module = importlib.import_module(config.model_module)
        model_class = getattr(model_module, config.model_class)

        self._cache_global_result_type(
            model_class=model_class,
            result_type=config.result_type,
            value_field=config.value_field,
            has_direction=config.direction_field is not None,
        )

    # ------------------------------------------------------------------
    # Element caches
    # ------------------------------------------------------------------
    def _query_element_records(self, model, element_type: str, *, order_by_id: bool = False):
        """Batched query of element results joined to LoadCase/Story/Element."""
        query = (
            self.session.query(model, LoadCase.name, Story, Element)
            .join(LoadCase, model.load_case_id == LoadCase.id)
            .join(Story, model.story_id == Story.id)
            .join(Element, model.element_id == Element.id)
            .filter(Element.project_id == self.project_id)
            .filter(Element.element_type == element_type)
            .filter(model.result_category_id == self.result_category_id)
        )
        if order_by_id:
            query = query.order_by(model.id)  # Preserve source Excel order
        return query.all()

    def _cache_element_results(
        self,
        model,
        element_type: str,
        result_type: str,
        value_of,
        *,
        directions: tuple = (),
        preserve_source_order: bool = False,
    ) -> None:
        """Generic element cache builder for single-value result types.

        Several records can share one (element, direction, story, load case): the quads of a
        pier, the hinges and Max/Min step rows of a beam. Every ``value_of`` is a Max or
        absolute envelope, so the cell keeps the largest of them.

        Args:
            model: SQLAlchemy element-result model (e.g., WallShear)
            element_type: Element.element_type filter (e.g., "Wall")
            result_type: Cache type name; may contain "{direction}" placeholder
            value_of: callable(record) -> cached value (a Max or absolute envelope)
            directions: expected direction values; seeds empty entry lists so
                stale caches are cleared even when no data exists
            preserve_source_order: order query by model.id (source Excel order)
        """
        records = self._query_element_records(
            model, element_type, order_by_id=preserve_source_order
        )

        has_direction = "{direction}" in result_type
        grouped: Dict[Tuple, Dict[int, Dict[str, Any]]] = {}
        story_sort_orders: Dict[Tuple, Any] = {}

        for record, case_name, story, element in records:
            key = (element.id, record.direction) if has_direction else (element.id,)
            story_data = grouped.setdefault(key, {})
            if story.id not in story_data:
                story_data[story.id] = {}
                story_sort_orders[(key, story.id)] = record.story_sort_order
            cases = story_data[story.id]
            value = value_of(record)
            cases[case_name] = max(cases.get(case_name, value), value)

        timestamp = datetime.utcnow()
        entries_by_type: Dict[str, list[dict]] = (
            {result_type.format(direction=d): [] for d in directions}
            if has_direction
            else {result_type: []}
        )

        for key, story_data in grouped.items():
            rt = result_type.format(direction=key[1]) if has_direction else result_type
            entry_list = entries_by_type.setdefault(rt, [])
            for story_id, results_matrix in story_data.items():
                entry_list.append(
                    {
                        "project_id": self.project_id,
                        "result_set_id": self.result_set_id,
                        "result_type": rt,
                        "element_id": key[0],
                        "story_id": story_id,
                        "results_matrix": results_matrix,
                        "story_sort_order": story_sort_orders.get((key, story_id)),
                        "last_updated": timestamp,
                    }
                )

        for rt, entries in entries_by_type.items():
            self._replace_element_cache_entries(rt, entries)

    def _cache_element_minmax(self, model, element_type: str, prefix: str) -> None:
        """Generic element cache builder for min/max axial result types.

        Produces "{prefix}_Min" and "{prefix}_Max" caches from the model's
        min_axial/max_axial fields; records sharing an element, story and load case
        reduce to the min of min_axial and the max of max_axial.
        """
        records = self._query_element_records(model, element_type)

        # Structure: {element_id: {story_id: {'min': {case: val}, 'max': {case: val}}}}
        grouped: Dict[int, Dict[int, Dict[str, dict]]] = {}
        story_sort_orders: Dict[Tuple[int, int], Any] = {}

        for record, case_name, story, element in records:
            elem_id = element.id
            story_data = grouped.setdefault(elem_id, {})
            if story.id not in story_data:
                story_data[story.id] = {"min": {}, "max": {}}
                story_sort_orders[(elem_id, story.id)] = record.story_sort_order

            mins = story_data[story.id]["min"]
            mins[case_name] = min(mins.get(case_name, record.min_axial), record.min_axial)
            if record.max_axial is not None:
                maxes = story_data[story.id]["max"]
                maxes[case_name] = max(maxes.get(case_name, record.max_axial), record.max_axial)

        timestamp = datetime.utcnow()
        entries_by_kind: Dict[str, list[dict]] = {"min": [], "max": []}

        for elem_id, story_data in grouped.items():
            for story_id, data in story_data.items():
                sort_order = story_sort_orders.get((elem_id, story_id))
                for kind in ("min", "max"):
                    if not data[kind]:
                        continue
                    entries_by_kind[kind].append(
                        {
                            "project_id": self.project_id,
                            "result_set_id": self.result_set_id,
                            "result_type": f"{prefix}_{kind.capitalize()}",
                            "element_id": elem_id,
                            "story_id": story_id,
                            "results_matrix": data[kind],
                            "story_sort_order": sort_order,
                            "last_updated": timestamp,
                        }
                    )

        self._replace_element_cache_entries(f"{prefix}_Min", entries_by_kind["min"])
        self._replace_element_cache_entries(f"{prefix}_Max", entries_by_kind["max"])

    # ------------------------------------------------------------------
    # Joint caches
    # ------------------------------------------------------------------
    def _cache_soil_pressures(self):
        pressures = (
            self.session.query(SoilPressure, LoadCase.name)
            .join(LoadCase, SoilPressure.load_case_id == LoadCase.id)
            .filter(SoilPressure.project_id == self.project_id)
            .filter(SoilPressure.result_set_id == self.result_set_id)
            .order_by(LoadCase.name)
            .all()
        )

        element_matrices = {}
        shell_objects = {}

        for pressure, load_case_name in pressures:
            unique_name = pressure.unique_name
            if unique_name not in element_matrices:
                element_matrices[unique_name] = {}
                shell_objects[unique_name] = pressure.shell_object

            element_matrices[unique_name][load_case_name] = pressure.min_pressure

        timestamp = datetime.utcnow()
        entries: list[dict] = []
        for unique_name, results_matrix in element_matrices.items():
            sorted_results_matrix = dict(sorted(results_matrix.items()))
            entries.append(
                {
                    "project_id": self.project_id,
                    "result_set_id": self.result_set_id,
                    "result_type": "SoilPressures_Min",
                    "shell_object": shell_objects[unique_name],
                    "unique_name": unique_name,
                    "results_matrix": sorted_results_matrix,
                    "last_updated": timestamp,
                }
            )

        self._replace_joint_cache_entries("SoilPressures_Min", entries)

    def _cache_vertical_displacements(self):
        displacements = (
            self.session.query(VerticalDisplacement, LoadCase.name)
            .join(LoadCase, VerticalDisplacement.load_case_id == LoadCase.id)
            .filter(VerticalDisplacement.project_id == self.project_id)
            .filter(VerticalDisplacement.result_set_id == self.result_set_id)
            .order_by(LoadCase.name)
            .all()
        )

        joint_matrices = {}
        joint_labels = {}

        for disp, load_case_name in displacements:
            unique_name = disp.unique_name
            if unique_name not in joint_matrices:
                joint_matrices[unique_name] = {}
                joint_labels[unique_name] = disp.label

            joint_matrices[unique_name][load_case_name] = disp.min_displacement

        timestamp = datetime.utcnow()
        entries: list[dict] = []
        for unique_name, results_matrix in joint_matrices.items():
            sorted_results_matrix = dict(sorted(results_matrix.items()))
            entries.append(
                {
                    "project_id": self.project_id,
                    "result_set_id": self.result_set_id,
                    "result_type": "VerticalDisplacements_Min",
                    "shell_object": joint_labels[unique_name],
                    "unique_name": unique_name,
                    "results_matrix": sorted_results_matrix,
                    "last_updated": timestamp,
                }
            )

        self._replace_joint_cache_entries("VerticalDisplacements_Min", entries)

    def _cache_joint_drifts(self):
        drifts = (
            self.session.query(JointDrift, LoadCase.name)
            .join(LoadCase, JointDrift.load_case_id == LoadCase.id)
            .filter(JointDrift.project_id == self.project_id)
            .filter(JointDrift.result_set_id == self.result_set_id)
            .order_by(LoadCase.name)
            .all()
        )

        x_matrices = {}
        y_matrices = {}
        joint_labels = {}

        for drift, load_case_name in drifts:
            unique_name = drift.unique_name
            if unique_name not in x_matrices:
                x_matrices[unique_name] = {}
                y_matrices[unique_name] = {}
                joint_labels[unique_name] = f"{drift.story} - {drift.label}"

            # Stored in percentage (e.g. 0.014327 -> 1.4327)
            x_matrices[unique_name][load_case_name] = drift.max_drift_x * 100.0
            y_matrices[unique_name][load_case_name] = drift.max_drift_y * 100.0

        timestamp = datetime.utcnow()

        # Legacy: the Max envelope view was removed - purge any cache rows from
        # imports made before that change.
        self._replace_joint_cache_entries("JointDrifts_Max", [])

        for result_type, matrix_dict in [
            ("JointDrifts_X", x_matrices),
            ("JointDrifts_Y", y_matrices),
        ]:
            entries: list[dict] = []
            for unique_name, results_matrix in matrix_dict.items():
                sorted_results_matrix = dict(sorted(results_matrix.items()))
                entries.append(
                    {
                        "project_id": self.project_id,
                        "result_set_id": self.result_set_id,
                        "result_type": result_type,
                        "shell_object": joint_labels[unique_name],
                        "unique_name": unique_name,
                        "results_matrix": sorted_results_matrix,
                        "last_updated": timestamp,
                    }
                )
            self._replace_joint_cache_entries(result_type, entries)

    def _cache_joint_displacements(self):
        displacements = (
            self.session.query(JointDisplacement, LoadCase.name)
            .join(LoadCase, JointDisplacement.load_case_id == LoadCase.id)
            .filter(JointDisplacement.project_id == self.project_id)
            .filter(JointDisplacement.result_set_id == self.result_set_id)
            .order_by(LoadCase.name)
            .all()
        )

        x_matrices = {}
        y_matrices = {}
        joint_labels = {}

        for displacement, load_case_name in displacements:
            unique_name = displacement.unique_name
            if unique_name not in x_matrices:
                x_matrices[unique_name] = {}
                y_matrices[unique_name] = {}
                joint_labels[unique_name] = f"{displacement.story} - {displacement.label}"

            x_matrices[unique_name][load_case_name] = displacement.max_disp_x
            y_matrices[unique_name][load_case_name] = displacement.max_disp_y

        timestamp = datetime.utcnow()

        for result_type, matrix_dict in [
            ("JointDisplacements_X", x_matrices),
            ("JointDisplacements_Y", y_matrices),
        ]:
            entries: list[dict] = []
            for unique_name, results_matrix in matrix_dict.items():
                sorted_results_matrix = dict(sorted(results_matrix.items()))
                entries.append(
                    {
                        "project_id": self.project_id,
                        "result_set_id": self.result_set_id,
                        "result_type": result_type,
                        "shell_object": joint_labels[unique_name],
                        "unique_name": unique_name,
                        "results_matrix": sorted_results_matrix,
                        "last_updated": timestamp,
                    }
                )
            self._replace_joint_cache_entries(result_type, entries)

    def _cache_joint_accelerations(self):
        accelerations = (
            self.session.query(JointAcceleration, LoadCase.name)
            .join(LoadCase, JointAcceleration.load_case_id == LoadCase.id)
            .filter(JointAcceleration.project_id == self.project_id)
            .filter(JointAcceleration.result_set_id == self.result_set_id)
            .order_by(LoadCase.name)
            .all()
        )

        x_matrices = {}
        y_matrices = {}
        joint_labels = {}

        for acceleration, load_case_name in accelerations:
            unique_name = acceleration.unique_name
            if unique_name not in x_matrices:
                x_matrices[unique_name] = {}
                y_matrices[unique_name] = {}
                joint_labels[unique_name] = f"{acceleration.story} - {acceleration.label}"

            # Already stored in g by the importer
            x_matrices[unique_name][load_case_name] = acceleration.max_accel_x
            y_matrices[unique_name][load_case_name] = acceleration.max_accel_y

        timestamp = datetime.utcnow()

        for result_type, matrix_dict in [
            ("JointAccelerations_X", x_matrices),
            ("JointAccelerations_Y", y_matrices),
        ]:
            entries: list[dict] = []
            for unique_name, results_matrix in matrix_dict.items():
                sorted_results_matrix = dict(sorted(results_matrix.items()))
                entries.append(
                    {
                        "project_id": self.project_id,
                        "result_set_id": self.result_set_id,
                        "result_type": result_type,
                        "shell_object": joint_labels[unique_name],
                        "unique_name": unique_name,
                        "results_matrix": sorted_results_matrix,
                        "last_updated": timestamp,
                    }
                )
            self._replace_joint_cache_entries(result_type, entries)

    # ------------------------------------------------------------------
    # Envelope helpers
    # ------------------------------------------------------------------
    def _calculate_absolute_maxmin(self):
        drifts = (
            self.session.query(StoryDrift, LoadCase, Story)
            .join(LoadCase, StoryDrift.load_case_id == LoadCase.id)
            .join(Story, StoryDrift.story_id == Story.id)
            .filter(
                and_(
                    Story.project_id == self.project_id,
                    StoryDrift.result_category_id == self.result_category_id,
                )
            )
            .all()
        )

        self._abs_repo.delete_by_result_set(self.project_id, self.result_set_id)

        if not drifts:
            return

        aggregates: Dict[Tuple[int, int, str], Dict[str, Any]] = {}

        for drift, load_case, story in drifts:
            key = (story.id, load_case.id, drift.direction)
            max_val = drift.max_drift if drift.max_drift is not None else drift.drift
            min_val = drift.min_drift if drift.min_drift is not None else drift.drift

            if abs(max_val) >= abs(min_val):
                abs_val = abs(max_val)
                sign = "positive" if max_val >= 0 else "negative"
                source_max = max_val
                source_min = min_val
            else:
                abs_val = abs(min_val)
                sign = "positive" if min_val >= 0 else "negative"
                source_max = max_val
                source_min = min_val

            current = aggregates.get(key)
            if not current or abs_val > current["absolute_max_drift"]:
                aggregates[key] = {
                    "project_id": self.project_id,
                    "result_set_id": self.result_set_id,
                    "story_id": story.id,
                    "load_case_id": load_case.id,
                    "direction": drift.direction,
                    "absolute_max_drift": abs_val,
                    "sign": sign,
                    "original_max": source_max,
                    "original_min": source_min,
                }

        if aggregates:
            self._abs_repo.bulk_create(list(aggregates.values()))

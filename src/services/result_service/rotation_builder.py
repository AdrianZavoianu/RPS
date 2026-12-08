"""Builders for all-element hinge/rotation scatter datasets.

Each builder returns a DataFrame with columns:
Element, UniqueName, Story, LoadCase, [Direction,] Rotation, StoryOrder, StoryIndex
sorted by StoryOrder ascending. Rotations are converted from radians to
percentages (x100) for display. UniqueName (and the beam hinge columns) carry
the host identification used by the plot hover readout.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

import pandas as pd
from sqlalchemy import and_, or_, select
from sqlalchemy.sql.elements import ColumnElement


def result_set_scope(model, result_set_id: int, legacy=None) -> ColumnElement[bool]:
    """Rows of `model` in this result set; unscoped rows only while the set has none.

    Pushover rows imported before they carried a category have none; they stay visible until
    their result set is re-imported (owner decision, plan R9). `legacy` further narrows which
    unscoped rows qualify. The query must outer-join ResultCategory on the row's category.
    """
    from database.models import ResultCategory

    scoped_records = (
        select(model.id)
        .join(ResultCategory, model.result_category_id == ResultCategory.id)
        .where(ResultCategory.result_set_id == result_set_id)
        .correlate(None)
        .exists()
    )
    unscoped = and_(model.result_category_id.is_(None), ~scoped_records)
    if legacy is not None:
        unscoped = and_(unscoped, legacy)
    return or_(ResultCategory.result_set_id == result_set_id, unscoped)


def _query_rotation_records(
    session, model, project_id: int, result_set_id: int, *, require_category: bool, filters=()
):
    """Query rotation records joined to LoadCase/Story/Element.

    require_category=True uses an inner join on ResultCategory (rows must
    belong to the result set); False keeps rows with no category via outer
    join (legacy data imported before categories existed).
    """
    from database.models import Element, LoadCase, ResultCategory, Story

    query = (
        session.query(model, LoadCase, Story, Element)
        .join(LoadCase, model.load_case_id == LoadCase.id)
        .join(Story, model.story_id == Story.id)
        .join(Element, model.element_id == Element.id)
    )
    if require_category:
        query = query.join(ResultCategory, model.result_category_id == ResultCategory.id).filter(
            Story.project_id == project_id,
            ResultCategory.result_set_id == result_set_id,
        )
    else:
        query = query.outerjoin(
            ResultCategory, model.result_category_id == ResultCategory.id
        ).filter(
            Story.project_id == project_id,
            or_(
                ResultCategory.result_set_id == result_set_id,
                ResultCategory.result_set_id.is_(None),
            ),
        )
    return query.filter(*filters).all()


def _rows_to_dataframe(data_rows: List[Dict[str, object]]) -> Optional[pd.DataFrame]:
    if not data_rows:
        return None
    df = pd.DataFrame(data_rows)
    return df.sort_values(by="StoryOrder", ascending=True).reset_index(drop=True)


def _build_rows(
    records,
    value_extractor: Callable,
    extra_columns: Optional[Callable] = None,
    value_multiplier: float = 100.0,
) -> List[Dict[str, object]]:
    """Assemble scatter rows from (rotation, load_case, story, element) records."""
    data_rows: List[Dict[str, object]] = []
    for rotation, load_case, story, element in records:
        value = value_extractor(rotation)
        if value is None:
            continue
        row = {
            "Element": element.name,
            "UniqueName": element.unique_name,
            "Story": story.name,
            "LoadCase": load_case.name,
            "Rotation": value * value_multiplier,
            "StoryOrder": story.sort_order or 0,
            "StoryIndex": story.sort_order or 0,
        }
        if extra_columns:
            row.update(extra_columns(rotation))
        data_rows.append(row)
    return data_rows


def build_quad_rotations_dataset(
    session, project_id: int, result_set_id: int, max_min: str = "Max"
) -> Optional[pd.DataFrame]:
    """Quad rotation points for all elements, with cache-table fallback."""
    from database.models import Element, ElementResultsCache, QuadRotation, Story

    def extract(rotation):
        value = rotation.max_rotation if max_min == "Max" else rotation.min_rotation
        return value if value is not None else rotation.rotation

    records = _query_rotation_records(
        session, QuadRotation, project_id, result_set_id, require_category=True
    )
    data_rows = _build_rows(records, extract)

    if not data_rows:
        # Raw rows may be absent for older imports; fall back to the cache table.
        cache_rows = (
            session.query(ElementResultsCache, Story, Element)
            .join(Story, ElementResultsCache.story_id == Story.id)
            .join(Element, ElementResultsCache.element_id == Element.id)
            .filter(
                ElementResultsCache.project_id == project_id,
                ElementResultsCache.result_set_id == result_set_id,
                ElementResultsCache.result_type.in_(["QuadRotations", "QuadRotations_Pier"]),
            )
            .all()
        )

        for cache_entry, story, element in cache_rows:
            if cache_entry.result_type == "QuadRotations_Pier" and max_min != "Max":
                continue

            for load_case_name, value in (cache_entry.results_matrix or {}).items():
                if value is None:
                    continue
                data_rows.append(
                    {
                        "Element": element.name,
                        "UniqueName": element.unique_name,
                        "Story": story.name,
                        "LoadCase": load_case_name,
                        "Rotation": float(value) * 100.0,
                        "StoryOrder": (
                            cache_entry.story_sort_order
                            if cache_entry.story_sort_order is not None
                            else story.sort_order or 0
                        ),
                        "StoryIndex": story.sort_order or 0,
                    }
                )

    return _rows_to_dataframe(data_rows)


def build_column_rotations_dataset(
    session, project_id: int, result_set_id: int, max_min: str = "Max"
) -> Optional[pd.DataFrame]:
    """Column rotation points for all elements (includes Direction column)."""
    from database.models import ColumnRotation

    def extract(rotation):
        # NLTHA envelope data carries max/min; pushover rows only have `rotation`.
        if rotation.max_rotation is not None or rotation.min_rotation is not None:
            return rotation.max_rotation if max_min == "Max" else rotation.min_rotation
        return rotation.rotation

    records = _query_rotation_records(
        session,
        ColumnRotation,
        project_id,
        result_set_id,
        require_category=False,
        filters=(result_set_scope(ColumnRotation, result_set_id),),
    )
    data_rows = _build_rows(records, extract, extra_columns=lambda r: {"Direction": r.direction})
    return _rows_to_dataframe(data_rows)


def build_beam_rotations_dataset(
    session, project_id: int, result_set_id: int, max_min: str = "Max"
) -> Optional[pd.DataFrame]:
    """Beam rotation points for all elements, honouring step_type when present."""
    from database.models import BeamRotation

    def extract(rotation):
        step_type = rotation.step_type
        if step_type in ("Max", "Min"):
            # New data: each row is tagged Max or Min explicitly.
            if step_type != max_min:
                return None
            return rotation.r3_plastic
        if rotation.max_r3_plastic is not None or rotation.min_r3_plastic is not None:
            return rotation.max_r3_plastic if max_min == "Max" else rotation.min_r3_plastic
        # No step_type and no max/min fields - include in both Max and Min datasets.
        return rotation.r3_plastic

    records = _query_rotation_records(
        session,
        BeamRotation,
        project_id,
        result_set_id,
        require_category=False,
        filters=(result_set_scope(BeamRotation, result_set_id),),
    )
    data_rows = _build_rows(
        records,
        extract,
        extra_columns=lambda rotation: {
            "UniqueName": rotation.frame_unique_name,
            "Hinge": rotation.hinge,
            "GeneratedHinge": rotation.generated_hinge,
        },
    )
    return _rows_to_dataframe(data_rows)


def build_wall_shear_hinge_displacements_dataset(
    session, project_id: int, result_set_id: int, max_min: str = "Max"
) -> Optional[pd.DataFrame]:
    """Wall U2 plastic shear-hinge points for all wall elements, in mm."""
    from database.models import WallShearHinge

    def extract(hinge):
        if max_min == "Max":
            value = hinge.max_displacement
        else:
            value = hinge.min_displacement
        return value if value is not None else hinge.displacement

    records = _query_rotation_records(
        session,
        WallShearHinge,
        project_id,
        result_set_id,
        require_category=True,
    )
    data_rows = _build_rows(
        records,
        extract,
        extra_columns=lambda h: {
            "UniqueName": h.frame_unique_name,
            "Hinge": h.hinge,
            "GeneratedHinge": h.generated_hinge,
            "RelDist": h.rel_dist,
        },
        value_multiplier=1.0,
    )
    return _rows_to_dataframe(data_rows)


def build_brace_axial_hinge_displacements_dataset(
    session, project_id: int, result_set_id: int, max_min: str = "Max"
) -> Optional[pd.DataFrame]:
    """Brace U1 plastic axial-hinge points for all brace elements, in mm."""
    from database.models import BraceAxialHinge

    def extract(hinge):
        if max_min == "Max":
            value = hinge.max_displacement
        else:
            value = hinge.min_displacement
        return value if value is not None else hinge.displacement

    records = _query_rotation_records(
        session,
        BraceAxialHinge,
        project_id,
        result_set_id,
        require_category=True,
    )
    data_rows = _build_rows(
        records,
        extract,
        extra_columns=lambda h: {
            "UniqueName": h.frame_unique_name,
            "Hinge": h.hinge,
            "GeneratedHinge": h.generated_hinge,
            "RelDist": h.rel_dist,
        },
        value_multiplier=1.0,
    )
    return _rows_to_dataframe(data_rows)

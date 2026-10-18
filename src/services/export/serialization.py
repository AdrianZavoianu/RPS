"""Serialization helpers for export/import metadata payloads.

These functions intentionally query whole tables without project filters:
every project lives in its own SQLite database (see services.project_service),
so a project-scoped session can never see another project's rows. Do not call
them on the catalog database session.
"""

from __future__ import annotations

from typing import Any, Sequence


def _serialize_story_results(
    session,
    model,
    value_columns: Sequence,
    *,
    element: bool = False,
    category: bool = True,
    direct_result_set: bool = False,
) -> list[dict[str, Any]]:
    """Query a story-based result model with its naming joins and emit row dicts.

    Join shapes:
    - default: Story + LoadCase + ResultCategory + ResultSet
    - category=False: Story + LoadCase only
    - direct_result_set=True (with category=False): ResultSet joined via the
      model's own result_set_id instead of through ResultCategory
    - element=True additionally joins Element for element-level results
    """
    from database.models import Element, LoadCase, ResultCategory, ResultSet, Story

    columns = [
        Story.name.label("story_name"),
        LoadCase.name.label("load_case_name"),
    ]
    if category or direct_result_set:
        columns.append(ResultSet.name.label("result_set_name"))
    if category:
        columns.append(ResultCategory.category_name.label("result_category_name"))
    if element:
        columns.append(Element.name.label("element_name"))
    columns.extend(value_columns)

    query = session.query(*columns)
    if element:
        query = query.join(Element, model.element_id == Element.id)
    query = query.join(Story, model.story_id == Story.id)
    query = query.join(LoadCase, model.load_case_id == LoadCase.id)
    if category:
        query = query.join(ResultCategory, model.result_category_id == ResultCategory.id).join(
            ResultSet, ResultCategory.result_set_id == ResultSet.id
        )
    elif direct_result_set:
        query = query.join(ResultSet, model.result_set_id == ResultSet.id)

    return [dict(r._mapping) for r in query.all()]


def serialize_story_drifts(session) -> list[dict[str, Any]]:
    from database.models import StoryDrift

    return _serialize_story_results(
        session,
        StoryDrift,
        [
            StoryDrift.direction,
            StoryDrift.drift,
            StoryDrift.max_drift,
            StoryDrift.min_drift,
            StoryDrift.story_sort_order,
        ],
        category=False,
    )


def serialize_story_accelerations(session) -> list[dict[str, Any]]:
    from database.models import StoryAcceleration

    return _serialize_story_results(
        session,
        StoryAcceleration,
        [
            StoryAcceleration.direction,
            StoryAcceleration.acceleration,
            StoryAcceleration.max_acceleration,
            StoryAcceleration.min_acceleration,
            StoryAcceleration.story_sort_order,
        ],
    )


def serialize_story_forces(session) -> list[dict[str, Any]]:
    from database.models import StoryForce

    return _serialize_story_results(
        session,
        StoryForce,
        [
            StoryForce.direction,
            StoryForce.location,
            StoryForce.force,
            StoryForce.max_force,
            StoryForce.min_force,
            StoryForce.story_sort_order,
        ],
    )


def serialize_story_displacements(session) -> list[dict[str, Any]]:
    from database.models import StoryDisplacement

    return _serialize_story_results(
        session,
        StoryDisplacement,
        [
            StoryDisplacement.direction,
            StoryDisplacement.displacement,
            StoryDisplacement.max_displacement,
            StoryDisplacement.min_displacement,
            StoryDisplacement.story_sort_order,
        ],
    )


def serialize_absolute_maxmin_drifts(session) -> list[dict[str, Any]]:
    from database.models import AbsoluteMaxMinDrift

    return _serialize_story_results(
        session,
        AbsoluteMaxMinDrift,
        [
            AbsoluteMaxMinDrift.direction,
            AbsoluteMaxMinDrift.absolute_max_drift,
            AbsoluteMaxMinDrift.sign,
            AbsoluteMaxMinDrift.original_max,
            AbsoluteMaxMinDrift.original_min,
        ],
        category=False,
        direct_result_set=True,
    )


def serialize_quad_rotations(session) -> list[dict[str, Any]]:
    from database.models import QuadRotation

    return _serialize_story_results(
        session,
        QuadRotation,
        [
            QuadRotation.direction,
            QuadRotation.rotation,
            QuadRotation.max_rotation,
            QuadRotation.min_rotation,
            QuadRotation.story_sort_order,
        ],
        element=True,
    )


def serialize_wall_shears(session) -> list[dict[str, Any]]:
    from database.models import WallShear

    return _serialize_story_results(
        session,
        WallShear,
        [
            WallShear.direction,
            WallShear.location,
            WallShear.force,
            WallShear.max_force,
            WallShear.min_force,
            WallShear.story_sort_order,
        ],
        element=True,
    )


def serialize_global_cache(session) -> list[dict[str, Any]]:
    from database.models import GlobalResultsCache, ResultSet, Story

    entries = (
        session.query(
            GlobalResultsCache,
            ResultSet.name.label("result_set_name"),
            Story.name.label("story_name"),
        )
        .join(ResultSet, GlobalResultsCache.result_set_id == ResultSet.id)
        .join(Story, GlobalResultsCache.story_id == Story.id)
        .all()
    )

    return [
        {
            "result_set_name": result_set_name,
            "story_name": story_name,
            "result_type": cache_entry.result_type,
            "story_sort_order": cache_entry.story_sort_order,
            "results_matrix": cache_entry.results_matrix,
        }
        for cache_entry, result_set_name, story_name in entries
    ]


def serialize_element_cache(session) -> list[dict[str, Any]]:
    from database.models import ElementResultsCache, ResultSet, Story, Element

    entries = (
        session.query(
            ElementResultsCache,
            ResultSet.name.label("result_set_name"),
            Story.name.label("story_name"),
            Element.name.label("element_name"),
        )
        .join(ResultSet, ElementResultsCache.result_set_id == ResultSet.id)
        .join(Story, ElementResultsCache.story_id == Story.id)
        .join(Element, ElementResultsCache.element_id == Element.id)
        .all()
    )

    return [
        {
            "result_set_name": result_set_name,
            "story_name": story_name,
            "element_name": element_name,
            "result_type": cache_entry.result_type,
            "story_sort_order": cache_entry.story_sort_order,
            "results_matrix": cache_entry.results_matrix,
        }
        for cache_entry, result_set_name, story_name, element_name in entries
    ]


def serialize_joint_cache(session) -> list[dict[str, Any]]:
    """Serialize every joint-cache family, including reactions and story joints."""
    from database.models import JointResultsCache, ResultSet

    entries = (
        session.query(
            JointResultsCache,
            ResultSet.name.label("result_set_name"),
        )
        .join(ResultSet, JointResultsCache.result_set_id == ResultSet.id)
        .all()
    )

    return [
        {
            "result_set_name": result_set_name,
            "result_type": cache_entry.result_type,
            "shell_object": cache_entry.shell_object,
            "unique_name": cache_entry.unique_name,
            "results_matrix": cache_entry.results_matrix,
        }
        for cache_entry, result_set_name in entries
    ]

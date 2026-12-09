"""The beam rotation export table: one row per source hinge row, one column per load case.

Format: Story | Frame/Wall | Unique Name | Step Type | Hinge | Generated Hinge | Rel Dist |
<load cases> | Avg | Max | Min (the summary only for NLTHA). Every source row is kept,
including both Max/Min step types and both Rel Dist ends, in story order and then source order;
load cases appear in import order, as in the other exported tables.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd
from sqlalchemy import or_
from sqlalchemy.orm import Session

from database.models import (
    BeamRotation,
    Element,
    LoadCase,
    PushoverCase,
    ResultCategory,
    ResultSet,
    Story,
)
from services.result_service.rotation_builder import result_set_scope

META_COLUMNS = [
    "Story",
    "Frame/Wall",
    "Unique Name",
    "Step Type",
    "Hinge",
    "Generated Hinge",
    "Rel Dist",
]


def beam_rotations_export_frame(
    session: Session, result_set_id: int, is_pushover: bool = False
) -> Optional[pd.DataFrame]:
    """The result set's beam rotation export table, or None when it has no beam rotations."""
    if not is_pushover:
        result_set = session.query(ResultSet).filter(ResultSet.id == result_set_id).first()
        is_pushover = bool(result_set and result_set.analysis_type == "Pushover")

    query = (
        session.query(BeamRotation, Element, Story, LoadCase)
        .join(Element, BeamRotation.element_id == Element.id)
        .join(Story, BeamRotation.story_id == Story.id)
        .join(LoadCase, BeamRotation.load_case_id == LoadCase.id)
        .outerjoin(ResultCategory, BeamRotation.result_category_id == ResultCategory.id)
    )
    unscoped_or_own = or_(
        ResultCategory.result_set_id == result_set_id, ResultCategory.result_set_id.is_(None)
    )
    if is_pushover:
        case_names = [
            name
            for (name,) in session.query(PushoverCase.name).filter(
                PushoverCase.result_set_id == result_set_id
            )
        ]
        if case_names:
            query = query.filter(
                or_(ResultCategory.result_set_id == result_set_id, LoadCase.name.in_(case_names))
            )
        else:
            query = query.filter(unscoped_or_own)
    else:
        has_categories = (
            session.query(ResultCategory.id)
            .filter(ResultCategory.result_set_id == result_set_id)
            .first()
            is not None
        )
        query = query.filter(
            ResultCategory.result_set_id == result_set_id if has_categories else unscoped_or_own
        )
    results = (
        query.filter(result_set_scope(BeamRotation, result_set_id))
        .order_by(BeamRotation.story_sort_order, BeamRotation.id)
        .all()
    )
    if not results:
        return None

    load_cases = list(dict.fromkeys(lc.name for _, _, _, lc in results))
    rows = {}
    for rotation, element, story, load_case in results:
        step_type = rotation.step_type or ""
        key = (
            element.id,
            story.id,
            rotation.frame_unique_name or "",
            rotation.hinge or "",
            rotation.generated_hinge or "",
            rotation.rel_dist,
            step_type,
        )
        row = rows.setdefault(
            key,
            {
                "Story": story.name,
                "Frame/Wall": element.name,
                "Unique Name": rotation.frame_unique_name or "",
                "Step Type": step_type,
                "Hinge": rotation.hinge or "",
                "Generated Hinge": rotation.generated_hinge or "",
                "Rel Dist": rotation.rel_dist,
            },
        )
        row[load_case.name] = rotation.r3_plastic

    frame = pd.DataFrame(list(rows.values()))
    case_columns = [name for name in load_cases if name in frame.columns]
    frame = frame[META_COLUMNS + case_columns]
    if case_columns and not is_pushover:
        frame["Avg"] = frame[case_columns].mean(axis=1)
        frame["Max"] = frame[case_columns].max(axis=1)
        frame["Min"] = frame[case_columns].min(axis=1)
    return frame

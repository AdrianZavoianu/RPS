from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional, Tuple, Type

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from database.models import (
    BeamRotation,
    BraceAxial,
    BraceAxialHinge,
    ColumnAxial,
    ColumnRotation,
    ColumnShear,
    LoadCase,
    QuadRotation,
    ResultCategory,
    Story,
    WallShear,
    WallShearHinge,
)


def result_set_scope(model, result_set_id: int, legacy=None) -> ColumnElement[bool]:
    """Rows of `model` in this result set; unscoped rows only while the set has none.

    Pushover rows imported before they carried a category have none; they stay visible until
    their result set is re-imported (owner decision, plan R9). `legacy` further narrows which
    unscoped rows qualify. The query must outer-join ResultCategory on the row's category.
    """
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


@dataclass(frozen=True)
class ElementResultModelInfo:
    """Metadata for querying element-level result models."""

    model: Type[Any]
    max_attr: str
    min_attr: str
    direction_attr: Optional[str]
    multiplier: float


class ElementResultQueryRepository:
    """Encapsulates ORM queries for element max/min datasets."""

    _MODEL_REGISTRY: Dict[str, ElementResultModelInfo] = {
        "WallShears": ElementResultModelInfo(
            model=WallShear,
            max_attr="max_force",
            min_attr="min_force",
            direction_attr="direction",
            multiplier=1.0,
        ),
        "WallShearHinges": ElementResultModelInfo(
            model=WallShearHinge,
            max_attr="max_displacement",
            min_attr="min_displacement",
            direction_attr=None,
            multiplier=1.0,
        ),
        "BraceAxialHinges": ElementResultModelInfo(
            model=BraceAxialHinge,
            max_attr="max_displacement",
            min_attr="min_displacement",
            direction_attr=None,
            multiplier=1.0,
        ),
        "ColumnShears": ElementResultModelInfo(
            model=ColumnShear,
            max_attr="max_force",
            min_attr="min_force",
            direction_attr="direction",
            multiplier=1.0,
        ),
        "ColumnAxials": ElementResultModelInfo(
            model=ColumnAxial,
            max_attr="max_axial",
            min_attr="min_axial",
            direction_attr=None,
            multiplier=1.0,
        ),
        "BraceAxials": ElementResultModelInfo(
            model=BraceAxial,
            max_attr="max_axial",
            min_attr="min_axial",
            direction_attr=None,
            multiplier=1.0,
        ),
        "ColumnRotations": ElementResultModelInfo(
            model=ColumnRotation,
            max_attr="max_rotation",
            min_attr="min_rotation",
            direction_attr="direction",
            multiplier=100.0,  # Display as percentage
        ),
        "BeamRotations": ElementResultModelInfo(
            model=BeamRotation,
            max_attr="max_r3_plastic",
            min_attr="min_r3_plastic",
            direction_attr=None,
            multiplier=100.0,  # Display as percentage
        ),
        "QuadRotations": ElementResultModelInfo(
            model=QuadRotation,
            max_attr="max_rotation",
            min_attr="min_rotation",
            direction_attr=None,
            multiplier=100.0,  # Display as percentage
        ),
    }

    def __init__(self, session: Session) -> None:
        self.session = session

    def fetch_records(
        self,
        base_result_type: str,
        project_id: int,
        element_id: int,
        result_set_id: Optional[int] = None,
    ) -> Optional[Tuple[Iterable[Tuple[Any, LoadCase, Story]], ElementResultModelInfo]]:
        model_info = self._MODEL_REGISTRY.get(base_result_type)
        if not model_info:
            return None

        query = (
            self.session.query(model_info.model, LoadCase, Story)
            .join(LoadCase, model_info.model.load_case_id == LoadCase.id)
            .join(Story, model_info.model.story_id == Story.id)
            .outerjoin(ResultCategory, model_info.model.result_category_id == ResultCategory.id)
            .filter(
                Story.project_id == project_id,
                model_info.model.element_id == element_id,
            )
        )

        if result_set_id is not None:
            query = query.filter(result_set_scope(model_info.model, result_set_id))
        records = query.all()
        return records, model_info

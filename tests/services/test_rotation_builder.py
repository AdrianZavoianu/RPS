"""Tests for all-element rotation dataset builders."""

from types import SimpleNamespace

import pytest

from database.models import (
    BeamRotation,
    ColumnRotation,
    Element,
    ElementResultsCache,
    LoadCase,
    QuadRotation,
    ResultCategory,
    Story,
)
from services.result_service.rotation_builder import (
    build_beam_rotations_dataset,
    build_column_rotations_dataset,
    build_quad_rotations_dataset,
)


@pytest.fixture
def rotation_env(db_session, sample_project, sample_result_set):
    base = Story(project_id=sample_project.id, name="Base", sort_order=0)
    roof = Story(project_id=sample_project.id, name="Roof", sort_order=5)
    element = Element(
        project_id=sample_project.id, element_type="Wall", name="P1", unique_name="P1"
    )
    load_case = LoadCase(project_id=sample_project.id, name="Push_X+")
    category = ResultCategory(
        result_set_id=sample_result_set.id,
        category_name="Envelopes",
        category_type="Elements",
    )
    db_session.add_all([base, roof, element, load_case, category])
    db_session.commit()
    return SimpleNamespace(
        project=sample_project,
        result_set=sample_result_set,
        base=base,
        roof=roof,
        element=element,
        load_case=load_case,
        category=category,
    )


def test_quad_rotations_convert_to_percent_and_sort_by_story_order(
    db_session, rotation_env
):
    env = rotation_env
    db_session.add_all(
        [
            QuadRotation(
                element_id=env.element.id,
                story_id=env.roof.id,
                load_case_id=env.load_case.id,
                result_category_id=env.category.id,
                rotation=0.004,
                max_rotation=0.004,
                min_rotation=-0.001,
            ),
            QuadRotation(
                element_id=env.element.id,
                story_id=env.base.id,
                load_case_id=env.load_case.id,
                result_category_id=env.category.id,
                rotation=0.002,
                max_rotation=0.002,
                min_rotation=-0.0005,
            ),
        ]
    )
    db_session.commit()

    df = build_quad_rotations_dataset(
        db_session, env.project.id, env.result_set.id, "Max"
    )

    assert list(df["StoryOrder"]) == [0, 5]
    assert list(df["Story"]) == ["Base", "Roof"]
    assert df["Rotation"].tolist() == pytest.approx([0.2, 0.4])
    assert list(df["LoadCase"]) == ["Push_X+", "Push_X+"]


def test_quad_rotations_fall_back_to_element_results_cache(db_session, rotation_env):
    env = rotation_env
    db_session.add(
        ElementResultsCache(
            project_id=env.project.id,
            result_set_id=env.result_set.id,
            result_type="QuadRotations",
            element_id=env.element.id,
            story_id=env.base.id,
            results_matrix={"Push_X+": 0.002},
            story_sort_order=3,
        )
    )
    db_session.commit()

    df = build_quad_rotations_dataset(
        db_session, env.project.id, env.result_set.id, "Max"
    )

    assert len(df) == 1
    assert df.loc[0, "Rotation"] == pytest.approx(0.2)
    assert df.loc[0, "StoryOrder"] == 3
    assert df.loc[0, "LoadCase"] == "Push_X+"


def test_column_rotations_envelope_direction_and_pushover_rows(
    db_session, rotation_env
):
    env = rotation_env
    db_session.add_all(
        [
            # NLTHA envelope row: max/min fields drive the Max/Min datasets.
            ColumnRotation(
                element_id=env.element.id,
                story_id=env.base.id,
                load_case_id=env.load_case.id,
                direction="R2",
                rotation=0.001,
                max_rotation=0.003,
                min_rotation=-0.002,
            ),
            # Pushover-style row: only `rotation`, appears in both datasets.
            ColumnRotation(
                element_id=env.element.id,
                story_id=env.base.id,
                load_case_id=env.load_case.id,
                direction="R3",
                rotation=0.001,
            ),
        ]
    )
    db_session.commit()

    max_df = build_column_rotations_dataset(
        db_session, env.project.id, env.result_set.id, "Max"
    )
    min_df = build_column_rotations_dataset(
        db_session, env.project.id, env.result_set.id, "Min"
    )

    max_by_dir = dict(zip(max_df["Direction"], max_df["Rotation"]))
    assert max_by_dir["R2"] == pytest.approx(0.3)
    assert max_by_dir["R3"] == pytest.approx(0.1)
    min_by_dir = dict(zip(min_df["Direction"], min_df["Rotation"]))
    assert min_by_dir["R2"] == pytest.approx(-0.2)
    assert min_by_dir["R3"] == pytest.approx(0.1)


def test_beam_rotations_honour_step_type(db_session, rotation_env):
    env = rotation_env
    db_session.add_all(
        [
            BeamRotation(
                element_id=env.element.id,
                story_id=env.base.id,
                load_case_id=env.load_case.id,
                step_type="Max",
                r3_plastic=0.004,
            ),
            BeamRotation(
                element_id=env.element.id,
                story_id=env.base.id,
                load_case_id=env.load_case.id,
                step_type="Min",
                r3_plastic=-0.003,
            ),
        ]
    )
    db_session.commit()

    max_df = build_beam_rotations_dataset(
        db_session, env.project.id, env.result_set.id, "Max"
    )
    min_df = build_beam_rotations_dataset(
        db_session, env.project.id, env.result_set.id, "Min"
    )

    assert max_df["Rotation"].tolist() == pytest.approx([0.4])
    assert min_df["Rotation"].tolist() == pytest.approx([-0.3])


def test_builders_return_none_when_no_rows(db_session, rotation_env):
    env = rotation_env

    args = (db_session, env.project.id, env.result_set.id)
    assert build_quad_rotations_dataset(*args) is None
    assert build_column_rotations_dataset(*args) is None
    assert build_beam_rotations_dataset(*args) is None

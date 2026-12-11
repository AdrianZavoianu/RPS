"""Result set summary: governing value, location and load case of every cached result type.

Built through ResultDataService on small cache fixtures whose governing values are known.
"""

from __future__ import annotations

import re

import pytest

from database.models import (
    Element,
    ElementResultsCache,
    GlobalResultsCache,
    JointResultsCache,
    ResultSet,
)
from database.repositories import (
    CacheRepository,
    ElementCacheRepository,
    ElementRepository,
    JointCacheRepository,
    LoadCaseRepository,
    StoryRepository,
)
from services.result_service import ResultDataService
from services.result_service.summary_builder import SummaryError


@pytest.fixture
def cache(db_session, sample_project, sample_stories):
    """Adds cache rows: ``cache(model, result_set, result_type, matrix, story=..., **keys)``."""
    stories = {story.name: story for story in sample_stories}

    def add(model, result_set, result_type, matrix, story=None, **keys):
        if story is not None:
            keys.update(story_id=stories[story].id, story_sort_order=stories[story].sort_order)
        db_session.add(
            model(
                project_id=sample_project.id,
                result_set_id=result_set.id,
                result_type=result_type,
                results_matrix=matrix,
                **keys,
            )
        )
        db_session.commit()

    return add


@pytest.fixture
def elements(db_session, sample_project):
    created = {
        name: Element(project_id=sample_project.id, name=name, element_type=element_type)
        for name, element_type in (("C1", "Column"), ("C2", "Column"), ("B1", "Beam"))
    }
    db_session.add_all(created.values())
    db_session.commit()
    return created


@pytest.fixture
def pushover_set(db_session, sample_project):
    result_set = ResultSet(project_id=sample_project.id, name="PUSH", analysis_type="Pushover")
    db_session.add(result_set)
    db_session.commit()
    return result_set


def _service(db_session, project):
    return ResultDataService(
        project_id=project.id,
        cache_repo=CacheRepository(db_session),
        story_repo=StoryRepository(db_session),
        load_case_repo=LoadCaseRepository(db_session),
        element_cache_repo=ElementCacheRepository(db_session),
        element_repo=ElementRepository(db_session),
        joint_cache_repo=JointCacheRepository(db_session),
        session=db_session,
    )


def _rows(summary):
    return [
        (
            row.label,
            pytest.approx(row.value),
            row.location,
            row.load_case,
            None if row.mean is None else pytest.approx(row.mean),
            row.load_case_count,
            row.decimal_places,
        )
        for row in summary.rows
    ]


def test_nltha_summary_rows(db_session, sample_project, sample_result_set, elements, cache):
    des = sample_result_set
    # Stored drifts are ratios, shown in % (x100); X and Y share the global cache rows
    drifts = {
        "Level 1": {"TH01_X": 0.010, "TH02_X": 0.025, "TH01_Y": 0.012, "TH02_Y": 0.008},
        "Level 2": {"TH01_X": 0.020, "TH02_X": 0.015, "TH01_Y": 0.030, "TH02_Y": 0.005},
    }
    for story, matrix in drifts.items():
        cache(GlobalResultsCache, des, "Drifts", matrix, story=story)
    # Forces stored for X only: the Y row has no value and is not listed
    cache(GlobalResultsCache, des, "Forces", {"TH01_VX": 1200.0, "TH02_VX": 950.0}, story="Ground")

    c1, c2, b1 = elements["C1"].id, elements["C2"].id, elements["B1"].id
    axials = {
        "ColumnAxials_Min": [
            (c1, "Level 1", {"TH01": -500, "TH02": -800}),
            (c2, "Level 2", {"TH01": -900, "TH02": -100}),
        ],
        "ColumnAxials_Max": [
            (c1, "Level 1", {"TH01": 300, "TH02": -50}),
            (c2, "Level 2", {"TH01": 120, "TH02": 410}),
        ],
    }
    for result_type, entries in axials.items():
        for element_id, story, matrix in entries:
            cache(ElementResultsCache, des, result_type, matrix, story=story, element_id=element_id)
    # Mixed signs: the negative value has the larger magnitude and governs with its sign
    cache(
        ElementResultsCache,
        des,
        "BeamRotations_R3Plastic",
        {"TH01": 0.004, "TH02": -0.006},
        story="Level 1",
        element_id=b1,
    )

    reactions = {
        "JointReactions_Max": {
            ("Base-1", "10"): {"TH01": 1200, "TH02": 1500},
            ("Base-2", "20"): {"TH01": 1700, "TH02": 900},
        },
        "JointReactions_Min": {
            ("Base-1", "10"): {"TH01": -300, "TH02": -50},
            ("Base-2", "20"): {"TH01": -20, "TH02": -400},
        },
    }
    for result_type, joints in reactions.items():
        for (shell_object, unique_name), matrix in joints.items():
            cache(
                JointResultsCache,
                des,
                result_type,
                matrix,
                shell_object=shell_object,
                unique_name=unique_name,
            )
    for label, unique_name, matrix in (
        ("12", "34", {"TH01": 1.1, "TH02": -1.9}),
        ("13", "35", {"TH01": 0.7}),
    ):
        cache(
            JointResultsCache,
            des,
            "JointDrifts_X",
            matrix,
            shell_object=f"Level 1 - {label}",
            unique_name=unique_name,
        )

    summary = _service(db_session, sample_project).get_result_set_summary(des.id, False)

    # Tree order: global, then elements (columns before beams), then joints
    assert _rows(summary) == [
        ("Story Drifts [%] - X Direction", 2.5, "Level 1", "TH02", 1.75, 2, 2),
        ("Story Drifts [%] - Y Direction", 3.0, "Level 2", "TH01", 1.75, 2, 2),
        ("Story Forces [kN] - X Direction", 1200.0, "Ground", "TH01", 1075.0, 2, 0),
        ("Min Axial Force [kN]", -900.0, "C2, Level 2", "TH01", -500.0, 2, 0),
        ("Max Axial Force [kN]", 410.0, "C2, Level 2", "TH02", 265.0, 2, 0),
        ("Beam Rotations [%]", -0.6, "B1, Level 1", "TH02", -0.1, 2, 2),
        (
            "Joint Reactions - Compression (Max FZ) [kN]",
            1700.0,
            "Base-2 (Unique Name 20)",
            "TH01",
            1300.0,
            2,
            0,
        ),
        (
            "Joint Reactions - Tension (Min FZ) [kN]",
            -400.0,
            "Base-2 (Unique Name 20)",
            "TH02",
            -210.0,
            2,
            0,
        ),
        ("Joint Drifts - X [%]", -1.9, "12 (Unique Name 34), Level 1", "TH02", -0.4, 2, 3),
    ]


def test_pushover_summary_has_no_mean(db_session, sample_project, pushover_set, elements, cache):
    push = pushover_set
    cache(
        GlobalResultsCache, push, "Drifts", {"Push X+_X": 0.01, "Push Y+_Y": 0.02}, story="Level 1"
    )
    cache(
        GlobalResultsCache, push, "Drifts", {"Push X+_X": 0.03, "Push Y+_Y": 0.01}, story="Level 2"
    )
    # Pushover beam rotations are cached without the NLTHA "_R3Plastic" suffix
    cache(
        ElementResultsCache,
        push,
        "BeamRotations",
        {"Push X+": 0.002, "Push Y+": -0.003},
        story="Level 1",
        element_id=elements["B1"].id,
    )

    summary = _service(db_session, sample_project).get_result_set_summary(push.id, True)

    assert summary.is_pushover
    # Each direction's drifts come from the one push case that loads it
    assert _rows(summary) == [
        ("Story Drifts [%] - X Direction", 3.0, "Level 2", "Push X+", None, 1, 2),
        ("Story Drifts [%] - Y Direction", 2.0, "Level 1", "Push Y+", None, 1, 2),
        ("Beam Rotations [%]", -0.3, "B1, Level 1", "Push Y+", None, 2, 2),
    ]


def test_summary_of_a_set_without_results_is_empty(db_session, sample_project, sample_result_set):
    summary = _service(db_session, sample_project).get_result_set_summary(
        sample_result_set.id, False
    )

    assert summary.rows == ()


def test_summary_scoped_to_its_result_set(
    db_session, sample_project, sample_result_set, pushover_set, cache
):
    cache(GlobalResultsCache, pushover_set, "Drifts", {"Push X+_X": 0.05}, story="Level 1")
    cache(GlobalResultsCache, sample_result_set, "Drifts", {"TH01_X": 0.01}, story="Level 1")

    summary = _service(db_session, sample_project).get_result_set_summary(
        sample_result_set.id, False
    )

    assert _rows(summary) == [("Story Drifts [%] - X Direction", 1.0, "Level 1", "TH01", 1.0, 1, 2)]


@pytest.mark.parametrize(
    "model,result_type,matrix,keys,message",
    [
        (
            ElementResultsCache,
            "BeamRotations_R3Plastic",
            {"TH01": "not a number"},
            {"story": "Level 1"},
            "Could not summarise Beam Rotations [%]",
        ),
        (
            JointResultsCache,
            "JointPressures_Max",
            {"TH01": 1.0},
            {"shell_object": "F1", "unique_name": "1"},
            "No summary definition for cached result types: joint 'JointPressures_Max'",
        ),
    ],
    ids=["unreadable-values", "unknown-type"],
)
def test_summary_fails_naming_the_type(
    db_session,
    sample_project,
    sample_result_set,
    elements,
    cache,
    model,
    result_type,
    matrix,
    keys,
    message,
):
    if model is ElementResultsCache:
        keys = {**keys, "element_id": elements["B1"].id}
    cache(GlobalResultsCache, sample_result_set, "Drifts", {"TH01_X": 0.01}, story="Level 1")
    cache(model, sample_result_set, result_type, matrix, **keys)

    with pytest.raises(SummaryError, match=re.escape(message)):
        _service(db_session, sample_project).get_result_set_summary(sample_result_set.id, False)

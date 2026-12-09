"""LoadCaseDataDeleter removes the rows a folder import replaces, and nothing else.

Pinned before R15 derives its table list from the import tasks. Every result table gets rows
for two load cases in result set A and one in result set B; a delete must remove only the
requested load case in the requested result set (category for story and element tables).
"""

from __future__ import annotations

import pytest

from database.models import (
    BeamRotation,
    BraceAxial,
    BraceAxialHinge,
    ColumnAxial,
    ColumnRotation,
    ColumnShear,
    Element,
    JointAcceleration,
    JointDisplacement,
    JointDrift,
    QuadRotation,
    ResultCategory,
    ResultSet,
    SoilPressure,
    StoryAcceleration,
    StoryDisplacement,
    StoryDrift,
    StoryForce,
    VerticalDisplacement,
    WallShear,
    WallShearHinge,
)
from processing.data_deleter import LoadCaseDataDeleter

# (task label, model, values beyond the keys); story and element tables are scoped by category
CATEGORY_TABLES = [
    ("Story Drifts", StoryDrift, {"direction": "X", "drift": 0.01}),
    ("Story Accelerations", StoryAcceleration, {"direction": "X", "acceleration": 0.2}),
    ("Story Forces", StoryForce, {"direction": "X", "force": 100.0}),
    ("Floors Displacements", StoryDisplacement, {"direction": "X", "displacement": 5.0}),
    ("Pier Forces", WallShear, {"direction": "V2", "force": 10.0}),
    ("Column Forces", ColumnShear, {"direction": "V2", "force": 10.0}),
    ("Column Axials", ColumnAxial, {"min_axial": -50.0}),
    ("Brace Axials", BraceAxial, {"min_axial": -50.0}),
    ("Column Rotations", ColumnRotation, {"direction": "R2", "rotation": 0.001}),
    ("Beam Rotations", BeamRotation, {"r3_plastic": 0.002}),
    ("Wall Shear Hinges", WallShearHinge, {"displacement": 1.5}),
    ("Brace Axial Hinges", BraceAxialHinge, {"displacement": 1.5}),
    ("Quad Rotations", QuadRotation, {"rotation": 0.003}),
]
JOINT = {"story": "L1", "label": "J1", "unique_name": "101"}
SET_TABLES = [
    (
        "Soil Pressures",
        SoilPressure,
        {"shell_object": "F1", "unique_name": "1", "min_pressure": -9.0},
    ),
    ("Vertical Displacements", VerticalDisplacement, {**JOINT, "min_displacement": -3.0}),
    (
        "Joint Drifts",
        JointDrift,
        {**JOINT, "max_drift_x": 1.0, "max_drift_y": 1.0, "max_drift": 1.0},
    ),
    ("Joint Accelerations", JointAcceleration, {**JOINT, "max_accel_x": 0.3, "max_accel_y": 0.3}),
    ("Joint Displacements", JointDisplacement, {**JOINT, "max_disp_x": 4.0, "max_disp_y": 4.0}),
]


@pytest.fixture
def seeded(db_session, sample_project, sample_stories, sample_load_cases):
    """Rows (load case 0, set A), (load case 1, set A) and (load case 0, set B) in every table."""
    project_id = sample_project.id
    scopes = []
    for name in ("A", "B"):
        result_set = ResultSet(project_id=project_id, name=name)
        db_session.add(result_set)
        db_session.flush()
        category = ResultCategory(
            result_set_id=result_set.id, category_name="Envelopes", category_type="Global"
        )
        db_session.add(category)
        db_session.flush()
        scopes.append((result_set.id, category.id))
    element = Element(project_id=project_id, element_type="Wall", name="P1")
    db_session.add(element)
    db_session.flush()

    lc0, lc1 = sample_load_cases[0].id, sample_load_cases[1].id
    story_id = sample_stories[0].id
    (set_a, cat_a), (set_b, cat_b) = scopes
    for load_case_id, result_set_id, category_id in (
        (lc0, set_a, cat_a),
        (lc1, set_a, cat_a),
        (lc0, set_b, cat_b),
    ):
        for _, model, values in CATEGORY_TABLES:
            keys = {
                "story_id": story_id,
                "load_case_id": load_case_id,
                "result_category_id": category_id,
            }
            if hasattr(model, "element_id"):
                keys["element_id"] = element.id
            db_session.add(model(**keys, **values))
        for _, model, values in SET_TABLES:
            db_session.add(
                model(
                    project_id=project_id,
                    result_set_id=result_set_id,
                    load_case_id=load_case_id,
                    **values,
                )
            )
    db_session.commit()
    return {
        "project_id": project_id,
        "set_a": set_a,
        "cat_a": cat_a,
        "set_b": set_b,
        "cat_b": cat_b,
        "lc0": lc0,
        "lc1": lc1,
    }


def _remaining(db_session, model, seeded):
    """The (load case, scope) pairs left in a table, scope being the result set name."""
    by_category = {seeded["cat_a"]: "A", seeded["cat_b"]: "B"}
    by_set = {seeded["set_a"]: "A", seeded["set_b"]: "B"}
    names = {seeded["lc0"]: "lc0", seeded["lc1"]: "lc1"}
    pairs = set()
    for row in db_session.query(model).all():
        scope = (
            by_set[row.result_set_id]
            if hasattr(model, "project_id")
            else by_category[row.result_category_id]
        )
        pairs.add((names[row.load_case_id], scope))
    return pairs


ALL_PAIRS = {("lc0", "A"), ("lc1", "A"), ("lc0", "B")}


def _delete(db_session, seeded, load_case_ids, task_labels=None):
    return LoadCaseDataDeleter.delete_load_case_data(
        db_session,
        seeded["project_id"],
        seeded["set_a"],
        seeded["cat_a"],
        load_case_ids,
        task_labels=task_labels,
    )


def test_deletes_one_load_case_in_one_result_set_from_every_table(db_session, seeded):
    stats = _delete(db_session, seeded, [seeded["lc0"]])

    for _, model, _ in CATEGORY_TABLES + SET_TABLES:
        assert _remaining(db_session, model, seeded) == {("lc1", "A"), ("lc0", "B")}, model
    assert stats == {model.__name__: 1 for _, model, _ in CATEGORY_TABLES + SET_TABLES}


def test_task_labels_limit_the_delete_to_their_tables(db_session, seeded):
    stats = _delete(
        db_session, seeded, [seeded["lc0"]], task_labels=["Story Drifts", "Soil Pressures"]
    )

    assert stats == {"StoryDrift": 1, "SoilPressure": 1}
    for label, model, _ in CATEGORY_TABLES + SET_TABLES:
        expected = (
            {("lc1", "A"), ("lc0", "B")}
            if label in ("Story Drifts", "Soil Pressures")
            else ALL_PAIRS
        )
        assert _remaining(db_session, model, seeded) == expected, label


def test_no_load_cases_deletes_nothing(db_session, seeded):
    assert _delete(db_session, seeded, []) == {}
    for _, model, _ in CATEGORY_TABLES + SET_TABLES:
        assert _remaining(db_session, model, seeded) == ALL_PAIRS


def test_the_caller_owns_the_transaction(db_session, seeded):
    _delete(db_session, seeded, [seeded["lc0"], seeded["lc1"]])
    db_session.rollback()

    for _, model, _ in CATEGORY_TABLES + SET_TABLES:
        assert _remaining(db_session, model, seeded) == ALL_PAIRS

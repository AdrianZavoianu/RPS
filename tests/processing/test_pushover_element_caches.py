"""The pushover element importers' display caches, built from seeded rows (plan R16).

Wall shears, quad rotations, column shears, column rotations and brace axials each turn their
result set's rows of this run's load cases into one cache row per element and story. Rows of
another result set, of another load case and of a non-brace element must stay out, and the
other set's cache must survive the rebuild.
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from database.base import Base
from database.models import (
    BraceAxial,
    ColumnRotation,
    ColumnShear,
    Element,
    ElementResultsCache,
    LoadCase,
    Project,
    QuadRotation,
    ResultSet,
    Story,
    WallShear,
)
from processing.pushover.pushover_base_importer import pushover_category_id
from processing.pushover.pushover_brace_importer import PushoverBraceImporter
from processing.pushover.pushover_column_importer import PushoverColumnImporter
from processing.pushover.pushover_column_shear_importer import PushoverColumnShearImporter
from processing.pushover.pushover_wall_importer import PushoverWallImporter


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    project = Project(name="P")
    session.add(project)
    session.flush()
    sets = {name: ResultSet(project_id=project.id, name=name) for name in ("A", "B")}
    session.add_all(sets.values())
    stories = [Story(project_id=project.id, name=name, sort_order=i) for i, name in enumerate("12")]
    cases = {
        name: LoadCase(project_id=project.id, name=name) for name in ("Push X", "Push Y", "Other")
    }
    elements = {
        name: Element(project_id=project.id, name=name, element_type=kind)
        for name, kind in (
            ("W1", "Wall"),
            ("Q1", "Quad"),
            ("C1", "Column"),
            ("B1", "Brace"),
            ("Beam1", "Beam"),
        )
    }
    session.add_all([*stories, *cases.values(), *elements.values()])
    session.flush()
    categories = {
        name: pushover_category_id(session, result_set.id, "Elements")
        for name, result_set in sets.items()
    }

    def rows(model, element, extra, **fields_by_case):
        """One row per (story, load case) in each set; set B's values are scaled by 1000."""
        for set_name, factor in (("A", 1.0), ("B", 1000.0)):
            for story in stories:
                for case_name, (field, value) in fields_by_case.items():
                    session.add(
                        model(
                            element_id=elements[element].id,
                            story_id=story.id,
                            load_case_id=cases[case_name].id,
                            result_category_id=categories[set_name],
                            story_sort_order=10 + story.sort_order,
                            **{
                                **extra,
                                field: value * factor * (story.sort_order + 1),
                            },
                        )
                    )

    for direction, base in (("V2", 1.0), ("V3", 2.0)):
        for model, element in ((WallShear, "W1"), (ColumnShear, "C1")):
            rows(
                model,
                element,
                {"direction": direction},
                **{
                    "Push X": ("force", base),
                    "Push Y": ("force", base + 0.5),
                    "Other": ("force", 99.0),
                },
            )
    for direction, base in (("R2", 0.01), ("R3", 0.02)):
        rows(
            ColumnRotation,
            "C1",
            {"direction": direction},
            **{"Push X": ("rotation", base), "Other": ("rotation", 9.0)},
        )
    rows(QuadRotation, "Q1", {}, **{"Push X": ("rotation", 0.003), "Push Y": ("rotation", 0.004)})
    for element in ("B1", "Beam1"):
        rows(
            BraceAxial,
            element,
            {"max_axial": 5.0},
            **{"Push X": ("min_axial", -3.0), "Push Y": ("min_axial", -4.0)},
        )
    # Push Y's brace max is missing in set A: the Max cache must skip it, not store None
    session.query(BraceAxial).filter(
        BraceAxial.load_case_id == cases["Push Y"].id,
        BraceAxial.result_category_id == categories["A"],
    ).update({"max_axial": None})
    for set_name in ("A", "B"):
        session.add(
            ElementResultsCache(
                project_id=project.id,
                result_set_id=sets[set_name].id,
                element_id=elements["W1"].id,
                story_id=stories[0].id,
                result_type="WallShears_V2",
                results_matrix={"stale": 1.0},
            )
        )
    session.flush()
    yield session, project.id, sets, cases
    session.close()
    engine.dispose()


def _build(importer_class, session, project_id, result_set, cases):
    importer = importer_class(project_id, session, result_set.id, "unused.xlsx", [], [])
    importer.load_cases_cache = {name: cases[name] for name in ("Push X", "Push Y")}
    importer._build_cache()
    session.flush()


def _cache(session, result_set):
    rows = (
        session.query(ElementResultsCache, Element.name, Story.name)
        .join(Element, ElementResultsCache.element_id == Element.id)
        .join(Story, ElementResultsCache.story_id == Story.id)
        .filter(ElementResultsCache.result_set_id == result_set.id)
        .all()
    )
    return sorted(
        (row.result_type, element, story, row.story_sort_order, row.results_matrix)
        for row, element, story in rows
    )


def test_wall_cache(db):
    session, project_id, sets, cases = db
    _build(PushoverWallImporter, session, project_id, sets["A"], cases)

    assert _cache(session, sets["A"]) == [
        ("QuadRotations", "Q1", "1", 10, {"Push X": 0.003, "Push Y": 0.004}),
        ("QuadRotations", "Q1", "2", 11, {"Push X": 0.006, "Push Y": 0.008}),
        ("WallShears_V2", "W1", "1", 10, {"Push X": 1.0, "Push Y": 1.5}),
        ("WallShears_V2", "W1", "2", 11, {"Push X": 2.0, "Push Y": 3.0}),
        ("WallShears_V3", "W1", "1", 10, {"Push X": 2.0, "Push Y": 2.5}),
        ("WallShears_V3", "W1", "2", 11, {"Push X": 4.0, "Push Y": 5.0}),
    ]
    assert _cache(session, sets["B"]) == [("WallShears_V2", "W1", "1", None, {"stale": 1.0})]


def test_column_shear_cache(db):
    session, project_id, sets, cases = db
    _build(PushoverColumnShearImporter, session, project_id, sets["A"], cases)

    assert [row for row in _cache(session, sets["A"]) if row[0].startswith("ColumnShears")] == [
        ("ColumnShears_V2", "C1", "1", 10, {"Push X": 1.0, "Push Y": 1.5}),
        ("ColumnShears_V2", "C1", "2", 11, {"Push X": 2.0, "Push Y": 3.0}),
        ("ColumnShears_V3", "C1", "1", 10, {"Push X": 2.0, "Push Y": 2.5}),
        ("ColumnShears_V3", "C1", "2", 11, {"Push X": 4.0, "Push Y": 5.0}),
    ]


def test_column_rotation_cache(db):
    session, project_id, sets, cases = db
    _build(PushoverColumnImporter, session, project_id, sets["A"], cases)

    assert [row for row in _cache(session, sets["A"]) if row[0].startswith("ColumnRot")] == [
        ("ColumnRotations_R2", "C1", "1", 10, {"Push X": 0.01}),
        ("ColumnRotations_R2", "C1", "2", 11, {"Push X": 0.02}),
        ("ColumnRotations_R3", "C1", "1", 10, {"Push X": 0.02}),
        ("ColumnRotations_R3", "C1", "2", 11, {"Push X": 0.04}),
    ]


def test_brace_cache(db):
    session, project_id, sets, cases = db
    _build(PushoverBraceImporter, session, project_id, sets["A"], cases)

    assert [row for row in _cache(session, sets["A"]) if row[0].startswith("Brace")] == [
        ("BraceAxials_Max", "B1", "1", 10, {"Push X": 5.0}),
        ("BraceAxials_Max", "B1", "2", 11, {"Push X": 5.0}),
        ("BraceAxials_Min", "B1", "1", 10, {"Push X": -3.0, "Push Y": -4.0}),
        ("BraceAxials_Min", "B1", "2", 11, {"Push X": -6.0, "Push Y": -8.0}),
    ]

"""Element caches hold the envelope when several records share one host and load case.

A pier carries many quads per story, a beam has a hinge at each end with a Max and a Min
step row, and a column may carry several stations; each cache cell is still one value per
(element, story, load case), so the duplicates must reduce to the envelope rather than to
whichever record was read last.
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import database.models as models
from database.base import Base
from processing.cache_builder import CacheBuilder


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def scope(session):
    project = models.Project(name="P1")
    session.add(project)
    session.flush()
    result_set = models.ResultSet(project_id=project.id, name="DES", analysis_type="NLTHA")
    session.add(result_set)
    session.flush()
    category = models.ResultCategory(
        result_set_id=result_set.id, category_name="Envelopes", category_type="Global"
    )
    story = models.Story(project_id=project.id, name="L1", sort_order=0)
    load_case = models.LoadCase(project_id=project.id, name="LC1", case_type="Time History")
    session.add_all([category, story, load_case])
    session.flush()
    return {
        "project": project,
        "result_set": result_set,
        "category": category,
        "story": story,
        "load_case": load_case,
    }


def _element(session, scope, element_type, name):
    element = models.Element(
        project_id=scope["project"].id, element_type=element_type, unique_name=name, name=name
    )
    session.add(element)
    session.flush()
    return element


def _keys(scope, element):
    return {
        "element_id": element.id,
        "story_id": scope["story"].id,
        "load_case_id": scope["load_case"].id,
        "result_category_id": scope["category"].id,
        "story_sort_order": 0,
    }


def _build(session, scope):
    session.commit()
    CacheBuilder(
        session=session,
        project_id=scope["project"].id,
        result_set_id=scope["result_set"].id,
        result_category_id=scope["category"].id,
    ).generate_all()


def _cached(session, result_type):
    entries = session.query(models.ElementResultsCache).filter_by(result_type=result_type).all()
    assert len(entries) == 1
    return entries[0].results_matrix


def test_quad_cache_keeps_the_pier_envelope_over_its_quads(session, scope):
    pier = _element(session, scope, "Quad", "P1")
    # Q2 is read last; its smaller rotation must not replace Q1's.
    for quad, value in (("Q1", 0.004), ("Q2", 0.001)):
        session.add(
            models.QuadRotation(
                **_keys(scope, pier),
                quad_name=quad,
                direction="Pier",
                rotation=value,
                max_rotation=value,
                min_rotation=-value / 2,
            )
        )

    _build(session, scope)

    assert _cached(session, "QuadRotations_Pier")["LC1"] == pytest.approx(0.004)


def test_beam_cache_keeps_the_max_envelope_over_hinges_and_step_rows(session, scope):
    beam = _element(session, scope, "Beam", "B1")
    rows = (
        ("Max", "B1H1", 0.0, 0.002),
        ("Max", "B1H2", 1.0, 0.003),
        ("Min", "B1H1", 0.0, -0.004),
        ("Min", "B1H2", 1.0, -0.001),
    )
    for step, hinge, rel_dist, value in rows:
        session.add(
            models.BeamRotation(
                **_keys(scope, beam),
                step_type=step,
                hinge="SB1",
                generated_hinge=hinge,
                rel_dist=rel_dist,
                r3_plastic=value,
            )
        )

    _build(session, scope)

    assert _cached(session, "BeamRotations_R3Plastic")["LC1"] == pytest.approx(0.003)


def test_axial_caches_keep_min_of_min_and_max_of_max(session, scope):
    column = _element(session, scope, "Column", "C1")
    # The second station has the weaker value on both sides.
    for location, min_axial, max_axial in (("Bottom", -1500.0, 800.0), ("Top", -900.0, 200.0)):
        session.add(
            models.ColumnAxial(
                **_keys(scope, column),
                location=location,
                min_axial=min_axial,
                max_axial=max_axial,
            )
        )

    _build(session, scope)

    assert _cached(session, "ColumnAxials_Min")["LC1"] == pytest.approx(-1500.0)
    assert _cached(session, "ColumnAxials_Max")["LC1"] == pytest.approx(800.0)

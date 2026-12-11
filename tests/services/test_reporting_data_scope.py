"""Report element data uses the result-set scope the views and exports apply (plan R10).

Rows without a category (pushover imports before R9) count only while the result set has no
scoped rows of that type; before this fix the report's pushover path always added them, for
rotations and for the generic element path (column shears, wall shears, axials, ...).
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import sessionmaker

from database.models import (
    BeamRotation,
    ColumnRotation,
    ColumnShear,
    Element,
    LoadCase,
    ResultCategory,
    ResultSet,
    Story,
)
from services.reporting_data import ReportingDataService


@pytest.fixture
def env(db_session, in_memory_engine, sample_project):
    story = Story(project_id=sample_project.id, name="L1", sort_order=0)
    beam = Element(project_id=sample_project.id, element_type="Beam", name="B1", unique_name="B1")
    column = Element(
        project_id=sample_project.id, element_type="Column", name="C1", unique_name="C1"
    )
    case = LoadCase(project_id=sample_project.id, name="Push Modal X")
    scoped_set = ResultSet(project_id=sample_project.id, name="PUSH-A", analysis_type="Pushover")
    empty_set = ResultSet(project_id=sample_project.id, name="PUSH-B", analysis_type="Pushover")
    db_session.add_all([story, beam, column, case, scoped_set, empty_set])
    db_session.flush()
    category = ResultCategory(
        result_set_id=scoped_set.id, category_name="Pushover", category_type="Elements"
    )
    db_session.add(category)
    db_session.flush()

    common = dict(story_id=story.id, load_case_id=case.id)
    db_session.add_all(
        [
            BeamRotation(
                element_id=beam.id, result_category_id=category.id, r3_plastic=0.01, **common
            ),
            BeamRotation(element_id=beam.id, result_category_id=None, r3_plastic=0.99, **common),
            ColumnRotation(
                element_id=column.id,
                result_category_id=category.id,
                direction="R2",
                rotation=0.02,
                **common,
            ),
            ColumnRotation(
                element_id=column.id,
                result_category_id=None,
                direction="R2",
                rotation=0.88,
                **common,
            ),
        ]
    )
    db_session.commit()
    service = ReportingDataService(sessionmaker(bind=in_memory_engine))
    return sample_project.id, scoped_set.id, empty_set.id, service


def _plotted(data, key="plot_data_max"):
    return sorted(round(value, 6) for _, _, value in data[key])


def test_beam_report_excludes_unscoped_rows_when_the_set_has_its_own(env):
    project_id, scoped_set_id, _, service = env

    data = service.get_beam_rotation_data(project_id, scoped_set_id, "Pushover")

    assert _plotted(data) == [1.0]


def test_beam_report_keeps_unscoped_rows_for_a_set_without_scoped_rows(env):
    project_id, _, empty_set_id, service = env

    data = service.get_beam_rotation_data(project_id, empty_set_id, "Pushover")

    assert _plotted(data) == [99.0]


def test_column_report_excludes_unscoped_rows_when_the_set_has_its_own(env):
    project_id, scoped_set_id, _, service = env

    data = service.get_column_rotation_data(project_id, scoped_set_id, "Pushover")

    assert _plotted(data) == [2.0]


@pytest.fixture
def shear_env(env, db_session):
    """Column shears of PUSH-A plus one unscoped row, as the generic element path reads them."""
    project_id, scoped_set_id, empty_set_id, service = env
    column = db_session.query(Element).filter_by(name="C1").one()
    category = db_session.query(ResultCategory).filter_by(result_set_id=scoped_set_id).one()
    story = db_session.query(Story).filter_by(name="L1").one()
    case = db_session.query(LoadCase).filter_by(name="Push Modal X").one()
    common = dict(element_id=column.id, story_id=story.id, load_case_id=case.id, direction="V2")
    db_session.add_all(
        [
            ColumnShear(result_category_id=category.id, force=120.0, **common),
            ColumnShear(result_category_id=None, force=990.0, **common),
        ]
    )
    db_session.commit()
    return project_id, scoped_set_id, empty_set_id, service


def test_generic_element_report_excludes_unscoped_rows_when_the_set_has_its_own(shear_env):
    project_id, scoped_set_id, _, service = shear_env

    data = service.get_column_shear_data(project_id, scoped_set_id, "Pushover")

    assert _plotted(data) == [120.0]


def test_generic_element_report_keeps_unscoped_rows_for_a_set_without_scoped_rows(shear_env):
    project_id, _, empty_set_id, service = shear_env

    data = service.get_column_shear_data(project_id, empty_set_id, "Pushover")

    assert _plotted(data) == [990.0]

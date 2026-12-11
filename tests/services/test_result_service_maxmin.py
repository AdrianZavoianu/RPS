import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
import database.models as models
from database.repositories import (
    CacheRepository,
    StoryRepository,
    LoadCaseRepository,
    ElementRepository,
)
from services.result_service import ResultDataService


def _setup_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_element_maxmin_preserves_signs_for_column_axials():
    session = _setup_session()

    project = models.Project(name="P1")
    session.add(project)
    session.commit()

    result_set = models.ResultSet(project_id=project.id, name="DES", analysis_type="NLTHA")
    session.add(result_set)
    session.commit()

    story = models.Story(project_id=project.id, name="S1", sort_order=1)
    session.add(story)
    session.commit()

    lc1 = models.LoadCase(project_id=project.id, name="LC1")
    session.add(lc1)
    session.commit()

    element = models.Element(
        project_id=project.id, element_type="Column", unique_name="C1", name="C1"
    )
    session.add(element)
    session.commit()

    session.add(
        models.ColumnAxial(
            element_id=element.id,
            story_id=story.id,
            load_case_id=lc1.id,
            result_category_id=None,
            min_axial=-1500.0,
            max_axial=800.0,
            story_sort_order=1,
        )
    )
    session.commit()

    cache_repo = CacheRepository(session)
    story_repo = StoryRepository(session)
    load_case_repo = LoadCaseRepository(session)
    element_repo = ElementRepository(session)

    rds = ResultDataService(
        project_id=project.id,
        cache_repo=cache_repo,
        story_repo=story_repo,
        load_case_repo=load_case_repo,
        abs_maxmin_repo=None,
        element_cache_repo=None,
        element_repo=element_repo,
        joint_cache_repo=None,
        session=session,
    )

    dataset = rds.get_element_maxmin_dataset(
        element_id=element.id,
        result_set_id=result_set.id,
        base_result_type="ColumnAxials",
    )

    assert dataset is not None
    row = dataset.data.iloc[0]
    # Signs should be preserved (no absolute value conversion)
    assert row["Max_LC1"] == 800.0
    assert row["Min_LC1"] == -1500.0

    # Display name should omit direction suffix
    assert "Direction" not in dataset.meta.display_name

    session.close()


def _service(session, project_id):
    return ResultDataService(
        project_id=project_id,
        cache_repo=CacheRepository(session),
        story_repo=StoryRepository(session),
        load_case_repo=LoadCaseRepository(session),
        abs_maxmin_repo=None,
        element_cache_repo=None,
        element_repo=ElementRepository(session),
        joint_cache_repo=None,
        session=session,
    )


def _scope(session):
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
    session.add_all([category, story])
    session.flush()
    return project, result_set, category, story


def test_element_maxmin_takes_the_envelope_over_a_piers_quads():
    session = _setup_session()
    project, result_set, category, story = _scope(session)
    load_case = models.LoadCase(project_id=project.id, name="LC1")
    pier = models.Element(project_id=project.id, element_type="Quad", unique_name="P1", name="P1")
    session.add_all([load_case, pier])
    session.flush()
    # Q2 is read last and is weaker on both sides than Q1.
    for quad, max_rotation, min_rotation in (("Q1", 0.004, -0.003), ("Q2", 0.001, -0.001)):
        session.add(
            models.QuadRotation(
                element_id=pier.id,
                story_id=story.id,
                load_case_id=load_case.id,
                result_category_id=category.id,
                quad_name=quad,
                direction="Pier",
                rotation=max_rotation,
                max_rotation=max_rotation,
                min_rotation=min_rotation,
                story_sort_order=0,
            )
        )
    session.commit()

    dataset = _service(session, project.id).get_element_maxmin_dataset(
        element_id=pier.id, result_set_id=result_set.id, base_result_type="QuadRotations"
    )

    row = dataset.data.iloc[0]
    # Rotations display as % (x100)
    assert row["Max_LC1"] == pytest.approx(0.4)
    assert row["Min_LC1"] == pytest.approx(-0.3)
    session.close()


def test_brace_axial_table_summarises_each_envelope_separately():
    session = _setup_session()
    project, result_set, category, story = _scope(session)
    brace = models.Element(project_id=project.id, element_type="Brace", unique_name="D1", name="D1")
    lc1 = models.LoadCase(project_id=project.id, name="LC1")
    lc2 = models.LoadCase(project_id=project.id, name="LC2")
    session.add_all([brace, lc1, lc2])
    session.flush()
    for load_case, min_axial, max_axial in ((lc1, -500.0, 300.0), (lc2, -300.0, 100.0)):
        session.add(
            models.BraceAxial(
                element_id=brace.id,
                story_id=story.id,
                load_case_id=load_case.id,
                result_category_id=category.id,
                min_axial=min_axial,
                max_axial=max_axial,
                story_sort_order=0,
            )
        )
    session.commit()

    df = _service(session, project.id).get_brace_axials_table_dataset(result_set.id)

    assert list(df.columns) == [
        "Story",
        "Brace",
        "LC1_Min",
        "LC1_Max",
        "LC2_Min",
        "LC2_Max",
        "Avg Max",
        "Avg Min",
        "Max",
        "Min",
    ]
    row = df.iloc[0]
    # Tension (Max) and compression (Min) envelopes are never averaged together.
    assert row["Avg Max"] == pytest.approx(200.0)
    assert row["Avg Min"] == pytest.approx(-400.0)
    assert row["Max"] == pytest.approx(300.0)
    assert row["Min"] == pytest.approx(-500.0)
    session.close()

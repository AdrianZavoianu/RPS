import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
from database.repositories.element_results import ElementResultQueryRepository
from database import models


def test_fetch_records_filters_by_result_set_id():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()

    try:
        project = models.Project(name="Tower")
        session.add(project)
        session.flush()

        rs_des = models.ResultSet(project_id=project.id, name="DES")
        rs_mce = models.ResultSet(project_id=project.id, name="MCE")
        session.add_all([rs_des, rs_mce])
        session.flush()

        cat_des = models.ResultCategory(
            result_set_id=rs_des.id, category_name="Envelopes", category_type="Elements"
        )
        cat_mce = models.ResultCategory(
            result_set_id=rs_mce.id, category_name="Envelopes", category_type="Elements"
        )
        session.add_all([cat_des, cat_mce])
        session.flush()

        story = models.Story(project_id=project.id, name="L1", sort_order=1)
        session.add(story)
        session.flush()

        lc_des = models.LoadCase(project_id=project.id, name="TH01")
        lc_mce = models.LoadCase(project_id=project.id, name="TH02")
        session.add_all([lc_des, lc_mce])
        session.flush()

        element = models.Element(
            project_id=project.id, element_type="Beam", name="B1", unique_name="B1"
        )
        session.add(element)
        session.flush()

        # DES record
        session.add(
            models.BeamRotation(
                element_id=element.id,
                story_id=story.id,
                load_case_id=lc_des.id,
                result_category_id=cat_des.id,
                r3_plastic=0.01,
                max_r3_plastic=0.02,
                min_r3_plastic=-0.01,
            )
        )
        # MCE record
        session.add(
            models.BeamRotation(
                element_id=element.id,
                story_id=story.id,
                load_case_id=lc_mce.id,
                result_category_id=cat_mce.id,
                r3_plastic=0.03,
                max_r3_plastic=0.04,
                min_r3_plastic=-0.02,
            )
        )
        session.commit()

        repo = ElementResultQueryRepository(session)

        filtered_records, model_info = repo.fetch_records(
            base_result_type="BeamRotations",
            project_id=project.id,
            element_id=element.id,
            result_set_id=rs_des.id,
        )

        assert model_info.model is models.BeamRotation
        assert len(filtered_records) == 1
        record, load_case, _story = filtered_records[0]
        assert load_case.id == lc_des.id
        assert record.result_category_id == cat_des.id
    finally:
        session.close()


@pytest.fixture
def two_sets_and_a_legacy_row():
    """An NLTHA set with its own column rotation, and a pushover set whose row has no category.

    The pushover row stands for one imported before pushover element rows carried a category
    (59-boulcott, 7-bryce-st-hamilton); values are distinct so a mixed-in row is visible.
    """
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    project = models.Project(name="Tower")
    session.add(project)
    session.flush()
    des = models.ResultSet(project_id=project.id, name="DES", analysis_type="NLTHA")
    push = models.ResultSet(project_id=project.id, name="PUSH", analysis_type="Pushover")
    story = models.Story(project_id=project.id, name="L1", sort_order=1)
    element = models.Element(
        project_id=project.id, element_type="Column", name="C1", unique_name="C1"
    )
    th01 = models.LoadCase(project_id=project.id, name="TH01")
    push_x = models.LoadCase(project_id=project.id, name="Push X")
    session.add_all([des, push, story, element, th01, push_x])
    session.flush()
    des_elements = models.ResultCategory(
        result_set_id=des.id, category_name="Envelopes", category_type="Elements"
    )
    session.add(des_elements)
    session.flush()
    for load_case, category_id, value in ((th01, des_elements.id, 0.01), (push_x, None, 0.5)):
        session.add(
            models.ColumnRotation(
                element_id=element.id,
                story_id=story.id,
                load_case_id=load_case.id,
                result_category_id=category_id,
                direction="R2",
                rotation=value,
                max_rotation=value,
                min_rotation=-value,
            )
        )
    session.commit()
    try:
        yield session, project.id, element.id, {"DES": des.id, "PUSH": push.id}
    finally:
        session.close()


@pytest.mark.parametrize(
    "result_set, expected",
    [
        ("DES", [("TH01", 0.01)]),  # has its own rows: the uncategorised row is not its
        ("PUSH", [("Push X", 0.5)]),  # has none: its legacy row stays visible (plan R9)
    ],
)
def test_fetch_records_keeps_uncategorised_rows_out_of_other_sets(
    two_sets_and_a_legacy_row, result_set, expected
):
    session, project_id, element_id, set_ids = two_sets_and_a_legacy_row

    records, _ = ElementResultQueryRepository(session).fetch_records(
        base_result_type="ColumnRotations",
        project_id=project_id,
        element_id=element_id,
        result_set_id=set_ids[result_set],
    )

    assert [(load_case.name, record.max_rotation) for record, load_case, _ in records] == expected

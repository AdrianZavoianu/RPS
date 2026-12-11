"""Regression tests for wall-only shear hinges from Hinge States."""

from unittest.mock import MagicMock

import pandas as pd

from database.models import (
    BeamRotation,
    Element,
    ElementResultsCache,
    LoadCase,
    ResultCategory,
    Story,
    WallShearHinge,
)
from database.repositories import (
    CacheRepository,
    ElementCacheRepository,
    ElementRepository,
    LoadCaseRepository,
    StoryRepository,
)
from processing.cache_builder import CacheBuilder
from processing.element_importer import ElementImporter
from processing.excel_parser import ExcelParser
from processing.result_processor import ResultProcessor
from services.result_service import ResultDataService
from services.result_service.rotation_builder import (
    build_wall_shear_hinge_displacements_dataset,
)


def _hinge_rows() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Story": ["L01", "L01", "L01", "L01"],
            "Frame/Wall": ["W12", "W12", "B19", "B19"],
            "Unique Name": ["1201", "1201", "1901", "1901"],
            "Output Case": ["TH01", "TH01", "TH01", "TH01"],
            "Step Type": ["Max", "Min", "Max", "Min"],
            "Hinge": ["H1", "H1", "H2", "H2"],
            "Generated Hinge": ["Auto1", "Auto1", "Auto2", "Auto2"],
            "Rel Dist": [0.5, 0.5, 1.0, 1.0],
            "U2 Plastic": [3.25, -4.5, 99.0, -99.0],
            "R3 Plastic": [0.0, 0.0, 0.012, -0.011],
        }
    )


def test_wall_and_beam_hinge_parsers_are_isolated():
    parser = ExcelParser.__new__(ExcelParser)
    parser.read_fields = MagicMock(
        side_effect=lambda sheet, fields, numeric=(): _hinge_rows()[fields]
    )

    wall_df, _, _, walls = parser.get_wall_shear_hinge_states()
    beam_df, _, _, beams = parser.get_hinge_states()

    assert walls == ["W12"]
    assert set(wall_df["Frame/Wall"]) == {"W12"}
    assert beams == ["B19"]
    assert set(beam_df["Frame/Wall"]) == {"B19"}


def test_wall_shear_hinge_processor_builds_signed_envelope():
    wall_rows = _hinge_rows().query("`Frame/Wall` == 'W12'")

    result = ResultProcessor.process_wall_shear_hinge_displacements(
        wall_rows,
        load_cases=["TH01"],
        stories=["L01"],
        walls=["W12"],
    )

    assert len(result) == 1
    row = result.iloc[0]
    assert row["Wall"] == "W12"
    assert row["MaxDisplacement"] == 3.25
    assert row["MinDisplacement"] == -4.5
    assert row["Displacement"] == 4.5


def test_wall_shear_hinge_import_and_all_displacements_dataset(
    db_session, sample_project, sample_result_set
):
    category = ResultCategory(
        result_set_id=sample_result_set.id,
        category_name="Envelopes",
        category_type="Elements",
    )
    db_session.add(category)
    db_session.commit()

    parser = MagicMock()
    wall_rows = _hinge_rows().query("`Frame/Wall` == 'W12'").copy()
    parser.get_wall_shear_hinge_states.return_value = (
        wall_rows,
        ["TH01"],
        ["L01"],
        ["W12"],
    )

    importer = ElementImporter(
        session=db_session,
        parser=parser,
        project_id=sample_project.id,
        result_category_id=category.id,
    )
    stats = importer.import_wall_shear_hinges()

    assert stats["wall_shear_hinges"] == 1
    assert db_session.query(WallShearHinge).count() == 1
    assert db_session.query(BeamRotation).count() == 0

    max_df = build_wall_shear_hinge_displacements_dataset(
        db_session, sample_project.id, sample_result_set.id, "Max"
    )
    min_df = build_wall_shear_hinge_displacements_dataset(
        db_session, sample_project.id, sample_result_set.id, "Min"
    )

    assert max_df is not None
    assert min_df is not None
    assert max_df.iloc[0]["Element"] == "W12"
    assert max_df.iloc[0]["UniqueName"] == "1201"
    assert max_df.iloc[0]["Rotation"] == 3.25
    assert min_df.iloc[0]["Rotation"] == -4.5

    CacheBuilder(
        session=db_session,
        project_id=sample_project.id,
        result_set_id=sample_result_set.id,
        result_category_id=category.id,
    ).generate_all()
    wall = db_session.query(Element).filter_by(unique_name="W12").one()
    cache = (
        db_session.query(ElementResultsCache)
        .filter_by(
            project_id=sample_project.id,
            result_set_id=sample_result_set.id,
            element_id=wall.id,
            result_type="WallShearHinges_Displacement",
        )
        .one()
    )
    assert cache.results_matrix == {"TH01": 4.5}

    service = ResultDataService(
        project_id=sample_project.id,
        cache_repo=CacheRepository(db_session),
        story_repo=StoryRepository(db_session),
        load_case_repo=LoadCaseRepository(db_session),
        element_cache_repo=ElementCacheRepository(db_session),
        element_repo=ElementRepository(db_session),
        session=db_session,
    )
    profile = service.get_element_dataset(
        wall.id,
        "WallShearHinges",
        "Displacement",
        sample_result_set.id,
    )
    maxmin = service.get_element_maxmin_dataset(
        wall.id,
        sample_result_set.id,
        "WallShearHinges",
    )

    assert profile is not None
    assert profile.config.unit == "mm"
    assert profile.data.iloc[0]["TH01"] == 4.5
    assert maxmin is not None
    assert maxmin.data.iloc[0]["Max_TH01"] == 3.25
    assert maxmin.data.iloc[0]["Min_TH01"] == -4.5


def test_wall_shear_hinge_model_remains_wall_specific(
    db_session, sample_project, sample_result_set
):
    """Model relationships do not reuse or mutate BeamRotation rows."""
    story = Story(project_id=sample_project.id, name="L01", sort_order=1)
    load_case = LoadCase(project_id=sample_project.id, name="TH01")
    wall = Element(
        project_id=sample_project.id,
        element_type="Wall",
        name="W12",
        unique_name="W12",
    )
    category = ResultCategory(
        result_set_id=sample_result_set.id,
        category_name="Envelopes",
        category_type="Elements",
    )
    db_session.add_all([story, load_case, wall, category])
    db_session.commit()

    hinge = WallShearHinge(
        element_id=wall.id,
        story_id=story.id,
        load_case_id=load_case.id,
        result_category_id=category.id,
        displacement=2.0,
        max_displacement=2.0,
        min_displacement=-1.0,
    )
    db_session.add(hinge)
    db_session.commit()

    assert wall.wall_shear_hinges == [hinge]
    assert db_session.query(BeamRotation).count() == 0

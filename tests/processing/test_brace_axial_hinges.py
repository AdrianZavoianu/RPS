"""Regression tests for brace-only axial hinges from Hinge States."""

from unittest.mock import MagicMock

import pandas as pd

from database.models import (
    BeamRotation,
    BraceAxial,
    BraceAxialHinge,
    Element,
    ElementResultsCache,
    ResultCategory,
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
    build_brace_axial_hinge_displacements_dataset,
)


def _hinge_rows() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Story": ["L01"] * 6,
            "Frame/Wall": ["D2", "D2", "W12", "W12", "B19", "B19"],
            "Unique Name": ["2201", "2201", "1201", "1201", "1901", "1901"],
            "Output Case": ["TH01"] * 6,
            "Step Type": ["Max", "Min", "Max", "Min", "Max", "Min"],
            "Hinge": ["BRB_2880"] * 2 + ["WH1"] * 2 + ["BH1"] * 2,
            "Generated Hinge": ["D2H1"] * 2 + ["W12H1"] * 2 + ["B19H1"] * 2,
            "Rel Dist": [0.5] * 6,
            "U1 Plastic": [12.5, -14.25, 0.0, 0.0, 0.0, 0.0],
            "U2 Plastic": [0.0, 0.0, 3.25, -4.5, 0.0, 0.0],
            "R3 Plastic": [0.0, 0.0, 0.0, 0.0, 0.012, -0.011],
        }
    )


def test_brace_wall_and_beam_hinge_parsers_are_isolated():
    parser = ExcelParser.__new__(ExcelParser)
    parser.read_fields = MagicMock(
        side_effect=lambda sheet, fields, numeric=(): _hinge_rows()[fields]
    )

    brace_df, _, _, braces = parser.get_brace_axial_hinge_states()
    wall_df, _, _, walls = parser.get_wall_shear_hinge_states()
    beam_df, _, _, beams = parser.get_hinge_states()

    assert braces == ["D2"]
    assert set(brace_df["Frame/Wall"]) == {"D2"}
    assert walls == ["W12"]
    assert set(wall_df["Frame/Wall"]) == {"W12"}
    assert beams == ["B19"]
    assert set(beam_df["Frame/Wall"]) == {"B19"}


def test_brace_axial_hinge_processor_builds_signed_u1_envelope():
    brace_rows = _hinge_rows().query("`Frame/Wall` == 'D2'")

    result = ResultProcessor.process_brace_axial_hinge_displacements(
        brace_rows,
        load_cases=["TH01"],
        stories=["L01"],
        braces=["D2"],
    )

    assert len(result) == 1
    row = result.iloc[0]
    assert row["Brace"] == "D2"
    assert row["MaxDisplacement"] == 12.5
    assert row["MinDisplacement"] == -14.25
    assert row["Displacement"] == 14.25


def test_brace_axial_hinge_import_cache_and_result_datasets(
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
    brace_rows = _hinge_rows().query("`Frame/Wall` == 'D2'").copy()
    parser.get_brace_axial_hinge_states.return_value = (
        brace_rows,
        ["TH01"],
        ["L01"],
        ["D2"],
    )

    importer = ElementImporter(
        session=db_session,
        parser=parser,
        project_id=sample_project.id,
        result_category_id=category.id,
    )
    stats = importer.import_brace_axial_hinges()

    assert stats == {"brace_axial_hinges": 1, "braces": 1}
    assert db_session.query(BraceAxialHinge).count() == 1
    assert db_session.query(BraceAxial).count() == 0
    assert db_session.query(WallShearHinge).count() == 0
    assert db_session.query(BeamRotation).count() == 0

    max_df = build_brace_axial_hinge_displacements_dataset(
        db_session, sample_project.id, sample_result_set.id, "Max"
    )
    min_df = build_brace_axial_hinge_displacements_dataset(
        db_session, sample_project.id, sample_result_set.id, "Min"
    )
    assert max_df is not None
    assert min_df is not None
    assert max_df.iloc[0]["Element"] == "D2"
    assert max_df.iloc[0]["UniqueName"] == "2201"
    assert max_df.iloc[0]["Rotation"] == 12.5
    assert min_df.iloc[0]["Rotation"] == -14.25

    CacheBuilder(
        session=db_session,
        project_id=sample_project.id,
        result_set_id=sample_result_set.id,
        result_category_id=category.id,
    ).generate_all()
    brace = db_session.query(Element).filter_by(unique_name="D2").one()
    cache = (
        db_session.query(ElementResultsCache)
        .filter_by(
            project_id=sample_project.id,
            result_set_id=sample_result_set.id,
            element_id=brace.id,
            result_type="BraceAxialHinges_Displacement",
        )
        .one()
    )
    assert cache.results_matrix == {"TH01": 14.25}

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
        brace.id,
        "BraceAxialHinges",
        "Displacement",
        sample_result_set.id,
    )
    maxmin = service.get_element_maxmin_dataset(
        brace.id,
        sample_result_set.id,
        "BraceAxialHinges",
    )

    assert profile is not None
    assert profile.config.unit == "mm"
    assert profile.data.iloc[0]["TH01"] == 14.25
    assert maxmin is not None
    assert maxmin.data.iloc[0]["Max_TH01"] == 12.5
    assert maxmin.data.iloc[0]["Min_TH01"] == -14.25
    assert brace.brace_axial_hinges == db_session.query(BraceAxialHinge).all()

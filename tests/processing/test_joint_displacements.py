import os

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import database.models as models
from database.base import Base
from database.repositories import (
    CacheRepository,
    JointCacheRepository,
    LoadCaseRepository,
    StoryRepository,
)
from processing.cache_builder import CacheBuilder
from processing.excel_parser import ExcelParser
from processing.foundation_importer import FoundationImporter
from services.result_service import ResultDataService

SOURCE = os.path.join("test_input", "Typical NLTHA DES", "711Vic_DES180_all.xlsx")


def test_excel_parser_get_joint_displacements():
    if not os.path.exists(SOURCE):
        pytest.skip(f"Test input file not found: {SOURCE}")

    df, load_cases, unique_joints = ExcelParser(SOURCE).get_joint_displacements()

    assert not df.empty
    assert len(load_cases) == 11
    assert set(df.columns) >= {
        "Story",
        "Label",
        "Unique Name",
        "Output Case",
        "Max Disp X",
        "Max Disp Y",
    }
    # One row per joint and load case
    assert len(df) == len(unique_joints) * len(load_cases)

    # Magnitudes in mm - a building peak stays well under a metre
    assert (df["Max Disp X"] >= 0).all()
    assert (df["Max Disp Y"] >= 0).all()
    assert df["Max Disp X"].max() < 1000


def test_joint_and_floor_displacements_read_the_same_sheet_differently():
    """Per-joint rows vs the story-level view used by "Floors Displacements"."""
    if not os.path.exists(SOURCE):
        pytest.skip(f"Test input file not found: {SOURCE}")

    parser = ExcelParser(SOURCE)
    joints, _, unique_joints = parser.get_joint_displacements()
    floors, _, stories = parser.get_floor_displacements()

    assert "Unique Name" in joints.columns
    assert "Unique Name" not in floors.columns
    assert len(unique_joints) > len(stories)


def test_parser_returns_empty_when_sheet_missing(tmp_path):
    path = tmp_path / "no_disp.xlsx"
    pd.DataFrame({"Story": ["L01"]}).to_excel(path, sheet_name="Story Drifts", index=False)

    df, load_cases, joints = ExcelParser(str(path)).get_joint_displacements()

    assert df.empty
    assert load_cases == []
    assert joints == []


class _StubDisplacementParser:
    def get_joint_displacements(self):
        df = pd.DataFrame(
            [
                {
                    "Story": "L07",
                    "Label": "1",
                    "Unique Name": "171",
                    "Output Case": "TH01",
                    "Max Disp X": 218.974,
                    "Max Disp Y": 154.221,
                },
                {
                    "Story": "L07",
                    "Label": "1",
                    "Unique Name": "171",
                    "Output Case": "TH02",
                    "Max Disp X": 156.119,
                    "Max Disp Y": 201.006,
                },
            ]
        )
        return df, ["TH01", "TH02"], ["171"]


def test_importer_and_cache_joint_displacements():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    project = models.Project(name="TestProj")
    session.add(project)
    session.flush()
    result_set = models.ResultSet(project_id=project.id, name="DES")
    session.add(result_set)
    session.flush()
    category = models.ResultCategory(
        result_set_id=result_set.id, category_name="Envelopes", category_type="Global"
    )
    session.add(category)
    session.flush()

    stats = FoundationImporter(
        session=session,
        parser=_StubDisplacementParser(),
        project_id=project.id,
        result_set_id=result_set.id,
    ).import_joint_displacements()

    assert stats["joint_displacements"] == 2
    assert session.query(models.JointDisplacement).count() == 2

    row = next(
        r for r in session.query(models.JointDisplacement).all() if r.load_case.name == "TH01"
    )
    assert row.story == "L07"
    assert row.unique_name == "171"
    assert row.max_disp_x == pytest.approx(218.974)
    assert row.max_disp_y == pytest.approx(154.221)

    builder = CacheBuilder(
        session=session,
        project_id=project.id,
        result_set_id=result_set.id,
        result_category_id=category.id,
    )
    builder._cache_joint_displacements()

    caches = session.query(models.JointResultsCache).all()
    assert {c.result_type for c in caches} == {"JointDisplacements_X", "JointDisplacements_Y"}

    x_cache = next(c for c in caches if c.result_type == "JointDisplacements_X")
    assert x_cache.shell_object == "L07 - 1"
    assert x_cache.results_matrix["TH01"] == pytest.approx(218.974)

    service = ResultDataService(
        project_id=project.id,
        cache_repo=CacheRepository(session),
        story_repo=StoryRepository(session),
        load_case_repo=LoadCaseRepository(session),
        joint_cache_repo=JointCacheRepository(session),
        session=session,
    )

    dataset = service.get_joint_dataset("JointDisplacements_X", result_set.id)
    assert dataset.config.unit == "mm"
    assert dataset.data["Story"].iloc[0] == "L07"
    assert dataset.data["Label"].iloc[0] == "1"
    assert "Story" not in dataset.load_case_columns

    session.close()


def test_data_importer_e2e_joint_displacements():
    if not os.path.exists(SOURCE):
        pytest.skip(f"Test input file not found: {SOURCE}")

    from processing.data_importer import DataImporter

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    stats = DataImporter(
        file_path=SOURCE,
        project_name="E2E_Disp_Proj",
        result_set_name="NLTHA_Set",
        result_types=["Joint Displacements"],
        session_factory=SessionLocal,
    ).import_all()

    assert stats["joint_displacements"] > 0

    session = SessionLocal()
    project = session.query(models.Project).filter_by(name="E2E_Disp_Proj").first()
    result_set = session.query(models.ResultSet).filter_by(name="NLTHA_Set").first()

    caches = (
        session.query(models.JointResultsCache)
        .filter_by(project_id=project.id, result_set_id=result_set.id)
        .all()
    )
    assert {c.result_type for c in caches} == {"JointDisplacements_X", "JointDisplacements_Y"}

    service = ResultDataService(
        project_id=project.id,
        cache_repo=CacheRepository(session),
        story_repo=StoryRepository(session),
        load_case_repo=LoadCaseRepository(session),
        joint_cache_repo=JointCacheRepository(session),
        session=session,
    )

    dataset = service.get_joint_dataset("JointDisplacements_X", result_set.id)
    assert len(dataset.load_case_columns) == 11
    assert len(dataset.data["Story"].unique()) > 1

    peak = dataset.data[dataset.load_case_columns].max().max()
    assert 1.0 < peak < 1000.0  # mm, not metres or a raw ratio

    session.close()

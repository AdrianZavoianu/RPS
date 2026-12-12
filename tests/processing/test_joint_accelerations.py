from pathlib import Path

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

SOURCE = "test_input/DER_FA.xlsx"  # full workbook under RPS_LOCAL_DATA
TRIMMED = Path(__file__).resolve().parents[1] / "resources" / "nltha" / "joint_results_trimmed.xlsx"


def test_trimmed_fixture_joint_accelerations():
    """Two joints x two cases; the larger |Max|/|Min| row is kept, in g to three decimals."""
    df, load_cases, unique_joints = ExcelParser(str(TRIMMED)).get_joint_accelerations()

    assert load_cases == ["TH01", "TH02"]
    assert set(unique_joints) == {"95", "94"}
    assert len(df) == 4
    rows = df.set_index(["Unique Name", "Output Case"])
    top = rows.loc[("95", "TH01")]
    assert (top["Story"], top["Label"]) == ("L10", "16")
    assert top["Max Accel X"] == pytest.approx(round(max(2858.61, 3379.44) / 9810, 3))
    assert top["Max Accel Y"] == pytest.approx(round(max(6919.54, 5921.85) / 9810, 3))
    below = rows.loc[("94", "TH02")]
    assert below["Max Accel X"] == pytest.approx(round(max(3705.26, 2504.85) / 9810, 3))
    assert below["Max Accel Y"] == pytest.approx(round(max(2840.95, 2485.05) / 9810, 3))


def test_excel_parser_get_joint_accelerations(project_workbook):
    parser = ExcelParser(project_workbook(SOURCE))
    df, load_cases, unique_joints = parser.get_joint_accelerations()

    assert not df.empty
    assert len(load_cases) == 11
    assert "TH01" in load_cases
    assert len(unique_joints) == 11
    assert set(df.columns) >= {
        "Story",
        "Label",
        "Unique Name",
        "Output Case",
        "Max Accel X",
        "Max Accel Y",
    }

    # One row per joint and load case
    assert len(df) == len(unique_joints) * len(load_cases)

    # Values are magnitudes converted to g - a building peak stays well under 5 g
    assert (df["Max Accel X"] >= 0).all()
    assert (df["Max Accel Y"] >= 0).all()
    assert df["Max Accel X"].max() < 5.0
    assert df["Max Accel Y"].max() < 5.0


def test_parser_returns_empty_when_sheet_missing(tmp_path):
    """Files without a joint acceleration sheet are skipped, not an error."""
    path = tmp_path / "no_accel.xlsx"
    pd.DataFrame({"Story": ["L01"]}).to_excel(path, sheet_name="Story Drifts", index=False)

    df, load_cases, joints = ExcelParser(str(path)).get_joint_accelerations()

    assert df.empty
    assert load_cases == []
    assert joints == []


class _StubAccelerationParser:
    """Two Max/Min pairs in mm/sec2 for one joint across two load cases."""

    def get_joint_accelerations(self):
        df = pd.DataFrame(
            [
                {
                    "Story": "L10",
                    "Label": "16",
                    "Unique Name": "95",
                    "Output Case": "TH01",
                    "Max Accel X": 0.345,  # 3379.44 / 9810, Min row was the larger
                    "Max Accel Y": 0.705,
                },
                {
                    "Story": "L10",
                    "Label": "16",
                    "Unique Name": "95",
                    "Output Case": "TH02",
                    "Max Accel X": 0.547,
                    "Max Accel Y": 0.415,
                },
            ]
        )
        return df, ["TH01", "TH02"], ["95"]


def _project_with_result_set(session):
    project = models.Project(name="TestProj")
    session.add(project)
    session.flush()

    result_set = models.ResultSet(project_id=project.id, name="DES")
    session.add(result_set)
    session.flush()

    category = models.ResultCategory(
        result_set_id=result_set.id,
        category_name="Envelopes",
        category_type="Global",
    )
    session.add(category)
    session.flush()
    return project, result_set, category


def test_importer_and_cache_joint_accelerations():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    project, result_set, category = _project_with_result_set(session)

    importer = FoundationImporter(
        session=session,
        parser=_StubAccelerationParser(),
        project_id=project.id,
        result_set_id=result_set.id,
    )
    stats = importer.import_joint_accelerations()

    assert stats["joint_accelerations"] == 2
    assert session.query(models.JointAcceleration).count() == 2

    row = next(
        r for r in session.query(models.JointAcceleration).all() if r.load_case.name == "TH01"
    )
    assert row.story == "L10"
    assert row.label == "16"
    assert row.unique_name == "95"
    assert row.max_accel_x == pytest.approx(0.345)
    assert row.max_accel_y == pytest.approx(0.705)

    builder = CacheBuilder(
        session=session,
        project_id=project.id,
        result_set_id=result_set.id,
        result_category_id=category.id,
    )
    builder._cache_joint_accelerations()

    caches = session.query(models.JointResultsCache).all()
    assert {c.result_type for c in caches} == {"JointAccelerations_X", "JointAccelerations_Y"}

    x_cache = next(c for c in caches if c.result_type == "JointAccelerations_X")
    y_cache = next(c for c in caches if c.result_type == "JointAccelerations_Y")

    # Story stays in shell_object so the views can scope to a single level
    assert x_cache.shell_object == "L10 - 16"
    assert x_cache.unique_name == "95"
    assert x_cache.results_matrix["TH01"] == pytest.approx(0.345)
    assert x_cache.results_matrix["TH02"] == pytest.approx(0.547)
    assert y_cache.results_matrix["TH01"] == pytest.approx(0.705)

    service = ResultDataService(
        project_id=project.id,
        cache_repo=CacheRepository(session),
        story_repo=StoryRepository(session),
        load_case_repo=LoadCaseRepository(session),
        joint_cache_repo=JointCacheRepository(session),
        session=session,
    )

    dataset = service.get_joint_dataset("JointAccelerations_X", result_set.id)
    assert dataset is not None
    assert dataset.config.unit == "g"
    assert dataset.config.decimal_places == 3
    assert dataset.data["Story"].iloc[0] == "L10"
    assert dataset.data["Label"].iloc[0] == "16"
    assert dataset.data["Unique Name"].iloc[0] == "95"
    assert "Story" not in dataset.load_case_columns

    session.close()


def test_data_importer_e2e_joint_accelerations(project_workbook):
    source = project_workbook(SOURCE)
    from processing.data_importer import DataImporter

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    stats = DataImporter(
        file_path=source,
        project_name="E2E_Accel_Proj",
        result_set_name="NLTHA_Set",
        result_types=["Joint Accelerations"],
        session_factory=SessionLocal,
    ).import_all()

    assert stats["joint_accelerations"] == 121

    session = SessionLocal()
    project = session.query(models.Project).filter_by(name="E2E_Accel_Proj").first()
    result_set = session.query(models.ResultSet).filter_by(name="NLTHA_Set").first()

    caches = (
        session.query(models.JointResultsCache)
        .filter_by(project_id=project.id, result_set_id=result_set.id)
        .all()
    )
    assert {c.result_type for c in caches} == {"JointAccelerations_X", "JointAccelerations_Y"}

    service = ResultDataService(
        project_id=project.id,
        cache_repo=CacheRepository(session),
        story_repo=StoryRepository(session),
        load_case_repo=LoadCaseRepository(session),
        joint_cache_repo=JointCacheRepository(session),
        session=session,
    )

    dataset = service.get_joint_dataset("JointAccelerations_X", result_set.id)
    assert len(dataset.data) == 11
    assert len(dataset.load_case_columns) == 11
    assert len(dataset.data["Story"].unique()) == 11

    # Accelerations land in g, not the mm/sec2 the sheet carries
    peak = dataset.data[dataset.load_case_columns].max().max()
    assert 0.1 < peak < 2.0

    session.close()

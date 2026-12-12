from pathlib import Path
import pytest
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
import database.models as models
from database.repositories import (
    CacheRepository,
    JointCacheRepository,
    StoryRepository,
    LoadCaseRepository,
)
from processing.excel_parser import ExcelParser
from processing.foundation_importer import FoundationImporter
from processing.cache_builder import CacheBuilder
from services.result_service import ResultDataService

SOURCE = "test_input/Joints Drifts/40QD_STR_Joint Drifts.xlsx"  # full workbook under RPS_LOCAL_DATA
TRIMMED = Path(__file__).resolve().parents[1] / "resources" / "nltha" / "joint_results_trimmed.xlsx"


def test_trimmed_fixture_joint_drifts():
    """Two joints x two cases; each drift keeps the larger of the Max and Min step rows."""
    df, load_cases, unique_joints = ExcelParser(str(TRIMMED)).get_joint_drifts()

    assert load_cases == ["TH01", "TH02"]
    assert set(unique_joints) == {"1292", "1518"}
    assert len(df) == 4
    rows = df.set_index(["Unique Name", "Output Case"])
    first = rows.loc[("1292", "TH01")]
    assert (first["Story"], first["Label"]) == ("L07", "1")
    assert first["Max Drift X"] == pytest.approx(max(0.014327, 0.010274))
    assert first["Max Drift Y"] == pytest.approx(max(0.01671, 0.019554))
    assert first["Max Drift"] == pytest.approx(0.019554)
    last = rows.loc[("1518", "TH02")]
    assert last["Max Drift X"] == pytest.approx(max(0.005757, 0.011207))
    assert last["Max Drift Y"] == pytest.approx(max(0.014878, 0.01667))
    assert last["Max Drift"] == pytest.approx(0.01667)


def test_excel_parser_get_joint_drifts(project_workbook):
    parser = ExcelParser(project_workbook(SOURCE))
    df, load_cases, unique_joints = parser.get_joint_drifts()

    assert not df.empty
    assert len(load_cases) == 11
    assert "TH01" in load_cases
    assert len(unique_joints) == 575
    assert "1" in unique_joints
    assert "Story" in df.columns
    assert "Label" in df.columns
    assert "Unique Name" in df.columns
    assert "Max Drift X" in df.columns
    assert "Max Drift Y" in df.columns
    assert "Max Drift" in df.columns

    # Verify calculation: Max Drift = max(Max Drift X, Max Drift Y)
    for _, row in df.head(50).iterrows():
        assert row["Max Drift"] == max(row["Max Drift X"], row["Max Drift Y"])
        assert row["Max Drift X"] >= 0.0
        assert row["Max Drift Y"] >= 0.0


def test_foundation_importer_and_cache_joint_drifts():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()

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

    class StubDriftParser:
        def get_joint_drifts(self):
            df = pd.DataFrame(
                [
                    {
                        "Story": "L07",
                        "Label": "1",
                        "Unique Name": "1292",
                        "Output Case": "TH01",
                        "Max Drift X": 0.014327,
                        "Max Drift Y": 0.016710,
                        "Max Drift": 0.016710,
                        "Disp X": 354.35,
                        "Disp Y": 398.57,
                    },
                    {
                        "Story": "L07",
                        "Label": "1",
                        "Unique Name": "1292",
                        "Output Case": "TH02",
                        "Max Drift X": 0.005456,
                        "Max Drift Y": 0.015657,
                        "Max Drift": 0.015657,
                        "Disp X": 142.08,
                        "Disp Y": 393.31,
                    },
                ]
            )
            return df, ["TH01", "TH02"], ["1292"]

    importer = FoundationImporter(
        session=session,
        parser=StubDriftParser(),
        project_id=project.id,
        result_set_id=result_set.id,
    )

    stats = importer.import_joint_drifts()
    assert stats["joint_drifts"] == 2
    assert session.query(models.JointDrift).count() == 2

    # Check database rows
    drifts = session.query(models.JointDrift).all()
    assert len(drifts) == 2
    drift_th01 = next(d for d in drifts if d.load_case.name == "TH01")
    assert drift_th01.story == "L07"
    assert drift_th01.label == "1"
    assert drift_th01.unique_name == "1292"
    assert drift_th01.max_drift_x == pytest.approx(0.014327)
    assert drift_th01.max_drift_y == pytest.approx(0.016710)
    assert drift_th01.max_drift == pytest.approx(0.016710)

    # Build cache
    builder = CacheBuilder(
        session=session,
        project_id=project.id,
        result_set_id=result_set.id,
        result_category_id=category.id,
    )
    builder._cache_joint_drifts()

    # Verify JointResultsCache entries (X/Y only - the Max envelope view was removed)
    joint_caches = session.query(models.JointResultsCache).all()
    assert len(joint_caches) == 2

    x_cache = next(c for c in joint_caches if c.result_type == "JointDrifts_X")
    y_cache = next(c for c in joint_caches if c.result_type == "JointDrifts_Y")
    assert not any(c.result_type == "JointDrifts_Max" for c in joint_caches)

    assert x_cache.shell_object == "L07 - 1"
    assert x_cache.unique_name == "1292"
    assert x_cache.results_matrix["TH01"] == pytest.approx(1.4327, abs=1e-3)
    assert x_cache.results_matrix["TH02"] == pytest.approx(0.5456, abs=1e-3)

    assert y_cache.results_matrix["TH01"] == pytest.approx(1.6710, abs=1e-3)
    assert y_cache.results_matrix["TH02"] == pytest.approx(1.5657, abs=1e-3)

    # Test retrieval via ResultDataService
    cache_repo = CacheRepository(session)
    joint_cache_repo = JointCacheRepository(session)
    story_repo = StoryRepository(session)
    load_case_repo = LoadCaseRepository(session)

    service = ResultDataService(
        project_id=project.id,
        cache_repo=cache_repo,
        story_repo=story_repo,
        load_case_repo=load_case_repo,
        joint_cache_repo=joint_cache_repo,
        session=session,
    )

    dataset_x = service.get_joint_dataset("JointDrifts_X", result_set.id)
    assert dataset_x is not None
    assert not dataset_x.data.empty
    assert "TH01" in dataset_x.data.columns
    assert "TH02" in dataset_x.data.columns
    assert "Average" in dataset_x.data.columns
    assert "Maximum" in dataset_x.data.columns
    assert "Minimum" in dataset_x.data.columns
    # Story is split out of the cached label so views can scope to one level
    assert dataset_x.data["Story"].iloc[0] == "L07"
    assert dataset_x.data["Label"].iloc[0] == "1"
    assert dataset_x.data["Unique Name"].iloc[0] == "1292"
    assert "Story" not in dataset_x.load_case_columns
    assert dataset_x.config.unit == "%"

    session.close()


def test_data_importer_e2e_joint_drifts(project_workbook):
    file_path = project_workbook(SOURCE)
    from processing.data_importer import DataImporter

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    importer = DataImporter(
        file_path=file_path,
        project_name="E2E_Drift_Proj",
        result_set_name="NLTHA_Set",
        result_types=["Joint Drifts"],
        session_factory=SessionLocal,
    )

    stats = importer.import_all()
    assert "joint_drifts" in stats
    assert stats["joint_drifts"] > 0

    session = SessionLocal()
    project = session.query(models.Project).filter_by(name="E2E_Drift_Proj").first()
    result_set = session.query(models.ResultSet).filter_by(name="NLTHA_Set").first()

    assert project is not None
    assert result_set is not None

    # Check cache was generated
    caches = (
        session.query(models.JointResultsCache)
        .filter_by(project_id=project.id, result_set_id=result_set.id)
        .all()
    )
    cache_types = {c.result_type for c in caches}
    assert "JointDrifts_X" in cache_types
    assert "JointDrifts_Y" in cache_types
    assert "JointDrifts_Max" not in cache_types

    # Query via ResultDataService
    cache_repo = CacheRepository(session)
    joint_cache_repo = JointCacheRepository(session)
    story_repo = StoryRepository(session)
    load_case_repo = LoadCaseRepository(session)

    service = ResultDataService(
        project_id=project.id,
        cache_repo=cache_repo,
        story_repo=story_repo,
        load_case_repo=load_case_repo,
        joint_cache_repo=joint_cache_repo,
        session=session,
    )

    dataset_x = service.get_joint_dataset("JointDrifts_X", result_set.id)
    assert dataset_x is not None
    assert len(dataset_x.data) == 575
    assert len(dataset_x.load_case_columns) == 11
    assert "Average" in dataset_x.data.columns

    # Every joint carries a story so the views can be filtered per level
    stories = dataset_x.data["Story"].unique().tolist()
    assert len(stories) == 9
    assert "L07" in stories
    assert dataset_x.data["Story"].notna().all()

    session.close()

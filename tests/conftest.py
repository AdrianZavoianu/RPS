"""Pytest configuration and fixtures."""

import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Generator
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# Add src directory to Python path
src_path = Path(__file__).parent.parent / "src"
sys.path.insert(0, str(src_path))

from database.base import Base
from database.models import (
    Project,
    Story,
    LoadCase,
    ResultSet,
    TimeSeriesGlobalCache,
)

# ---------------------------------------------------------------------------
# Database Fixtures
# ---------------------------------------------------------------------------


def pytest_configure(config):
    """Bind disposable data and state roots before any test resolves storage.

    Nothing in the suite may read or write the owner's data root (RPS_DATA_DIR, which
    `pipenv run` loads from .env) or %LOCALAPPDATA%\\RPS. Child processes inherit the
    disposable RPS_DATA_DIR; SAS and CLI children bind their own roots.
    """
    from config.runtime_paths import RuntimePaths, swap_paths

    root = Path(tempfile.mkdtemp(prefix="rps-test-roots-"))
    config.rps_test_roots = root
    os.environ["RPS_DATA_DIR"] = str(root / "data")
    swap_paths(RuntimePaths(root / "data", root / "state"))


def pytest_unconfigure(config):
    root = getattr(config, "rps_test_roots", None)
    if root is None:
        return
    from database import base
    from database.catalog_base import dispose_catalog_engine

    for path in list(base._project_engines):
        base.dispose_project_engine(path)
    dispose_catalog_engine()
    shutil.rmtree(root)


def pytest_addoption(parser):
    parser.addoption(
        "--write-result-package-fixture",
        action="store_true",
        default=False,
        help="Regenerate the Typical DES result-package fixture after its round trip passes.",
    )


@pytest.fixture
def isolated_application_storage(tmp_path):
    """Switch between disposable data roots without replacing application services.

    Each call binds a new root inside the previous one's scope; all are restored at teardown.
    """
    from contextlib import ExitStack

    from database.storage import use_data_root

    with ExitStack() as scopes:

        def activate(label: str) -> Path:
            root = tmp_path / label
            root.mkdir()
            return scopes.enter_context(use_data_root(root))

        yield activate


@pytest.fixture(scope="session")
def imported_data_root(tmp_path_factory):
    """A disposable data root holding the CLI-imported OPS pilot project ('cli-pilot')."""
    from tests.services.test_exchange_receipt import make_store
    from tests.test_cli_sas import ROOT, arguments, run_cli

    base = tmp_path_factory.mktemp("imported")
    result = run_cli(arguments(base, make_store(base / "store")), ROOT)
    assert result.returncode == 0, result.stderr
    return base / "data"


@pytest.fixture
def data_root(imported_data_root, tmp_path):
    """A private copy of the imported data root, resolved to its canonical path."""
    import shutil

    root = tmp_path / "data"
    shutil.copytree(imported_data_root, root)
    return root.resolve()


@pytest.fixture
def in_memory_engine():
    """Create an in-memory SQLite engine for testing."""
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def db_session(in_memory_engine) -> Generator[Session, None, None]:
    """Create a database session for testing."""
    SessionLocal = sessionmaker(bind=in_memory_engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def sample_project(db_session: Session) -> Project:
    """Create a sample project for testing."""
    project = Project(name="TestProject")
    db_session.add(project)
    db_session.commit()
    return project


@pytest.fixture
def sample_result_set(db_session: Session, sample_project: Project) -> ResultSet:
    """Create a sample result set for testing."""
    result_set = ResultSet(
        project_id=sample_project.id,
        name="DES",
        analysis_type="NLTHA",
    )
    db_session.add(result_set)
    db_session.commit()
    return result_set


@pytest.fixture
def sample_stories(db_session: Session, sample_project: Project) -> list[Story]:
    """Create sample stories for testing (Ground to Roof)."""
    story_names = ["Ground", "Level 1", "Level 2", "Level 3", "Roof"]
    stories = []
    for idx, name in enumerate(story_names):
        story = Story(
            project_id=sample_project.id,
            name=name,
            sort_order=idx,
        )
        db_session.add(story)
        stories.append(story)
    db_session.commit()
    return stories


@pytest.fixture
def sample_load_cases(db_session: Session, sample_project: Project) -> list[LoadCase]:
    """Create sample load cases for testing."""
    load_case_names = ["DES_X", "DES_Y", "MCE_X", "MCE_Y"]
    load_cases = []
    for name in load_case_names:
        lc = LoadCase(
            project_id=sample_project.id,
            name=name,
        )
        db_session.add(lc)
        load_cases.append(lc)
    db_session.commit()
    return load_cases


# ---------------------------------------------------------------------------
# Time Series Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_time_series_data() -> dict:
    """Create sample time series data for testing."""
    return {
        "time_steps": [0.0, 0.01, 0.02, 0.03, 0.04, 0.05],
        "values": [0.0, 0.5, 1.0, 0.8, 0.3, 0.0],
    }


@pytest.fixture
def sample_time_series_cache(
    db_session: Session,
    sample_project: Project,
    sample_result_set: ResultSet,
    sample_stories: list[Story],
    sample_time_series_data: dict,
) -> list[TimeSeriesGlobalCache]:
    """Create sample time series cache entries for testing."""
    entries = []
    for story in sample_stories:
        entry = TimeSeriesGlobalCache(
            project_id=sample_project.id,
            result_set_id=sample_result_set.id,
            load_case_name="TH01",
            result_type="Drifts",
            direction="X",
            story_id=story.id,
            time_steps=sample_time_series_data["time_steps"],
            values=sample_time_series_data["values"],
            story_sort_order=story.sort_order,
        )
        db_session.add(entry)
        entries.append(entry)
    db_session.commit()
    return entries


# ---------------------------------------------------------------------------
# Mock Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_excel_file(tmp_path: Path) -> Path:
    """Create a mock Excel file path for testing."""
    excel_path = tmp_path / "test_data.xlsx"
    # Note: Actual Excel creation would use openpyxl
    # For unit tests, we typically mock pd.read_excel instead
    return excel_path


@pytest.fixture
def mock_progress_callback() -> MagicMock:
    """Create a mock progress callback for testing importers."""
    return MagicMock()


# ---------------------------------------------------------------------------
# DataFrame Fixtures for Parser Tests
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_story_drifts_df():
    """Create sample Story Drifts DataFrame matching ETABS format."""
    import pandas as pd

    data = {
        "Story": ["Roof", "Roof", "Level 3", "Level 3", "Level 2", "Level 2"],
        "Output Case": ["TH01", "TH01", "TH01", "TH01", "TH01", "TH01"],
        "Case Type": [
            "LinModHist",
            "LinModHist",
            "LinModHist",
            "LinModHist",
            "LinModHist",
            "LinModHist",
        ],
        "Step Type": [
            "Step By Step",
            "Step By Step",
            "Step By Step",
            "Step By Step",
            "Step By Step",
            "Step By Step",
        ],
        "Step Num": [1, 2, 1, 2, 1, 2],
        "Direction": ["X", "X", "X", "X", "X", "X"],
        "Drift": [0.001, 0.002, 0.0015, 0.0025, 0.0012, 0.0022],
    }
    return pd.DataFrame(data)


@pytest.fixture
def sample_story_forces_df():
    """Create sample Story Forces DataFrame matching ETABS format."""
    import pandas as pd

    data = {
        "Story": ["Roof", "Roof", "Level 3", "Level 3"],
        "Output Case": ["TH01", "TH01", "TH01", "TH01"],
        "Case Type": ["LinModHist", "LinModHist", "LinModHist", "LinModHist"],
        "Step Type": ["Step By Step", "Step By Step", "Step By Step", "Step By Step"],
        "Step Num": [1, 2, 1, 2],
        "Location": ["Bottom", "Bottom", "Bottom", "Bottom"],
        "P": [100, 105, 200, 210],
        "VX": [50, 55, 100, 110],
        "VY": [30, 35, 60, 65],
    }
    return pd.DataFrame(data)


@pytest.fixture
def sample_joint_displacements_df():
    """Create sample Joint Displacements DataFrame matching ETABS format."""
    import pandas as pd

    data = {
        "Story": ["Roof", "Roof", "Level 3", "Level 3"],
        "Label": [1, 1, 1, 1],
        "Unique Name": ["J1", "J1", "J2", "J2"],
        "Output Case": ["TH01", "TH01", "TH01", "TH01"],
        "Case Type": ["LinModHist", "LinModHist", "LinModHist", "LinModHist"],
        "Step Type": ["Step By Step", "Step By Step", "Step By Step", "Step By Step"],
        "Step Num": [1, 2, 1, 2],
        "Ux": [10.5, 12.3, 8.2, 9.5],
        "Uy": [5.2, 6.1, 4.1, 4.8],
        "Uz": [0.1, 0.15, 0.08, 0.12],
    }
    return pd.DataFrame(data)


@pytest.fixture
def sample_diaphragm_accelerations_df():
    """Create sample Diaphragm Accelerations DataFrame matching ETABS format."""
    import pandas as pd

    data = {
        "Story": ["Roof", "Roof", "Level 3", "Level 3"],
        "Diaphragm": ["D1", "D1", "D1", "D1"],
        "Output Case": ["TH01", "TH01", "TH01", "TH01"],
        "Case Type": ["LinModHist", "LinModHist", "LinModHist", "LinModHist"],
        "Step Type": ["Step By Step", "Step By Step", "Step By Step", "Step By Step"],
        "Step Num": [1, 2, 1, 2],
        "Max UX": [1000, 1500, 800, 1200],
        "Max UY": [500, 750, 400, 600],
    }
    return pd.DataFrame(data)


# ---------------------------------------------------------------------------
# Project Workbooks
# ---------------------------------------------------------------------------

# Real-project ETABS exports stay outside the repository. Tests that need a full
# workbook read it from RPS_LOCAL_DATA and fail on a file whose bytes have drifted;
# CI exercises the same parsers on the trimmed fixtures in tests/resources/
# (tests/resources/build_*_fixture*.py build them from these workbooks).
RPS_LOCAL_DATA = Path(os.environ.get("RPS_LOCAL_DATA", r"C:\SoftDev\RPS-reference"))
PROJECT_WORKBOOK_SHA256 = {
    "test_input/DER_FA.xlsx": "015829200c55fbaad9b16945fe56329ef1a6e6644be8e8cdddb4217be70746aa",
    "test_input/Joints Drifts/40QD_STR_Joint Drifts.xlsx": (
        "82daeb8b014ee3e88377d7f1c0a22944930bcf32e9106d9ff376d03145aeb3c3"
    ),
    "test_input/711Vic_PushCurves_DES.xlsx": (
        "2863a267bc47a12c1d8fca43771345a461cf959f4bbc351d3c55986675267e0c"
    ),
    "test_input/7Bryce_DES_Braces_it3.xlsx": (
        "2ee3e2e89d6348cba82de878e74f032d0e02ff094fd78754b09202693be9cb07"
    ),
    "test_input/Typical NLTHA DES/160/160Wil_DES_Elem.xlsx": (
        "29a0dda836511e68cc728b06d7a00fac8d65de4902324af567e9c60a2057cdf9"
    ),
    "test_input/Typical NLTHA DES/160/160Wil_DES_Global.xlsx": (
        "7ebb320ef7cdd2ba7fa24e9590c609021ea8a60d32998e20b4027b24d64c707a"
    ),
    "test_input/Typical NLTHA DES/160/160Will_Foundation Displacements.xlsx": (
        "05bd7ac4c7976c82f5cfc3a4e2fdbc41cabeada0eac3c98e2334cbb532c01cfd"
    ),
    "test_input/Typical NLTHA DES/160/160Will_Joints Displacements.xlsx": (
        "92eb8e26df8d003b388ec2158529bd632798ef09d205406f19950aa24b4cacbf"
    ),
    "test_input/Typical NLTHA DES/160/160Will_Piles Reactions.xlsx": (
        "8908208b2c287f45161437ba7c85b9d2f3dd0ae5f4eedcf0421a56b80505c87e"
    ),
    "test_input/Typical NLTHA DES/711 130/711Vic_DES_all.xlsx": (
        "4bc63a927a694344fce4e330304c1a7619424fb17c167ad5641805f2322c96f9"
    ),
    "test_input/Typical NLTHA DES/711Vic_DES180_all.xlsx": (
        "7bba9c677a9dd8ae5900de2619026e3954dada5e6f3477612830335798bfaf67"
    ),
    "test_input/Typical NLTHA DES/Taller/141Ter_Results_DES.xlsx": (
        "d1eef538c7eaa0c15f24714842d4c6022083b2d23457ad864f17422f574c79fc"
    ),
    "test_input/Typical NLTHA MCE/711Vic_MCE_All.xlsx": (
        "0316d3b6a3e30bce6f205674b9eeab480983704e5c3af81804dbe76dd7fdee3a"
    ),
    "test_input/Typical Pushover Results/711Vic_Push_DES_All.xlsx": (
        "cd4eb0279dab54de507972252fdc02429bdb1c19ba2a38e08d18edda5a762b3d"
    ),
    "test_input/Typical TH Data/TH02_Global.xlsx": (
        "dbd9db8e80951c30cd47202ff3b0841819abc5c9b97cff64c7829e01d24bd4f1"
    ),
}


@pytest.fixture
def project_workbook():
    """Return a fingerprinted project workbook's path; skip when RPS_LOCAL_DATA lacks it."""

    def resolve(relative: str) -> str:
        path = RPS_LOCAL_DATA / relative
        if not path.is_file():
            pytest.skip(f"Project workbook not available: {path} (set RPS_LOCAL_DATA)")
        expected = PROJECT_WORKBOOK_SHA256[relative]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != expected:
            pytest.fail(f"{path} has changed: sha256 {digest}, expected {expected}")
        return str(path)

    return resolve

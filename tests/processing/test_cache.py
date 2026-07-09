"""Test cache repository and wide-format data model."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
from database.repositories import (
    ProjectRepository,
    StoryRepository,
    LoadCaseRepository,
    ResultSetRepository,
    CacheRepository,
)
from database.models import StoryDrift


@pytest.fixture(scope="function")
def test_session():
    """Create a test database session."""
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def test_create_result_set(test_session):
    """Test creating a result set."""
    project_repo = ProjectRepository(test_session)
    result_set_repo = ResultSetRepository(test_session)

    project = project_repo.create("TestProject")
    result_set = result_set_repo.create(
        project_id=project.id,
        name="DES",
        result_category="Envelopes",
        description="Design envelope results",
    )

    assert result_set.id is not None
    assert result_set.name == "DES"
    assert result_set.result_category == "Envelopes"
    assert result_set.project_id == project.id


def test_cache_replace(test_session):
    """Test replacing cache entries for a result type."""
    project_repo = ProjectRepository(test_session)
    story_repo = StoryRepository(test_session)
    cache_repo = CacheRepository(test_session)

    project = project_repo.create("TestProject")
    story = story_repo.create(project_id=project.id, name="Story1", sort_order=1)

    # Create cache entry
    results_matrix = {"TH01_X": 0.0023, "TH01_Y": 0.0019, "MCR1_X": 0.0021}
    count = cache_repo.replace_cache_entries(
        project_id=project.id,
        result_set_id=None,
        result_type="Drifts",
        entries=[
            {
                "project_id": project.id,
                "result_set_id": None,
                "result_type": "Drifts",
                "story_id": story.id,
                "results_matrix": results_matrix,
            }
        ],
    )
    assert count == 1

    entries = cache_repo.get_cache_for_display(project_id=project.id, result_type="Drifts")
    assert len(entries) == 1
    assert entries[0].results_matrix == results_matrix
    assert entries[0].result_type == "Drifts"

    # Replace with updated matrix
    updated_matrix = {"TH01_X": 0.0025, "TH01_Y": 0.0020, "MCR1_X": 0.0022, "MCR2_X": 0.0018}
    cache_repo.replace_cache_entries(
        project_id=project.id,
        result_set_id=None,
        result_type="Drifts",
        entries=[
            {
                "project_id": project.id,
                "result_set_id": None,
                "result_type": "Drifts",
                "story_id": story.id,
                "results_matrix": updated_matrix,
            }
        ],
    )

    entries = cache_repo.get_cache_for_display(project_id=project.id, result_type="Drifts")
    assert len(entries) == 1
    assert entries[0].results_matrix == updated_matrix
    assert len(entries[0].results_matrix) == 4


def test_get_cache_for_display(test_session):
    """Test retrieving cache data for display."""
    project_repo = ProjectRepository(test_session)
    story_repo = StoryRepository(test_session)
    cache_repo = CacheRepository(test_session)

    project = project_repo.create("TestProject")

    # Create multiple stories
    story1 = story_repo.create(project_id=project.id, name="Story1", sort_order=1)
    story2 = story_repo.create(project_id=project.id, name="Story2", sort_order=2)
    story3 = story_repo.create(project_id=project.id, name="Story3", sort_order=3)

    # Create cache entries
    cache_repo.replace_cache_entries(
        project_id=project.id,
        result_set_id=None,
        result_type="Drifts",
        entries=[
            {
                "project_id": project.id,
                "result_set_id": None,
                "result_type": "Drifts",
                "story_id": story.id,
                "story_sort_order": sort_order,
                "results_matrix": matrix,
            }
            for story, sort_order, matrix in [
                (story1, 1, {"TH01_X": 0.0023, "TH01_Y": 0.0019}),
                (story2, 2, {"TH01_X": 0.0031, "TH01_Y": 0.0028}),
                (story3, 3, {"TH01_X": 0.0045, "TH01_Y": 0.0041}),
            ]
        ],
    )

    # Retrieve for display (should be ordered by sort_order descending)
    cache_entries = cache_repo.get_cache_for_display(
        project_id=project.id,
        result_type="Drifts",
    )

    assert len(cache_entries) == 3
    # Check order (descending by sort_order)
    assert cache_entries[0].story_id == story3.id
    assert cache_entries[1].story_id == story2.id
    assert cache_entries[2].story_id == story1.id


def test_cache_integration_with_normalized_data(test_session):
    """Test that cache can be generated from normalized drift data."""
    project_repo = ProjectRepository(test_session)
    story_repo = StoryRepository(test_session)
    load_case_repo = LoadCaseRepository(test_session)
    cache_repo = CacheRepository(test_session)

    # Create test data
    project = project_repo.create("TestProject")
    story1 = story_repo.create(project_id=project.id, name="Story1", sort_order=1)
    story2 = story_repo.create(project_id=project.id, name="Story2", sort_order=2)

    lc1 = load_case_repo.create(project_id=project.id, name="TH01")
    lc2 = load_case_repo.create(project_id=project.id, name="MCR1")

    # Create normalized drift records
    drifts = [
        StoryDrift(story_id=story1.id, load_case_id=lc1.id, direction="X", drift=0.0023),
        StoryDrift(story_id=story1.id, load_case_id=lc1.id, direction="Y", drift=0.0019),
        StoryDrift(story_id=story1.id, load_case_id=lc2.id, direction="X", drift=0.0021),
        StoryDrift(story_id=story2.id, load_case_id=lc1.id, direction="X", drift=0.0031),
        StoryDrift(story_id=story2.id, load_case_id=lc1.id, direction="Y", drift=0.0028),
        StoryDrift(story_id=story2.id, load_case_id=lc2.id, direction="X", drift=0.0029),
    ]
    test_session.bulk_save_objects(drifts)
    test_session.commit()

    # Generate cache from normalized data
    from database.models import LoadCase, Story

    all_drifts = (
        test_session.query(StoryDrift, LoadCase.name)
        .join(LoadCase, StoryDrift.load_case_id == LoadCase.id)
        .join(Story, StoryDrift.story_id == Story.id)
        .filter(Story.project_id == project.id)
        .all()
    )

    story_matrices = {}
    for drift, load_case_name in all_drifts:
        story_id = drift.story_id
        if story_id not in story_matrices:
            story_matrices[story_id] = {}

        key = f"{load_case_name}_{drift.direction}"
        story_matrices[story_id][key] = drift.drift

    # Replace cache entries in one batch (mirrors production cache_builder)
    cache_repo.replace_cache_entries(
        project_id=project.id,
        result_set_id=None,
        result_type="Drifts",
        entries=[
            {
                "project_id": project.id,
                "result_set_id": None,
                "result_type": "Drifts",
                "story_id": story_id,
                "results_matrix": results_matrix,
            }
            for story_id, results_matrix in story_matrices.items()
        ],
    )

    # Verify cache
    cache_entries = cache_repo.get_cache_for_display(project_id=project.id, result_type="Drifts")
    assert len(cache_entries) == 2

    # Verify story1 cache
    story1_cache = next(c for c in cache_entries if c.story_id == story1.id)
    assert "TH01_X" in story1_cache.results_matrix
    assert "TH01_Y" in story1_cache.results_matrix
    assert "MCR1_X" in story1_cache.results_matrix
    assert story1_cache.results_matrix["TH01_X"] == 0.0023

    # Verify story2 cache
    story2_cache = next(c for c in cache_entries if c.story_id == story2.id)
    assert "TH01_X" in story2_cache.results_matrix
    assert "TH01_Y" in story2_cache.results_matrix
    assert "MCR1_X" in story2_cache.results_matrix
    assert story2_cache.results_matrix["TH01_X"] == 0.0031

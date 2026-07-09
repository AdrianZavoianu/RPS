"""Tests for repository classes - database operations and queries."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from database.models import Base, Project, Story, ResultSet, GlobalResultsCache
from database.repositories.project import ProjectRepository
from database.repositories.cache import CacheRepository
from database.repositories.base import BaseRepository


@pytest.fixture
def test_engine():
    """Create an in-memory SQLite engine for testing."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def test_session(test_engine):
    """Create a session for testing."""
    SessionLocal = sessionmaker(bind=test_engine)
    session = SessionLocal()
    yield session
    session.close()


class TestBaseRepository:
    """Tests for BaseRepository base class."""

    def test_create_and_commit(self, test_session):
        """Test that create() adds and commits to database."""
        repo = ProjectRepository(test_session)

        project = repo.create(name="Test Project")

        assert project.id is not None
        assert project.name == "Test Project"

    def test_get_by_id(self, test_session):
        """Test get_by_id retrieves correct entity."""
        repo = ProjectRepository(test_session)
        project = repo.create(name="Test Project")

        retrieved = repo.get_by_id(project.id)

        assert retrieved is not None
        assert retrieved.id == project.id
        assert retrieved.name == "Test Project"

    def test_get_by_id_returns_none_for_missing(self, test_session):
        """Test get_by_id returns None for non-existent ID."""
        repo = ProjectRepository(test_session)

        retrieved = repo.get_by_id(9999)

        assert retrieved is None

    def test_delete_removes_entity(self, test_session):
        """Test delete() removes entity from database."""
        repo = ProjectRepository(test_session)
        project = repo.create(name="To Delete")
        project_id = project.id

        # ProjectRepository.delete() takes id, not entity
        result = repo.delete(project_id)

        assert result is True
        assert repo.get_by_id(project_id) is None

    def test_list_all_returns_all_entities(self, test_session):
        """Test list_all returns all entities."""
        repo = ProjectRepository(test_session)
        repo.create(name="Project 1")
        repo.create(name="Project 2")
        repo.create(name="Project 3")

        all_projects = repo.list_all()

        assert len(all_projects) == 3


class TestProjectRepository:
    """Tests for ProjectRepository specific methods."""

    def test_get_by_name(self, test_session):
        """Test get_by_name finds project."""
        repo = ProjectRepository(test_session)
        repo.create(name="Unique Name")

        result = repo.get_by_name("Unique Name")

        assert result is not None
        assert result.name == "Unique Name"

    def test_get_by_name_returns_none_for_missing(self, test_session):
        """Test get_by_name returns None for missing name."""
        repo = ProjectRepository(test_session)

        result = repo.get_by_name("Non-Existent")

        assert result is None

    def test_get_all_returns_all_projects(self, test_session):
        """Test get_all returns all projects."""
        repo = ProjectRepository(test_session)
        repo.create(name="First")
        repo.create(name="Second")
        repo.create(name="Third")

        all_projects = repo.get_all()

        # Should return all 3 projects
        assert len(all_projects) == 3
        names = {p.name for p in all_projects}
        assert names == {"First", "Second", "Third"}

    def test_delete_returns_true_on_success(self, test_session):
        """Test delete returns True when successful."""
        repo = ProjectRepository(test_session)
        project = repo.create(name="To Delete")

        result = repo.delete(project.id)

        assert result is True

    def test_delete_returns_false_for_missing(self, test_session):
        """Test delete returns False when project not found."""
        repo = ProjectRepository(test_session)

        result = repo.delete(9999)

        assert result is False


class TestCacheRepository:
    """Tests for CacheRepository (GlobalResultsCache)."""

    @pytest.fixture
    def setup_project_and_story(self, test_session):
        """Create a project and story for cache tests."""
        # Create project
        project = Project(name="Test Project")
        test_session.add(project)
        test_session.commit()

        # Create result set
        result_set = ResultSet(project_id=project.id, name="DES")
        test_session.add(result_set)
        test_session.commit()

        # Create story
        story = Story(project_id=project.id, name="L1", sort_order=1)
        test_session.add(story)
        test_session.commit()

        return {
            "project_id": project.id,
            "result_set_id": result_set.id,
            "story_id": story.id,
        }

    def _entry(self, data, result_type, results_matrix):
        return {
            "project_id": data["project_id"],
            "result_set_id": data["result_set_id"],
            "result_type": result_type,
            "story_id": data["story_id"],
            "results_matrix": results_matrix,
        }

    def test_replace_creates_entries(self, test_session, setup_project_and_story):
        """Test replace_cache_entries inserts new entries."""
        repo = CacheRepository(test_session)
        data = setup_project_and_story

        count = repo.replace_cache_entries(
            project_id=data["project_id"],
            result_set_id=data["result_set_id"],
            result_type="Drifts_X",
            entries=[self._entry(data, "Drifts_X", {"TH01": 0.1, "TH02": 0.15})],
        )
        assert count == 1

        entries = repo.get_cache_for_display(
            data["project_id"], "Drifts_X", data["result_set_id"]
        )
        assert len(entries) == 1
        assert entries[0].result_type == "Drifts_X"
        assert entries[0].results_matrix == {"TH01": 0.1, "TH02": 0.15}

    def test_replace_overwrites_existing_entries(self, test_session, setup_project_and_story):
        """Test replace_cache_entries replaces prior entries for the result type."""
        repo = CacheRepository(test_session)
        data = setup_project_and_story

        repo.replace_cache_entries(
            project_id=data["project_id"],
            result_set_id=data["result_set_id"],
            result_type="Drifts_X",
            entries=[self._entry(data, "Drifts_X", {"TH01": 0.1})],
        )
        repo.replace_cache_entries(
            project_id=data["project_id"],
            result_set_id=data["result_set_id"],
            result_type="Drifts_X",
            entries=[self._entry(data, "Drifts_X", {"TH01": 0.2, "TH02": 0.25})],
        )

        entries = repo.get_cache_for_display(
            data["project_id"], "Drifts_X", data["result_set_id"]
        )
        assert len(entries) == 1
        assert entries[0].results_matrix == {"TH01": 0.2, "TH02": 0.25}

    def test_replace_scoped_to_result_type(self, test_session, setup_project_and_story):
        """Test replace_cache_entries does not touch other result types."""
        repo = CacheRepository(test_session)
        data = setup_project_and_story

        repo.replace_cache_entries(
            project_id=data["project_id"],
            result_set_id=data["result_set_id"],
            result_type="Forces_X",
            entries=[self._entry(data, "Forces_X", {"TH01": 100})],
        )
        repo.replace_cache_entries(
            project_id=data["project_id"],
            result_set_id=data["result_set_id"],
            result_type="Drifts_X",
            entries=[],
        )

        entries = repo.get_cache_for_display(
            data["project_id"], "Forces_X", data["result_set_id"]
        )
        assert len(entries) == 1

    def test_get_distinct_load_cases(self, test_session, setup_project_and_story):
        """Test get_distinct_load_cases extracts keys from results_matrix."""
        repo = CacheRepository(test_session)
        data = setup_project_and_story

        repo.replace_cache_entries(
            project_id=data["project_id"],
            result_set_id=data["result_set_id"],
            result_type="Drifts_X",
            entries=[self._entry(data, "Drifts_X", {"TH01": 0.1, "TH02": 0.15, "TH03": 0.2})],
        )

        load_cases = repo.get_distinct_load_cases(
            data["project_id"], data["result_set_id"]
        )

        assert set(load_cases) == {"TH01", "TH02", "TH03"}

    def test_get_distinct_load_cases_returns_empty_for_missing(self, test_session):
        """Test get_distinct_load_cases returns empty list for missing data."""
        repo = CacheRepository(test_session)

        load_cases = repo.get_distinct_load_cases(9999, 9999)

        assert load_cases == []


class TestRepositoryImports:
    """Tests for repository module imports and re-exports."""

    def test_repositories_package_imports(self):
        """Test that repositories package exports all repositories."""
        from database.repositories import (
            ProjectRepository,
            CacheRepository,
            ElementCacheRepository,
            JointCacheRepository,
            AbsoluteMaxMinDriftRepository,
            ResultCategoryRepository,
        )

        # Just verify imports work
        assert ProjectRepository is not None
        assert CacheRepository is not None
        assert ElementCacheRepository is not None
        assert JointCacheRepository is not None
        assert AbsoluteMaxMinDriftRepository is not None
        assert ResultCategoryRepository is not None

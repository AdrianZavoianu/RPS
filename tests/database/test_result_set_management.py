"""Tests for result set and comparison set management operations (rename, update, delete)."""

import pytest
from database.models import (
    ResultCategory,
    StoryDrift,
    GlobalResultsCache,
    AbsoluteMaxMinDrift,
    SoilPressure,
)
from database.repositories.result_set import ResultSetRepository, ComparisonSetRepository
from services.data_access import DataAccessService


class TestResultSetRepositoryManagement:
    """Tests for ResultSetRepository rename and delete operations."""

    def test_rename_result_set_success(self, db_session, sample_project, sample_result_set):
        repo = ResultSetRepository(db_session)
        updated = repo.rename(sample_result_set.id, "DES_Renamed")

        assert updated.name == "DES_Renamed"
        refetched = repo.get_by_id(sample_result_set.id)
        assert refetched.name == "DES_Renamed"

    def test_rename_result_set_empty_name_raises(self, db_session, sample_result_set):
        repo = ResultSetRepository(db_session)
        with pytest.raises(ValueError, match="cannot be empty"):
            repo.rename(sample_result_set.id, "   ")

    def test_rename_result_set_duplicate_name_raises(
        self, db_session, sample_project, sample_result_set
    ):
        repo = ResultSetRepository(db_session)
        repo.create(project_id=sample_project.id, name="MCE")

        with pytest.raises(ValueError, match="already exists"):
            repo.rename(sample_result_set.id, "MCE")

    def test_rename_result_set_same_name_no_op(self, db_session, sample_result_set):
        repo = ResultSetRepository(db_session)
        res = repo.rename(sample_result_set.id, "DES")
        assert res.name == "DES"

    def test_rename_non_existent_result_set_raises(self, db_session):
        repo = ResultSetRepository(db_session)
        with pytest.raises(ValueError, match="not found"):
            repo.rename(99999, "NewName")

    def test_delete_result_set_and_cascading_data(
        self, db_session, sample_project, sample_result_set, sample_stories, sample_load_cases
    ):
        repo = ResultSetRepository(db_session)
        cs_repo = ComparisonSetRepository(db_session)

        # Create another result set so we can build comparison sets
        rs2 = repo.create(project_id=sample_project.id, name="MCE")
        rs3 = repo.create(project_id=sample_project.id, name="SLE")

        # Create category and drift
        cat = ResultCategory(
            result_set_id=sample_result_set.id,
            category_name="Envelopes",
            category_type="Global",
        )
        db_session.add(cat)
        db_session.commit()

        drift = StoryDrift(
            story_id=sample_stories[0].id,
            load_case_id=sample_load_cases[0].id,
            result_category_id=cat.id,
            direction="X",
            drift=0.015,
        )
        db_session.add(drift)

        # Add global cache
        cache = GlobalResultsCache(
            project_id=sample_project.id,
            result_set_id=sample_result_set.id,
            story_id=sample_stories[0].id,
            result_type="Drifts_X",
            results_matrix={},
        )
        db_session.add(cache)

        # Add AbsMaxMin cache
        abs_cache = AbsoluteMaxMinDrift(
            project_id=sample_project.id,
            result_set_id=sample_result_set.id,
            story_id=sample_stories[0].id,
            load_case_id=sample_load_cases[0].id,
            direction="X",
            absolute_max_drift=0.02,
            sign="positive",
            original_max=0.02,
            original_min=-0.01,
        )
        db_session.add(abs_cache)

        # Add soil pressure
        soil = SoilPressure(
            project_id=sample_project.id,
            result_set_id=sample_result_set.id,
            load_case_id=sample_load_cases[0].id,
            shell_object="F1",
            unique_name="J1",
            min_pressure=100.0,
        )
        db_session.add(soil)

        # Create comparison set 1 (only 2 sets: rs1 and rs2 -> should be deleted when rs1 is deleted)
        cs_2sets = cs_repo.create(
            project_id=sample_project.id,
            name="COM_2",
            result_set_ids=[sample_result_set.id, rs2.id],
            result_types=["Drifts"],
        )

        # Create comparison set 2 (3 sets: rs1, rs2, rs3 -> should be updated to [rs2, rs3])
        cs_3sets = cs_repo.create(
            project_id=sample_project.id,
            name="COM_3",
            result_set_ids=[sample_result_set.id, rs2.id, rs3.id],
            result_types=["Drifts"],
        )
        db_session.commit()

        # Execute delete
        success = repo.delete(sample_result_set.id)
        assert success is True

        # Verify result set is deleted
        assert repo.get_by_id(sample_result_set.id) is None

        # Verify category and drift are deleted
        assert db_session.query(ResultCategory).filter_by(id=cat.id).first() is None
        assert db_session.query(StoryDrift).filter_by(id=drift.id).first() is None

        # Verify caches and joint results are deleted
        assert (
            db_session.query(GlobalResultsCache)
            .filter_by(result_set_id=sample_result_set.id)
            .first()
            is None
        )
        assert (
            db_session.query(AbsoluteMaxMinDrift)
            .filter_by(result_set_id=sample_result_set.id)
            .first()
            is None
        )
        assert (
            db_session.query(SoilPressure).filter_by(result_set_id=sample_result_set.id).first()
            is None
        )

        # Verify comparison set 1 was deleted
        assert cs_repo.get_by_id(cs_2sets.id) is None

        # Verify comparison set 2 was updated
        updated_cs3 = cs_repo.get_by_id(cs_3sets.id)
        assert updated_cs3 is not None
        assert updated_cs3.result_set_ids == [rs2.id, rs3.id]

    def test_delete_non_existent_result_set_returns_false(self, db_session):
        repo = ResultSetRepository(db_session)
        assert repo.delete(99999) is False


class TestComparisonSetRepositoryManagement:
    """Tests for ComparisonSetRepository update, rename, and delete operations."""

    def test_update_comparison_set_success(self, db_session, sample_project, sample_result_set):
        rs_repo = ResultSetRepository(db_session)
        rs2 = rs_repo.create(project_id=sample_project.id, name="MCE")
        rs3 = rs_repo.create(project_id=sample_project.id, name="SLE")

        cs_repo = ComparisonSetRepository(db_session)
        cs = cs_repo.create(
            project_id=sample_project.id,
            name="COM1",
            result_set_ids=[sample_result_set.id, rs2.id],
            result_types=["Drifts"],
        )

        updated = cs_repo.update(
            comparison_set_id=cs.id,
            name="COM1_Updated",
            result_set_ids=[sample_result_set.id, rs2.id, rs3.id],
            result_types=["Drifts", "Forces"],
            description="Updated description",
        )

        assert updated.name == "COM1_Updated"
        assert updated.result_set_ids == [sample_result_set.id, rs2.id, rs3.id]
        assert updated.result_types == ["Drifts", "Forces"]
        assert updated.description == "Updated description"

    def test_update_comparison_set_validation(self, db_session, sample_project, sample_result_set):
        rs_repo = ResultSetRepository(db_session)
        rs2 = rs_repo.create(project_id=sample_project.id, name="MCE")

        cs_repo = ComparisonSetRepository(db_session)
        cs = cs_repo.create(
            project_id=sample_project.id,
            name="COM1",
            result_set_ids=[sample_result_set.id, rs2.id],
            result_types=["Drifts"],
        )

        # Empty name
        with pytest.raises(ValueError, match="cannot be empty"):
            cs_repo.update(cs.id, "", [sample_result_set.id, rs2.id], ["Drifts"])

        # Fewer than 2 result sets
        with pytest.raises(ValueError, match="at least 2 result sets"):
            cs_repo.update(cs.id, "COM1", [sample_result_set.id], ["Drifts"])

        # Empty result types
        with pytest.raises(ValueError, match="at least 1 result type"):
            cs_repo.update(cs.id, "COM1", [sample_result_set.id, rs2.id], [])

    def test_rename_comparison_set(self, db_session, sample_project, sample_result_set):
        rs_repo = ResultSetRepository(db_session)
        rs2 = rs_repo.create(project_id=sample_project.id, name="MCE")

        cs_repo = ComparisonSetRepository(db_session)
        cs = cs_repo.create(
            project_id=sample_project.id,
            name="COM1",
            result_set_ids=[sample_result_set.id, rs2.id],
            result_types=["Drifts"],
        )

        renamed = cs_repo.rename(cs.id, "COM1_New")
        assert renamed.name == "COM1_New"

        with pytest.raises(ValueError, match="cannot be empty"):
            cs_repo.rename(cs.id, "   ")

    def test_delete_comparison_set(self, db_session, sample_project, sample_result_set):
        rs_repo = ResultSetRepository(db_session)
        rs2 = rs_repo.create(project_id=sample_project.id, name="MCE")

        cs_repo = ComparisonSetRepository(db_session)
        cs = cs_repo.create(
            project_id=sample_project.id,
            name="COM1",
            result_set_ids=[sample_result_set.id, rs2.id],
            result_types=["Drifts"],
        )

        assert cs_repo.delete(cs.id) is True
        assert cs_repo.get_by_id(cs.id) is None
        assert cs_repo.delete(cs.id) is False


class TestDataAccessServiceManagement:
    """Tests for DataAccessService result set and comparison set management."""

    def test_data_access_management_integration(
        self, db_session, sample_project, sample_result_set
    ):
        service = DataAccessService(lambda: db_session)

        # Create extra result sets
        rs2 = service.get_result_sets(sample_project.id)
        assert len(rs2) == 1

        rs1_id = sample_result_set.id
        rs2_info = service.rename_result_set(rs1_id, "DES_NEW")
        assert rs2_info.name == "DES_NEW"

        # Create another set and a comparison
        rs_repo = ResultSetRepository(db_session)
        mce = rs_repo.create(sample_project.id, "MCE")
        mce_id = mce.id

        cs_info = service.create_comparison_set(
            project_id=sample_project.id,
            name="COM_TEST",
            result_set_ids=[rs1_id, mce_id],
            result_types=["Drifts"],
        )
        assert cs_info.name == "COM_TEST"

        using = service.get_comparison_sets_using_result_set(rs1_id)
        assert len(using) == 1
        assert using[0].name == "COM_TEST"

        renamed_cs = service.rename_comparison_set(cs_info.id, "COM_RENAMED")
        assert renamed_cs.name == "COM_RENAMED"

        updated_cs = service.update_comparison_set(
            comparison_set_id=cs_info.id,
            name="COM_RENAMED",
            result_set_ids=[rs1_id, mce_id],
            result_types=["Drifts", "Forces"],
            description="New description",
        )
        assert updated_cs.result_types == ["Drifts", "Forces"]

        # Delete comparison set
        assert service.delete_comparison_set(cs_info.id) is True
        assert service.get_comparison_set_by_id(cs_info.id) is None

        # Delete result set
        assert service.delete_result_set(rs1_id) is True
        assert service.get_result_set_by_id(rs1_id) is None

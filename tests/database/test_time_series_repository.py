"""Tests for TimeSeriesRepository (moved with it from processing/time_history_importer.py)."""

from database.repositories import TimeSeriesRepository


class TestTimeSeriesRepository:
    """Tests for TimeSeriesRepository class."""

    def test_get_available_result_types(
        self, db_session, sample_project, sample_result_set, sample_time_series_cache
    ):
        """Should return distinct result types for a load case."""
        repo = TimeSeriesRepository(db_session)

        result_types = repo.get_available_result_types(
            sample_project.id, sample_result_set.id, "TH01"
        )

        assert "Drifts" in result_types

    def test_get_time_series(
        self, db_session, sample_project, sample_result_set, sample_time_series_cache
    ):
        """Should return time series for all stories."""
        repo = TimeSeriesRepository(db_session)

        time_series = repo.get_time_series(
            sample_project.id, sample_result_set.id, "TH01", "Drifts", "X"
        )

        # Should return 5 entries (one per story)
        assert len(time_series) == 5

    def test_get_time_series_orders_by_sort_order_desc(
        self, db_session, sample_project, sample_result_set, sample_time_series_cache
    ):
        """Should return entries sorted by story_sort_order descending."""
        repo = TimeSeriesRepository(db_session)

        time_series = repo.get_time_series(
            sample_project.id, sample_result_set.id, "TH01", "Drifts", "X"
        )

        # First entry should have highest sort_order (lowest floor)
        sort_orders = [ts.story_sort_order for ts in time_series]
        assert sort_orders == sorted(sort_orders, reverse=True)

    def test_has_time_series_returns_true_when_present(
        self, db_session, sample_project, sample_result_set, sample_time_series_cache
    ):
        """Should return True when time series data exists."""
        repo = TimeSeriesRepository(db_session)

        result = repo.has_time_series(sample_project.id, sample_result_set.id)

        assert result is True

    def test_has_time_series_returns_false_when_missing(
        self, db_session, sample_project, sample_result_set
    ):
        """Should return False when no time series data."""
        repo = TimeSeriesRepository(db_session)

        result = repo.has_time_series(sample_project.id, sample_result_set.id)

        assert result is False

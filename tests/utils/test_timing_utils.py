from unittest.mock import patch

import pytest

from utils.timing import PhaseTimer, TimingContext, timed


def test_phase_timer_records_phase_and_context():
    timer = PhaseTimer({"file": "example.xlsx"})

    with timer.measure("parse", {"sheet": "Drifts"}):
        pass

    with timer.measure("cache_build"):
        pass

    entries = timer.as_list()
    assert len(entries) == 2

    first, second = entries
    assert first["phase"] == "parse"
    assert first["file"] == "example.xlsx"
    assert first["sheet"] == "Drifts"
    assert first["duration"] >= 0

    assert second["phase"] == "cache_build"
    assert second["file"] == "example.xlsx"
    assert "sheet" not in second


class TestTimedDecorator:
    """Tests for timed decorator."""

    def test_timed_returns_function_result(self):
        @timed
        def add(a, b):
            return a + b

        assert add(2, 3) == 5

    def test_timed_preserves_function_name(self):
        @timed
        def my_function():
            pass

        assert my_function.__name__ == "my_function"

    def test_timed_handles_exceptions(self):
        @timed
        def failing_function():
            raise ValueError("Test error")

        with pytest.raises(ValueError, match="Test error"):
            failing_function()

    def test_timed_logs_when_enabled(self, monkeypatch):
        monkeypatch.setattr("utils.timing.PERF_DEBUG", True)

        @timed
        def slow_function():
            return 42

        with patch("utils.timing.logger") as mock_logger:
            result = slow_function()

            assert result == 42
            mock_logger.debug.assert_called_once()
            call_args = mock_logger.debug.call_args[0][0]
            assert "PERF:" in call_args
            assert "slow_function" in call_args

    def test_timed_does_not_log_when_disabled(self, monkeypatch):
        monkeypatch.setattr("utils.timing.PERF_DEBUG", False)

        @timed
        def fast_function():
            return 42

        with patch("utils.timing.logger") as mock_logger:
            result = fast_function()

            assert result == 42
            mock_logger.debug.assert_not_called()

    def test_timed_logs_failure_when_enabled(self, monkeypatch):
        monkeypatch.setattr("utils.timing.PERF_DEBUG", True)

        @timed
        def failing_function():
            raise RuntimeError("Intentional failure")

        with patch("utils.timing.logger") as mock_logger:
            with pytest.raises(RuntimeError):
                failing_function()

            mock_logger.debug.assert_called_once()
            call_args = mock_logger.debug.call_args[0][0]
            assert "failed after" in call_args


class TestTimingContext:
    """Tests for TimingContext class."""

    def test_timing_context_basic_usage(self):
        with TimingContext("test_operation"):
            pass  # Should not raise

    def test_timing_context_logs_when_enabled(self, monkeypatch):
        monkeypatch.setattr("utils.timing.PERF_DEBUG", True)

        with patch("utils.timing.logger") as mock_logger:
            with TimingContext("cache_build"):
                pass

            mock_logger.debug.assert_called_once()
            call_args = mock_logger.debug.call_args[0][0]
            assert "PERF:" in call_args
            assert "cache_build" in call_args
            assert "completed" in call_args

    def test_timing_context_does_not_log_when_disabled(self, monkeypatch):
        monkeypatch.setattr("utils.timing.PERF_DEBUG", False)

        with patch("utils.timing.logger") as mock_logger:
            with TimingContext("test_operation"):
                pass

            mock_logger.debug.assert_not_called()

    def test_timing_context_logs_failure(self, monkeypatch):
        monkeypatch.setattr("utils.timing.PERF_DEBUG", True)

        with patch("utils.timing.logger") as mock_logger:
            try:
                with TimingContext("failing_operation"):
                    raise ValueError("Test error")
            except ValueError:
                pass

            mock_logger.debug.assert_called_once()
            call_args = mock_logger.debug.call_args[0][0]
            assert "failed" in call_args

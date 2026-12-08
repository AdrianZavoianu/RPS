"""Tests for error handling utilities."""

import logging
from unittest.mock import patch

from utils.error_handling import (
    format_error_message,
    log_exception,
    handle_worker_error,
)


class TestFormatErrorMessage:
    """Tests for format_error_message function."""

    def test_basic_error_message(self):
        """Test formatting a basic exception."""
        error = ValueError("Invalid value")
        result = format_error_message(error)
        assert result == "ValueError: Invalid value"

    def test_with_context(self):
        """Test formatting with context."""
        error = ValueError("Invalid value")
        result = format_error_message(error, context="Loading data")
        assert result == "Loading data - ValueError: Invalid value"

    def test_without_type(self):
        """Test formatting without exception type."""
        error = ValueError("Invalid value")
        result = format_error_message(error, include_type=False)
        assert result == "Invalid value"

    def test_context_and_no_type(self):
        """Test formatting with context but without type."""
        error = ValueError("Invalid value")
        result = format_error_message(error, context="Loading data", include_type=False)
        assert result == "Loading data - Invalid value"

    def test_empty_error_message(self):
        """Test handling of empty error messages."""
        error = ValueError("")
        result = format_error_message(error)
        assert result == "ValueError"

    def test_none_error_message(self):
        """Test handling of None-like error messages."""
        error = Exception("None")
        result = format_error_message(error)
        assert result == "Exception"

    def test_custom_exception(self):
        """Test formatting custom exception types."""

        class CustomError(Exception):
            pass

        error = CustomError("Custom message")
        result = format_error_message(error)
        assert result == "CustomError: Custom message"


class TestLogException:
    """Tests for log_exception function."""

    def test_logs_error_with_context(self):
        """Test that exception is logged with context."""
        error = ValueError("Test error")

        with patch("utils.error_handling.logger") as mock_logger:
            log_exception(error, "Test context")

            mock_logger.log.assert_called_once()
            call_args = mock_logger.log.call_args
            assert call_args[0][0] == logging.ERROR
            assert "Test context" in call_args[0][1]
            assert "Test error" in call_args[0][1]
            assert call_args[1]["exc_info"] is True

    def test_logs_with_extra_context(self):
        """Test that extra context is included."""
        error = ValueError("Test error")
        extra = {"file_path": "/test/path.xlsx"}

        with patch("utils.error_handling.logger") as mock_logger:
            log_exception(error, "Test context", extra=extra)

            call_args = mock_logger.log.call_args
            assert "file_path" in call_args[1]["extra"]
            assert call_args[1]["extra"]["file_path"] == "/test/path.xlsx"

    def test_logs_with_custom_level(self):
        """Test logging at different levels."""
        error = ValueError("Test error")

        with patch("utils.error_handling.logger") as mock_logger:
            log_exception(error, "Test context", level=logging.WARNING)

            call_args = mock_logger.log.call_args
            assert call_args[0][0] == logging.WARNING

    def test_includes_error_type_in_extra(self):
        """Test that error type is included in extra."""
        error = KeyError("missing_key")

        with patch("utils.error_handling.logger") as mock_logger:
            log_exception(error, "Test context")

            call_args = mock_logger.log.call_args
            assert call_args[1]["extra"]["error_type"] == "KeyError"


class TestHandleWorkerError:
    """Tests for handle_worker_error function."""

    def test_returns_formatted_message(self):
        """Test that it returns a formatted error message."""
        error = ValueError("Invalid data")
        result = handle_worker_error(error, "Import failed")
        assert result == "Import failed - ValueError: Invalid data"

    def test_logs_exception(self):
        """Test that exception is logged."""
        error = ValueError("Invalid data")

        with patch("utils.error_handling.log_exception") as mock_log:
            handle_worker_error(error, "Import failed")
            mock_log.assert_called_once()

    def test_includes_additional_context_in_log(self):
        """Test that additional args are included in log extra."""
        error = ValueError("Invalid data")
        file_path = "/test/file.xlsx"

        with patch("utils.error_handling.log_exception") as mock_log:
            handle_worker_error(error, "Import failed", file_path)

            mock_log.assert_called_once()
            # Check positional args: (error, context, extra_dict)
            call_args = mock_log.call_args
            extra = call_args[0][2] if len(call_args[0]) > 2 else call_args.kwargs.get("extra", {})
            assert "context_0" in extra
            assert extra["context_0"] == file_path

    def test_handles_multiple_context_args(self):
        """Test handling multiple additional context arguments."""
        error = ValueError("Invalid data")

        with patch("utils.error_handling.log_exception") as mock_log:
            handle_worker_error(error, "Import failed", "arg1", "arg2", "arg3")

            mock_log.assert_called_once()
            call_args = mock_log.call_args
            extra = call_args[0][2] if len(call_args[0]) > 2 else call_args.kwargs.get("extra", {})
            assert extra["context_0"] == "arg1"
            assert extra["context_1"] == "arg2"
            assert extra["context_2"] == "arg3"

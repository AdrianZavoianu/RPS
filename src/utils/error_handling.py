"""Standardized error handling utilities.

This module provides:
1. Consistent error handling patterns for workers and UI components
2. Structured context logging for errors
3. User-friendly error message formatting

Usage in QThread workers:
    from utils.error_handling import handle_worker_error

    class MyWorker(QThread):
        error = pyqtSignal(str)

        def run(self):
            try:
                # ... do work ...
            except Exception as e:
                error_msg = handle_worker_error(e, "Import failed", self.file_path)
                self.error.emit(error_msg)

Usage in UI components:
    from utils.error_handling import format_error_message, log_exception

    try:
        # ... do work ...
    except Exception as e:
        log_exception(e, "Failed to load data")
        QMessageBox.critical(self, "Error", format_error_message(e))
"""

from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


def format_error_message(
    error: Exception,
    context: Optional[str] = None,
    include_type: bool = True,
) -> str:
    """Format an exception into a user-friendly message.

    Args:
        error: The exception that occurred
        context: Optional context describing what was being done
        include_type: Whether to include the exception type name

    Returns:
        Formatted error message suitable for display to users
    """
    error_str = str(error)

    # Handle empty error messages
    if not error_str or error_str == "None":
        error_str = type(error).__name__
        include_type = False

    # Build message
    parts = []
    if context:
        parts.append(context)

    if include_type:
        parts.append(f"{type(error).__name__}: {error_str}")
    else:
        parts.append(error_str)

    return " - ".join(parts) if len(parts) > 1 else parts[0]


def log_exception(
    error: Exception,
    context: str,
    extra: Optional[dict] = None,
    level: int = logging.ERROR,
) -> None:
    """Log an exception with structured context.

    Uses logger.exception() to include the full traceback in logs,
    but doesn't print to stdout.

    Args:
        error: The exception that occurred
        context: Description of what was being done when error occurred
        extra: Additional context to include in the log record
        level: Logging level (default ERROR)
    """
    log_extra = {"event": "error", "error_type": type(error).__name__}
    if extra:
        log_extra.update(extra)

    logger.log(level, f"{context}: {error}", extra=log_extra, exc_info=True)


def handle_worker_error(
    error: Exception,
    context: str,
    *args: Any,
) -> str:
    """Handle an error in a worker thread.

    Logs the exception with context and returns a user-friendly message.
    This is the recommended pattern for QThread workers.

    Args:
        error: The exception that occurred
        context: Description of what was being done (e.g., "Import failed")
        *args: Additional context items to include in log (e.g., file_path)

    Returns:
        Formatted error message suitable for emitting via error signal

    Example:
        try:
            # ... import logic ...
        except Exception as e:
            error_msg = handle_worker_error(e, "Import failed", self.file_path)
            self.error.emit(error_msg)
    """
    # Build extra context for logging
    extra = {}
    for i, arg in enumerate(args):
        extra[f"context_{i}"] = str(arg)

    # Log with full traceback
    log_exception(error, context, extra)

    # Return user-friendly message
    return format_error_message(error, context)


def format_failures(errors: list, limit: int = 10) -> str:
    """Text listing failed items for a dialog: a count, then up to `limit` items; "" if none."""
    if not errors:
        return ""
    lines = [f"Failed ({len(errors)}):"] + [f"  - {error}" for error in errors[:limit]]
    if len(errors) > limit:
        lines.append(f"  ... and {len(errors) - limit} more (see the log)")
    return "\n".join(lines)

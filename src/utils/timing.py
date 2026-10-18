"""Timing utilities: performance decorator, timing context, and phase timers.

Performance timing usage:
    from utils.timing import timed

    @timed
    def expensive_operation():
        # ... do work ...
        pass

    # Enable timing with: RPS_PERF_DEBUG=1
"""

from __future__ import annotations

import logging
import os
from functools import wraps
from time import perf_counter
from typing import Any, Callable, Dict, List, Optional, TypeVar

logger = logging.getLogger(__name__)

# Environment variable to enable performance timing
PERF_DEBUG = os.environ.get("RPS_PERF_DEBUG", "0") == "1"

F = TypeVar("F", bound=Callable[..., Any])


def timed(func: F) -> F:
    """Decorator to log execution time of functions.

    Only active when RPS_PERF_DEBUG=1 environment variable is set.
    Logs timing at DEBUG level to avoid noise in production.
    """

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not PERF_DEBUG:
            return func(*args, **kwargs)

        start = perf_counter()
        try:
            result = func(*args, **kwargs)
            elapsed = perf_counter() - start
            logger.debug(f"PERF: {func.__module__}.{func.__name__} took {elapsed:.3f}s")
            return result
        except Exception:
            elapsed = perf_counter() - start
            logger.debug(f"PERF: {func.__module__}.{func.__name__} failed after {elapsed:.3f}s")
            raise

    return wrapper  # type: ignore


class TimingContext:
    """Context manager for timing code blocks.

    Only active when RPS_PERF_DEBUG=1 environment variable is set.

    Example:
        with TimingContext("cache_build"):
            build_cache()
            validate_cache()
    """

    def __init__(self, name: str):
        self.name = name
        self.start: float = 0

    def __enter__(self) -> "TimingContext":
        if PERF_DEBUG:
            self.start = perf_counter()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if PERF_DEBUG:
            elapsed = perf_counter() - self.start
            status = "failed" if exc_val else "completed"
            logger.debug(f"PERF: {self.name} {status} in {elapsed:.3f}s")


class PhaseTimer:
    """Collects simple duration metrics for named phases."""

    def __init__(self, base_context: Optional[Dict[str, Any]] = None) -> None:
        self._base_context = base_context or {}
        self._entries: List[Dict[str, Any]] = []

    def as_list(self) -> List[Dict[str, Any]]:
        return list(self._entries)

    def measure(self, phase: str, extra: Optional[Dict[str, Any]] = None):
        """Context manager recording elapsed wall time for a phase."""

        class _TimerCtx:
            def __init__(self, outer: "PhaseTimer") -> None:
                self.outer = outer
                self.phase = phase
                self.extra = extra or {}
                self.start = perf_counter()

            def __enter__(self):
                return None

            def __exit__(self, exc_type, exc, tb):
                duration = perf_counter() - self.start
                entry: Dict[str, Any] = {"phase": self.phase, "duration": duration}
                entry.update(self.outer._base_context)
                if self.extra:
                    entry.update(self.extra)
                self.outer._entries.append(entry)
                return False

        return _TimerCtx(self)

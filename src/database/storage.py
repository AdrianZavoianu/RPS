"""Scoped storage: bind another data root for one operation, then restore the previous one.

The headless CLI import and tests use it; the desktop and SAS processes bind once
(`config.runtime_paths`). Engines opened inside the scope are closed on exit, so the
scope's files are released (Windows keeps open SQLite files locked).
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from config.runtime_paths import RuntimePaths, swap_paths
from database import base
from database.catalog_base import dispose_catalog_engine


@contextmanager
def use_data_root(data: Path, state: Optional[Path] = None) -> Iterator[Path]:
    """Bind `data` (and `state`, by default the same folder) as a writable root."""
    root = Path(data).resolve()
    existing_engines = set(base._project_engines)
    dispose_catalog_engine()
    previous = swap_paths(RuntimePaths(root, Path(state or root).resolve()))
    try:
        yield root
    finally:
        try:
            for path in set(base._project_engines) - existing_engines:
                base.dispose_project_engine(path)
            dispose_catalog_engine()
        finally:
            swap_paths(previous)

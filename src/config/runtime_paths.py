"""Process-lifetime paths, bound before importing storage or GUI singletons."""

from dataclasses import dataclass
from pathlib import Path
import sys


@dataclass(frozen=True)
class RuntimePaths:
    data: Path
    state: Path
    existing_only: bool = False
    read_only: bool = False


_default = Path(__file__).resolve().parents[2] / "data"
_paths = RuntimePaths(_default, _default)


def paths() -> RuntimePaths:
    return _paths


def bind_launch(data: Path, state: Path, *, read_only: bool = False) -> None:
    """A SAS process owns one job or project. Rebinding a live application is forbidden.

    `read_only` (SAS summaries) opens every SQLite database with mode=ro.
    """
    global _paths
    consumers = ("database.base", "database.catalog_base", "gui.settings_manager")
    if _paths.existing_only or any(name in sys.modules for name in consumers):
        raise RuntimeError("Launch storage must be bound before application imports")
    _paths = RuntimePaths(data.resolve(), state.resolve(), existing_only=True, read_only=read_only)


def existing_database(path: Path) -> Path:
    """Reject absent or escaped files before SQLite has a chance to create them."""
    resolved = path.resolve(strict=True)
    if not resolved.is_file() or not resolved.is_relative_to(paths().data):
        raise ValueError(f"Database is outside the bound data root: {path}")
    return resolved


def database_url(path: Path) -> str:
    if paths().existing_only:
        resolved = path.resolve()
        # SQLite URI mode=rw/ro opens an existing database, including worker sessions.
        mode = "ro" if paths().read_only else "rw"
        return f"sqlite:///{resolved.as_uri()}?mode={mode}&uri=true"
    return f"sqlite:///{path}"

"""Process-lifetime paths, bound before importing storage or GUI singletons."""

from dataclasses import dataclass
from pathlib import Path
import sys


@dataclass(frozen=True)
class RuntimePaths:
    data: Path
    state: Path
    existing_only: bool = False


_default = Path(__file__).resolve().parents[2] / "data"
_paths = RuntimePaths(_default, _default)


def paths() -> RuntimePaths:
    return _paths


def bind_launch(data: Path, state: Path) -> None:
    """A SAS process owns one job. Rebinding a live application is forbidden."""
    global _paths
    consumers = ("database.base", "database.catalog_base", "gui.settings_manager")
    if _paths.existing_only or any(name in sys.modules for name in consumers):
        raise RuntimeError("Launch storage must be bound before application imports")
    _paths = RuntimePaths(data.resolve(), state.resolve(), existing_only=True)


def existing_database(path: Path) -> Path:
    """Reject absent or escaped files before SQLite has a chance to create them."""
    resolved = path.resolve(strict=True)
    if not resolved.is_file() or not resolved.is_relative_to(paths().data):
        raise ValueError(f"Database is outside the job data root: {path}")
    return resolved


def database_url(path: Path) -> str:
    if paths().existing_only:
        resolved = path.resolve()
        # SQLite URI mode=rw opens an existing database, including worker sessions.
        return f"sqlite:///{resolved.as_uri()}?mode=rw&uri=true"
    return f"sqlite:///{path}"

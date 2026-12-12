"""Process-lifetime data and state roots.

The data root holds `catalog.db` and `projects/<slug>/<slug>.db`; it lives outside the source
checkout and project folders can be copied between machines (docs/PLAN-portable-data.md).
The state root holds machine-local settings and logs.

Resolution, on first use and never at import:
1. a SAS or CLI binding (`bind_launch`, or a storage scope for the headless import);
2. `RPS_DATA_DIR`, an absolute directory;
3. in the frozen build only, `Documents\\RPS`, refused when Documents is synced by OneDrive;
4. otherwise (a source checkout) a `DataRootNotConfigured` error naming the variable.
Standalone state is `%LOCALAPPDATA%\\RPS` on Windows, `$XDG_STATE_HOME/rps` (default
`~/.local/state/rps`) elsewhere.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import Optional

DATA_ROOT_VARIABLE = "RPS_DATA_DIR"


@dataclass(frozen=True)
class RuntimePaths:
    data: Path
    state: Path
    existing_only: bool = False
    read_only: bool = False


class DataRootNotConfigured(RuntimeError):
    """No data root was bound or configured for this process."""


_paths: Optional[RuntimePaths] = None


def paths() -> RuntimePaths:
    """The bound roots; resolved from the environment on first use."""
    global _paths
    if _paths is None:
        _paths = RuntimePaths(standalone_data_root(), standalone_state_root())
    return _paths


def bind_launch(data: Path, state: Path, *, read_only: bool = False) -> None:
    """A SAS process owns one job or project. Rebinding a live application is forbidden.

    `read_only` (SAS summaries) opens every SQLite database with mode=ro.
    """
    global _paths
    if _paths is not None:
        raise RuntimeError("Launch storage must be bound before application storage is used")
    _paths = RuntimePaths(data.resolve(), state.resolve(), existing_only=True, read_only=read_only)


def swap_paths(new: Optional[RuntimePaths]) -> Optional[RuntimePaths]:
    """Replace the bound roots and return the previous ones (storage scopes only).

    `database.storage.use_data_root` owns the engines tied to a root; call it, not this.
    """
    global _paths
    previous, _paths = _paths, new
    return previous


def standalone_data_root() -> Path:
    configured = os.environ.get(DATA_ROOT_VARIABLE)
    if configured is not None:
        root = Path(configured.strip())
        if not configured.strip() or not root.is_absolute():
            raise DataRootNotConfigured(
                f"{DATA_ROOT_VARIABLE} must be an absolute directory, not {configured!r}"
            )
        if root.exists() and not root.is_dir():
            raise DataRootNotConfigured(f"{DATA_ROOT_VARIABLE} is not a directory: {root}")
        return root
    if getattr(sys, "frozen", False):
        documents = _documents_folder()
        synced = _onedrive_root(documents)
        if synced is not None:
            raise DataRootNotConfigured(
                f"Documents ({documents}) is synced by OneDrive ({synced}), which is unsafe for "
                f"open project databases. Set {DATA_ROOT_VARIABLE} to a local folder."
            )
        return documents / "RPS"
    raise DataRootNotConfigured(
        f"{DATA_ROOT_VARIABLE} is not set. Set it to the folder that holds catalog.db and "
        f"projects\\ (in a source checkout, add {DATA_ROOT_VARIABLE}=<folder> to .env, which "
        "`pipenv run` loads)."
    )


def standalone_state_root() -> Path:
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise DataRootNotConfigured(
                "LOCALAPPDATA is not set; cannot place RPS settings and logs"
            )
        return Path(local) / "RPS"
    state_home = os.environ.get("XDG_STATE_HOME")
    base = Path(state_home) if state_home else Path.home() / ".local" / "state"
    return base / "rps"


def _documents_folder() -> Path:
    """The user's Documents folder as Windows resolves it (it may be redirected)."""
    if sys.platform != "win32":
        return Path.home() / "Documents"
    import ctypes
    from ctypes import wintypes
    import uuid

    class Guid(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    documents_id = uuid.UUID("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}")  # FOLDERID_Documents
    guid = Guid.from_buffer_copy(documents_id.bytes_le)
    buffer = ctypes.c_wchar_p()
    shell32 = ctypes.WinDLL("shell32")
    result = shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(buffer))
    try:
        if result != 0:
            raise DataRootNotConfigured(
                f"Windows did not report the Documents folder (HRESULT {result:#x}); "
                f"set {DATA_ROOT_VARIABLE}."
            )
        return Path(buffer.value)
    finally:
        ctypes.WinDLL("ole32").CoTaskMemFree(buffer)


def _onedrive_root(folder: Path) -> Optional[Path]:
    """The OneDrive root that contains `folder`, if any."""
    resolved = folder.resolve()
    for variable in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
        value = os.environ.get(variable)
        if value and resolved.is_relative_to(Path(value).resolve()):
            return Path(value)
    return None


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

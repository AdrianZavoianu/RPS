"""The identity of the running code and its dependencies (docs/PLAN-portable-data.md P5).

A result is reproducible only with the code and dependency versions that produced it. This
module states them, and says None where it cannot know: unknown is never reported as clean.

- `rps_version`: `version` in `pyproject.toml`.
- `code_commit`: the checkout's HEAD, only when that checkout holds the running source (not
  an unrelated repository above it).
- `code_dirty`: staged, unstaged or untracked changes to the code and build inputs
  (`CODE_INPUTS`); other changes in the checkout do not count.
- `lock_sha256`: SHA-256 of `Pipfile.lock` with CRLF normalised to LF, so a Windows checkout
  and Git's stored copy give one hash.
- `python_version`: the running interpreter.
- `environment_verified`: whether the Python version and every locked runtime package
  (`default`) match the lock; None when it cannot be checked (no `packaging`, frozen build).

A frozen build reads the identity its build recorded (`BUILD_IDENTITY`, written by
`RPS.spec` after verifying the build environment); its runtime environment is the bundle,
so `environment_verified` is None there.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
import hashlib
import importlib.metadata
import json
import logging
from pathlib import Path
import platform
import re
import subprocess
import sys
import tomllib
from typing import Callable, Optional

logger = logging.getLogger(__name__)

# The application folder: the checkout, or the folder holding RPS.exe in a frozen build
ROOT = Path(__file__).resolve().parents[2]
BUILD_IDENTITY = "build-identity.json"
CODE_INPUTS = ("src", "pyproject.toml", "Pipfile", "Pipfile.lock", "RPS.spec", "build.bat")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


@dataclass(frozen=True)
class CodeIdentity:
    rps_version: str
    code_commit: Optional[str]
    code_dirty: Optional[bool]
    lock_sha256: Optional[str]
    python_version: str
    environment_verified: Optional[bool]

    def as_dict(self) -> dict:
        return asdict(self)


@lru_cache(maxsize=1)
def code_identity() -> CodeIdentity:
    """The identity of this process's code, computed once."""
    if getattr(sys, "frozen", False):
        return frozen_identity(ROOT)
    return source_identity(ROOT)


def rps_version(root: Path) -> str:
    with (root / "pyproject.toml").open("rb") as source:
        return tomllib.load(source)["project"]["version"]


def source_identity(
    root: Path,
    installed: Optional[Callable[[str], Optional[str]]] = None,
) -> CodeIdentity:
    """Identity of the source tree at `root`, run by the current interpreter."""
    commit, dirty = checkout_state(root)
    lock_path = root / "Pipfile.lock"
    lock = json.loads(lock_path.read_bytes()) if lock_path.is_file() else None
    return CodeIdentity(
        rps_version=rps_version(root),
        code_commit=commit,
        code_dirty=dirty,
        lock_sha256=lock_sha256(lock_path) if lock is not None else None,
        python_version=platform.python_version(),
        environment_verified=(
            environment_matches_lock(lock, installed or _installed_version)
            if lock is not None
            else None
        ),
    )


def frozen_identity(root: Path) -> CodeIdentity:
    """The identity a frozen build recorded; unknown fields stay None when it is missing."""
    path = root / BUILD_IDENTITY
    try:
        recorded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        logger.error("Build identity unavailable (%s); results record unknown provenance", error)
        recorded = {}
    return CodeIdentity(
        rps_version=rps_version(root),
        code_commit=recorded.get("code_commit"),
        code_dirty=recorded.get("code_dirty"),
        lock_sha256=recorded.get("lock_sha256"),
        python_version=platform.python_version(),
        environment_verified=None,
    )


def write_build_identity(root: Path, target: Path) -> CodeIdentity:
    """Record the identity of the checkout being frozen; refuse an unverified environment."""
    identity = source_identity(root)
    if identity.environment_verified is not True:
        raise RuntimeError(
            "The build environment does not match Pipfile.lock (or could not be checked); "
            "run `pipenv sync --dev` and build again"
        )
    recorded = identity.as_dict()
    recorded["build_environment_verified"] = recorded.pop("environment_verified")
    target.write_text(json.dumps(recorded, indent=2), encoding="utf-8")
    return identity


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", f"safe.directory={root.as_posix()}", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    return result.stdout


def checkout_state(root: Path) -> tuple[Optional[str], Optional[bool]]:
    """(HEAD commit, dirty) of the checkout at `root`; (None, None) without one."""
    try:
        toplevel = Path(_git(root, "rev-parse", "--show-toplevel").strip())
        if toplevel.resolve() != root.resolve():
            return None, None  # an unrelated repository above the source
        commit = _git(root, "rev-parse", "HEAD").strip()
        if not COMMIT.fullmatch(commit):
            return None, None
        status = _git(root, "status", "--porcelain=v1", "--untracked-files=all", "--", *CODE_INPUTS)
    except (OSError, subprocess.SubprocessError) as error:
        logger.debug("No checkout identity for %s: %s", root, error)
        return None, None
    return commit, bool(status.strip())


def source_record(name: str, data: bytes) -> dict:
    """An import source as provenance records it: file name and SHA-256, no path."""
    return {"name": name, "sha256": hashlib.sha256(data).hexdigest()}


def file_source(path) -> dict:
    path = Path(path)
    return source_record(path.name, path.read_bytes())


def lock_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _installed_version(name: str) -> Optional[str]:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def environment_matches_lock(
    lock: dict, installed: Callable[[str], Optional[str]]
) -> Optional[bool]:
    """Whether this interpreter and the locked runtime packages match `lock`.

    None when markers cannot be evaluated (`packaging` is a development dependency).
    """
    try:
        from packaging.markers import Marker
    except ImportError:
        return None
    required = lock.get("_meta", {}).get("requires", {})
    expected_python = required.get("python_full_version")
    if expected_python is not None and expected_python != platform.python_version():
        logger.warning(
            "Python %s differs from the lock's %s", platform.python_version(), expected_python
        )
        return False
    for name, entry in lock.get("default", {}).items():
        marker = entry.get("markers")
        if marker and not Marker(marker).evaluate():
            continue
        if not entry.get("version", "").startswith("=="):
            return None  # a path, URL or VCS entry: no version to compare
        locked = entry["version"].removeprefix("==")
        actual = installed(name)
        if actual != locked:
            logger.warning("Installed %s %s differs from the lock's %s", name, actual, locked)
            return False
    return True

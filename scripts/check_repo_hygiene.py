"""Repository hygiene checks: unexpected top-level directories, tracked private data and
historical material.

Run manually or in CI. The checkout holds what git holds: project data lives under the
data root (RPS_DATA_DIR), private test workbooks under RPS_LOCAL_DATA (RPS-reference),
historical records in RPS-evidence and scratch in RPS-work, all outside the repository
(docs/adr/0002-checkout-holds-what-git-holds.md). Committed test fixtures live in
tests/resources/.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Set

ROOT = Path(__file__).resolve().parents[1]

# Directories we expect to live at the repository root.
DEFAULT_ALLOWED_DIRS: Set[str] = {
    ".claude",
    ".codex",
    ".cursor",
    ".git",
    ".github",
    ".pytest_cache",
    ".vscode",
    ".worktrees",
    "alembic",
    "build",
    "data",
    "dist",
    "docs",
    "resources",
    "scripts",
    "src",
    "tests",
}

# Tracked files that look like project data: workbooks, databases and their companions.
DATA_FILE = re.compile(
    r"\.(xlsx|xlsm|xls|csv|db|sqlite3?|db-journal|db-wal|db-shm|backup|bak)$", re.IGNORECASE
)
# Committed fixtures are the only data files allowed in the repository.
FIXTURE_ROOT = "tests/resources/"
# Historical material moved to RPS-evidence (ADR-0002); these paths must not come back.
HISTORY_PATHS = ("docs/archive",)


def _load_extra_allowed() -> Set[str]:
    """Load optional extra allowed directories from env (comma-separated)."""
    raw = os.getenv("RPS_HYGIENE_ALLOW")
    if not raw:
        return set()
    return {name.strip() for name in raw.split(",") if name.strip()}


def _find_unexpected_dirs(allowed: Iterable[str]) -> list[Path]:
    allowed_set = set(allowed)
    unexpected: list[Path] = []
    for path in ROOT.iterdir():
        if path.is_dir() and path.name not in allowed_set:
            unexpected.append(path)
    return unexpected


def tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "-c", f"safe.directory={ROOT.as_posix()}", "ls-files", "-z"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    return [name for name in result.stdout.decode("utf-8").split("\0") if name]


def find_tracked_data(paths: Iterable[str]) -> list[str]:
    """Tracked paths that hold project data: anything under data/, and data-like files
    outside the committed fixtures."""
    return [
        path
        for path in paths
        if path.startswith("data/")
        or (DATA_FILE.search(path) and not path.startswith(FIXTURE_ROOT))
    ]


def find_history_paths(root: Path) -> list[str]:
    """History folders present in the checkout, tracked or not."""
    return [path for path in HISTORY_PATHS if (root / path).exists()]


def main() -> int:
    failed = False
    allowed_dirs = DEFAULT_ALLOWED_DIRS | _load_extra_allowed()
    unexpected = _find_unexpected_dirs(allowed_dirs)
    if unexpected:
        failed = True
        print("Unexpected top-level directories detected:")
        for path in unexpected:
            print(f" - {path.name!r} ({str(path)!r})")
        print("\nRemove these or add to RPS_HYGIENE_ALLOW if intentional.")

    tracked_data = find_tracked_data(tracked_files())
    if tracked_data:
        failed = True
        print("Tracked files that look like project data:")
        for path in tracked_data:
            print(f" - {path}")
        print(
            "\nProject data belongs under RPS_DATA_DIR, private workbooks under RPS_LOCAL_DATA;"
            f" committed fixtures under {FIXTURE_ROOT}."
        )

    history = find_history_paths(ROOT)
    if history:
        failed = True
        print("Historical material in the checkout:")
        for path in history:
            print(f" - {path}")
        print("\nHistorical records belong in RPS-evidence beside the checkout (ADR-0002).")

    if failed:
        return 1
    print(
        "Repository hygiene check passed"
        " (no unexpected directories, tracked data or historical material)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Data and state root resolution (config/runtime_paths.py, docs/PLAN-portable-data.md P3)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from config import runtime_paths
from config.runtime_paths import DataRootNotConfigured

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def unbound(monkeypatch):
    """Resolve as a fresh process would; the suite's disposable binding is restored after."""
    previous = runtime_paths.swap_paths(None)
    monkeypatch.delenv("RPS_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    yield monkeypatch
    runtime_paths.swap_paths(previous)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (None, "RPS_DATA_DIR is not set"),
        ("", "must be an absolute directory"),
        ("   ", "must be an absolute directory"),
        ("relative\\data", "must be an absolute directory"),
        ("FILE", "is not a directory"),
    ],
)
def test_unusable_data_root_is_refused(unbound, tmp_path, value, message):
    if value == "FILE":
        value = str(tmp_path / "catalog.db")
        Path(value).write_text("not a folder", encoding="utf-8")
    if value is not None:
        unbound.setenv("RPS_DATA_DIR", value)
    with pytest.raises(DataRootNotConfigured, match=message):
        runtime_paths.paths()
    assert runtime_paths.swap_paths(None) is None  # nothing was bound


def test_configured_root_and_state_folder(unbound, tmp_path):
    unbound.setenv("RPS_DATA_DIR", str(tmp_path / "projects-root"))
    unbound.setattr(sys, "platform", "win32")
    unbound.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    resolved = runtime_paths.paths()
    assert resolved.data == tmp_path / "projects-root"
    assert resolved.state == tmp_path / "local" / "RPS"
    assert not resolved.existing_only and not resolved.read_only


def test_frozen_default_is_documents_unless_onedrive_syncs_it(unbound, tmp_path):
    documents = tmp_path / "Documents"
    unbound.setattr(sys, "frozen", True, raising=False)
    unbound.setattr(runtime_paths, "_documents_folder", lambda: documents)
    for variable in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
        unbound.delenv(variable, raising=False)
    assert runtime_paths.standalone_data_root() == documents / "RPS"

    unbound.setenv("OneDrive", str(tmp_path))
    with pytest.raises(DataRootNotConfigured, match="synced by OneDrive"):
        runtime_paths.standalone_data_root()
    unbound.setenv("RPS_DATA_DIR", str(tmp_path / "local-root"))  # explicit root still wins
    assert runtime_paths.standalone_data_root() == tmp_path / "local-root"


def test_launch_binding_is_refused_once_storage_is_resolved(unbound, tmp_path):
    unbound.setenv("RPS_DATA_DIR", str(tmp_path))
    runtime_paths.paths()
    with pytest.raises(RuntimeError, match="must be bound before"):
        runtime_paths.bind_launch(tmp_path, tmp_path)


CHILD = """
import json, sys
sys.path.insert(0, sys.argv[1])
from config import runtime_paths
import database.session, services.exchange_receipt, utils.logging_utils  # noqa: F401
import gui.settings_manager, gui.main_window  # noqa: F401
report = {"resolved_at_import": runtime_paths._paths is not None}
try:
    runtime_paths.paths()
except runtime_paths.DataRootNotConfigured as error:
    report["error"] = str(error)
else:
    from database.session import init_catalog_db
    from gui.settings_manager import settings
    from utils.logging_utils import setup_logging
    init_catalog_db()
    settings.plot_shading_enabled = not settings.plot_shading_enabled
    report["log"] = str(setup_logging())
print(json.dumps(report))
"""


def run_child(tmp_path: Path, data_root: str | None) -> dict:
    env = {key: value for key, value in os.environ.items() if key != "RPS_DATA_DIR"}
    env.update(QT_QPA_PLATFORM="offscreen", LOCALAPPDATA=str(tmp_path / "local"))
    if data_root is not None:
        env["RPS_DATA_DIR"] = data_root
    result = subprocess.run(
        [sys.executable, "-c", CHILD, str(ROOT / "src")],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_fresh_process_without_root_opens_nothing(tmp_path):
    report = run_child(tmp_path, None)
    assert report["resolved_at_import"] is False
    assert "RPS_DATA_DIR is not set" in report["error"]
    assert sorted(path.name for path in tmp_path.iterdir()) == []


def test_fresh_process_writes_only_to_its_roots(tmp_path):
    data = tmp_path / "data"
    report = run_child(tmp_path, str(data))
    assert report["resolved_at_import"] is False
    state = tmp_path / "local" / "RPS"
    assert Path(report["log"]) == state / "logs" / "rps.log"
    assert (data / "catalog.db").is_file()
    assert (state / "settings.json").is_file()
    assert sorted(path.name for path in data.iterdir()) == ["catalog.db"]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["data", "local"]


def test_suite_storage_is_disposable(request):
    """The suite never resolves the owner's roots (tests/conftest.py binds a temporary one)."""
    roots = runtime_paths.paths()
    disposable = request.config.rps_test_roots
    assert roots.data.is_relative_to(disposable) and roots.state.is_relative_to(disposable)
    assert os.environ["RPS_DATA_DIR"] == str(disposable / "data")

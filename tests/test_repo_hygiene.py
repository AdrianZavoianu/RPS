from importlib import util
from pathlib import Path

import pytest


def _load_hygiene_module():
    root = Path(__file__).parent.parent
    module_path = root / "scripts" / "check_repo_hygiene.py"
    spec = util.spec_from_file_location("check_repo_hygiene", module_path)
    module = util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)  # type: ignore[attr-defined]
    return module


def test_repo_hygiene_script_passes_for_current_tree():
    mod = _load_hygiene_module()
    assert mod.main() == 0


@pytest.mark.parametrize(
    ("path", "is_data"),
    [
        ("test_input/Typical NLTHA DES/711Vic_DES180_all.xlsx", True),
        ("data/settings.json", True),
        ("data/projects/tower/tower.db", True),
        ("data/rps.db.backup", True),
        ("exports/results.CSV", True),
        ("project.db-journal", True),
        ("tests/resources/nltha/global_trimmed.xlsx", False),
        ("tests/resources/result_package/typical-des-v0.json", False),
        ("src/database/base.py", False),
        ("docs/README.md", False),
    ],
)
def test_tracked_project_data_is_reported(path, is_data):
    mod = _load_hygiene_module()
    assert mod.find_tracked_data([path]) == ([path] if is_data else [])


def test_history_folder_in_checkout_is_reported(tmp_path):
    mod = _load_hygiene_module()
    (tmp_path / "docs").mkdir()
    assert mod.find_history_paths(tmp_path) == []
    (tmp_path / "docs" / "archive").mkdir()
    assert mod.find_history_paths(tmp_path) == ["docs/archive"]

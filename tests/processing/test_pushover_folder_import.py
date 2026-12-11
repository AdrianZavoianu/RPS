"""A pushover import runs its importers in a fixed order and survives a failed one (plan R16).

Every importer is replaced by a stub that records what it was given; the real classes are
covered by their own tests and by the R16 real-workbook comparison.
"""

from dataclasses import replace
from pathlib import Path

import pytest

from processing.pushover import pushover_folder
from processing.pushover.pushover_folder import import_pushover_results

RESULT_SET_ID = 42
CASES_X = ["Push X+"]
CASES_Y = ["Push Y+"]
FILES = {
    "global_files": [Path("global.xlsx")],
    "wall_files": [Path("walls.xlsx")],
    "column_files": [Path("cols_a.xlsx"), Path("cols_b.xlsx")],
    "beam_files": [Path("beams.xlsx")],
    "brace_files": [Path("braces.xlsx")],
    "reaction_files": [Path("piles.xlsx")],
    "soil_pressure_files": [Path("soil.xlsx")],
}
EXPECTED_CALLS = [
    ("PushoverGlobalImporter", "global.xlsx"),
    ("PushoverWallImporter", "walls.xlsx"),
    ("PushoverColumnImporter", "cols_a.xlsx"),
    ("PushoverColumnImporter", "cols_b.xlsx"),
    ("PushoverColumnShearImporter", "cols_a.xlsx"),
    ("PushoverColumnShearImporter", "cols_b.xlsx"),
    ("PushoverBeamImporter", "beams.xlsx"),
    ("PushoverBraceImporter", "braces.xlsx"),
    ("PushoverJointImporter", "global.xlsx"),
    ("PushoverSoilPressureImporter", "soil.xlsx"),
    ("PushoverVertDisplacementImporter", "global.xlsx"),
    ("PushoverJointReactionsImporter", "piles.xlsx"),
]
EXPECTED_PROGRESS = [
    "Importing global results...",
    "Global: step",
    "Importing wall results...",
    "Walls: step",
    "Importing column rotations...",
    "Column Rotations: step",
    "Column Rotations: step",
    "Importing column shears...",
    "Column Shears: step",
    "Column Shears: step",
    "Importing beam results...",
    "Beams: step",
    "Importing brace axial forces...",
    "Braces: step",
    "Importing joint displacements...",
    "Joints: step",
    "Importing soil pressures...",
    "Soil Pressures: step",
    "Importing vertical displacements...",
    "Vert Displ: step",
    "Importing joint reactions...",
    "Joint Reactions: step",
]


class _Session:
    def __init__(self, log):
        self.log = log

    def commit(self):
        self.log.append("commit")

    def rollback(self):
        self.log.append("rollback")

    def close(self):
        self.log.append("close")


@pytest.fixture
def stubs(monkeypatch):
    calls = []
    failing = set()
    extra_stats = {}  # importer name -> keys it adds to its stats

    def stub(name):
        class Stub:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def import_all(self):
                kwargs = self.kwargs
                if name == "PushoverGlobalImporter":
                    files = kwargs["valid_files"]
                    assert kwargs["result_set_name"] == "PUSH"
                else:
                    files = [kwargs["file_path"]]
                    assert kwargs["result_set_id"] == RESULT_SET_ID
                assert kwargs["project_id"] == 7
                assert list(kwargs["selected_load_cases_x"]) == CASES_X
                assert list(kwargs["selected_load_cases_y"]) == CASES_Y
                kwargs["progress_callback"]("step", 1, 100)
                for path in files:
                    calls.append((name, Path(path).name))
                if (name, Path(files[0]).name) in failing:
                    raise ValueError("unreadable sheet")
                return {"rows": 1, "errors": [], **extra_stats.get(name, {})}

        return Stub

    monkeypatch.setattr(pushover_folder, "PushoverGlobalImporter", stub("PushoverGlobalImporter"))
    monkeypatch.setattr(
        pushover_folder,
        "ensure_pushover_result_set",
        lambda session, project_id, name: type("ResultSet", (), {"id": RESULT_SET_ID})(),
    )
    steps = tuple(
        replace(step, importer=stub(step.importer.__name__))
        for step in pushover_folder.IMPORT_STEPS
    )
    monkeypatch.setattr(pushover_folder, "IMPORT_STEPS", steps)
    return calls, failing, extra_stats


def _run(files):
    """Run a pushover import; returns (outcome, progress messages, session log)."""
    log, progress, outcome = [], [], {}
    try:
        outcome["stats"] = import_pushover_results(
            session_factory=lambda: _Session(log),
            project_id=7,
            folder_path=Path("."),
            result_set_name="PUSH",
            files=files,
            selected_load_cases_x=CASES_X,
            selected_load_cases_y=CASES_Y,
            progress=lambda message, current, total: progress.append(message),
        )
    except Exception as exc:  # recorded so a test can assert there was none
        outcome["error"] = str(exc)
    return outcome, progress, log


def test_importers_run_in_order(stubs):
    calls, _, _ = stubs

    outcome, progress, log = _run(FILES)

    assert calls == EXPECTED_CALLS
    assert progress == EXPECTED_PROGRESS
    assert outcome == {"stats": {"rows": 12, "errors": [], "result_set_id": RESULT_SET_ID}}
    assert log[-2:] == ["commit", "close"]


def test_a_failed_importer_is_reported_and_the_rest_still_run(stubs):
    calls, failing, _ = stubs
    failing.add(("PushoverColumnImporter", "cols_a.xlsx"))

    outcome, _, _ = _run(FILES)

    assert calls == EXPECTED_CALLS
    assert outcome["stats"]["errors"] == ["Column rotations (cols_a.xlsx): unreadable sheet"]
    assert outcome["stats"]["rows"] == 11


def test_families_without_files_are_skipped(stubs):
    calls, _, _ = stubs
    files = {key: [] for key in FILES}
    files["soil_pressure_files"] = [Path("soil.xlsx")]

    outcome, progress, _ = _run(files)

    assert calls == [("PushoverSoilPressureImporter", "soil.xlsx")]
    assert progress == ["Importing soil pressures...", "Soil Pressures: step"]
    assert outcome == {"stats": {"rows": 1, "errors": [], "result_set_id": RESULT_SET_ID}}


def test_the_result_set_id_is_reported_once_not_summed(stubs):
    """Column and beam importers both report the set's id; the outcome names that set."""
    _, _, extra_stats = stubs
    for name in ("PushoverColumnImporter", "PushoverBeamImporter"):
        extra_stats[name] = {"result_set_id": RESULT_SET_ID}

    outcome, _, _ = _run(FILES)

    assert outcome["stats"]["result_set_id"] == RESULT_SET_ID
    assert outcome["stats"]["rows"] == 12


def test_an_importer_naming_another_result_set_fails_the_import(stubs):
    _, _, extra_stats = stubs
    extra_stats["PushoverBeamImporter"] = {"result_set_id": RESULT_SET_ID + 1}

    outcome, _, log = _run(FILES)

    assert outcome["error"] == (
        f"Beams (beams.xlsx) imported into result set {RESULT_SET_ID + 1}, not {RESULT_SET_ID}"
    )
    assert "commit" not in log

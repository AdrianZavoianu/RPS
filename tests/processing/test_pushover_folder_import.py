"""A pushover import runs its importers in a fixed order and survives a failed one (plan R16).

Every importer is replaced by a stub that records what it was given; the real classes are
covered by their own tests and by the R16 real-workbook comparison.
"""

from pathlib import Path

import pytest

from processing.pushover import (
    pushover_beam_importer,
    pushover_brace_importer,
    pushover_column_importer,
    pushover_column_shear_importer,
    pushover_global_importer,
    pushover_joint_importer,
    pushover_joint_reactions_importer,
    pushover_soil_pressure_importer,
    pushover_vert_displacement_importer,
    pushover_wall_importer,
)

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
IMPORTERS = {
    pushover_wall_importer: "PushoverWallImporter",
    pushover_column_importer: "PushoverColumnImporter",
    pushover_column_shear_importer: "PushoverColumnShearImporter",
    pushover_beam_importer: "PushoverBeamImporter",
    pushover_brace_importer: "PushoverBraceImporter",
    pushover_joint_importer: "PushoverJointImporter",
    pushover_soil_pressure_importer: "PushoverSoilPressureImporter",
    pushover_vert_displacement_importer: "PushoverVertDisplacementImporter",
    pushover_joint_reactions_importer: "PushoverJointReactionsImporter",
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
                return {"rows": 1, "errors": []}

        return Stub

    monkeypatch.setattr(
        pushover_global_importer, "PushoverGlobalImporter", stub("PushoverGlobalImporter")
    )
    monkeypatch.setattr(
        pushover_global_importer,
        "ensure_pushover_result_set",
        lambda session, project_id, name: type("ResultSet", (), {"id": RESULT_SET_ID})(),
    )
    for module, name in IMPORTERS.items():
        monkeypatch.setattr(module, name, stub(name))
    return calls, failing


def _run(files):
    """Run a pushover import through the import worker; returns (outcome, progress, session log)."""
    from gui.dialogs.import_.pushover_global_import_workers import PushoverImportWorker

    log, progress, outcome = [], [], {}
    worker = PushoverImportWorker(
        project_id=7,
        session_factory=lambda: _Session(log),
        folder_path=Path("."),
        result_set_name="PUSH",
        global_files=files["global_files"],
        wall_files=files["wall_files"],
        column_files=files["column_files"],
        beam_files=files["beam_files"],
        brace_files=files["brace_files"],
        selected_load_cases_x=CASES_X,
        selected_load_cases_y=CASES_Y,
        reaction_files=files["reaction_files"],
        soil_pressure_files=files["soil_pressure_files"],
    )
    worker.progress.connect(lambda message, current, total: progress.append(message))
    worker.finished.connect(lambda stats: outcome.update(stats=stats))
    worker.error.connect(lambda message: outcome.update(error=message))
    worker.run()
    return outcome, progress, log


def test_importers_run_in_order(stubs):
    calls, _ = stubs

    outcome, progress, log = _run(FILES)

    assert calls == EXPECTED_CALLS
    assert progress == EXPECTED_PROGRESS
    assert outcome == {"stats": {"rows": 12, "errors": []}}
    assert log[-2:] == ["commit", "close"]


def test_a_failed_importer_is_reported_and_the_rest_still_run(stubs):
    calls, failing = stubs
    failing.add(("PushoverColumnImporter", "cols_a.xlsx"))

    outcome, _, _ = _run(FILES)

    assert calls == EXPECTED_CALLS
    assert outcome["stats"]["errors"] == ["Column rotations (cols_a.xlsx): unreadable sheet"]
    assert outcome["stats"]["rows"] == 11


def test_families_without_files_are_skipped(stubs):
    calls, _ = stubs
    files = {key: [] for key in FILES}
    files["soil_pressure_files"] = [Path("soil.xlsx")]

    outcome, progress, _ = _run(files)

    assert calls == [("PushoverSoilPressureImporter", "soil.xlsx")]
    assert progress == ["Importing soil pressures...", "Soil Pressures: step"]
    assert outcome == {"stats": {"rows": 1, "errors": []}}

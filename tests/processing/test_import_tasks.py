"""Tests for import task orchestration and stats aggregation."""

from __future__ import annotations

from pathlib import Path

from processing.data_importer import DataImporter
from processing.import_tasks import DEFAULT_IMPORT_TASKS, ImportTask
from processing.import_stats import ImportStatsAggregator


class DummyTimer:
    def measure(self, *args, **kwargs):
        class _Ctx:
            def __enter__(self_inner):
                return None

            def __exit__(self_inner, exc_type, exc, tb):
                return False

        return _Ctx()


class ImporterHarness:
    """Minimal object reusing DataImporter helpers for testing."""

    _run_import_tasks = DataImporter._run_import_tasks

    def __init__(self):
        self.result_types = None
        self._phase_timer = DummyTimer()
        self._import_tasks = ()
        self.available = set()
        self.calls: list[str] = []
        self.file_path = Path("test.xlsx")

    def _should_import(self, label: str) -> bool:  # pragma: no cover - simple passthrough
        return True

    def _sheet_available(self, sheet_name: str) -> bool:
        return sheet_name in self.available

    def _run_task(self, task, session, project_id: int):
        self.calls.append(task.label)
        return {"drifts": 2}


def test_run_import_tasks_skips_when_sheet_missing():
    harness = ImporterHarness()
    harness._import_tasks = (
        ImportTask(
            label="Fake", importer="global", method="m", phase="fake", sheets=("Story Drifts",)
        ),
    )
    harness.available = set()
    stats = {"drifts": 0, "errors": []}

    harness._run_import_tasks(None, 1, stats)

    assert harness.calls == []
    assert stats["drifts"] == 0


def test_run_import_tasks_updates_stats_when_handler_runs():
    harness = ImporterHarness()
    harness._import_tasks = (
        ImportTask(
            label="Fake",
            importer="global",
            method="m",
            phase="fake",
            sheets=(),
            require_all_sheets=False,
        ),
    )
    harness.available = {"anything"}
    stats = {"drifts": 0, "errors": []}

    harness._run_import_tasks(None, 1, stats)

    assert harness.calls == ["Fake"]
    assert stats["drifts"] == 2


def test_import_stats_aggregator_merges_numeric_and_errors():
    aggregator = ImportStatsAggregator()
    aggregator.merge({"drifts": 3, "project": "Tower"})
    aggregator.extend_errors(["file1: boom"])
    aggregator.merge({"drifts": 2, "accelerations": 5})

    data = aggregator.as_dict()

    assert data["drifts"] == 5
    assert data["accelerations"] == 5
    assert "errors" in data


def _reader(task):
    return (task.importer, task.method)


def test_floor_and_joint_displacements_use_distinct_readers():
    """The shared ETABS sheet must feed both global and per-joint imports."""
    tasks = {task.label: task for task in DEFAULT_IMPORT_TASKS}

    assert _reader(tasks["Floors Displacements"]) == ("global", "import_joint_displacements")
    assert _reader(tasks["Joint Displacements"]) == ("foundation", "import_joint_displacements")


def test_every_task_names_an_existing_importer_method():
    from processing.element_importer import ElementImporter
    from processing.foundation_importer import FoundationImporter
    from processing.global_importer import GlobalImporter

    importers = {
        "global": GlobalImporter,
        "element": ElementImporter,
        "foundation": FoundationImporter,
    }
    for task in DEFAULT_IMPORT_TASKS:
        assert callable(getattr(importers[task.importer], task.method, None)), task.label


def test_shared_hinge_sheet_has_independent_beam_wall_and_brace_tasks():
    tasks = {task.label: task for task in DEFAULT_IMPORT_TASKS}

    assert tasks["Beam Rotations"].sheets == ("Hinge States",)
    assert tasks["Wall Shear Hinges"].sheets == ("Hinge States",)
    assert tasks["Brace Axial Hinges"].sheets == ("Hinge States",)
    readers = {
        _reader(tasks["Beam Rotations"]),
        _reader(tasks["Wall Shear Hinges"]),
        _reader(tasks["Brace Axial Hinges"]),
    }
    assert len(readers) == 3

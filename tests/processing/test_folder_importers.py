"""Tests confirming folder importers aggregate stats correctly."""

from __future__ import annotations

import types

from processing.base_importer import BaseImporter
from processing.folder_importer import EnhancedFolderImporter
from processing.data_importer import DataImporter
from processing.import_preparation import FilePrescanSummary, PrescanResult
from processing.import_stats import ImportIssue
from processing.import_tasks import DEFAULT_IMPORT_TASKS


class DummySession:
    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass

    def execute(self, statement):
        pass

    def query(self, *args, **kwargs):
        class DummyQuery:
            def filter(self, *args, **kwargs):
                return self

            def filter_by(self, *args, **kwargs):
                return self

            def first(self):
                return types.SimpleNamespace(id=1)

            def all(self):
                return []

        return DummyQuery()


def _dummy_session_factory():
    return DummySession()


def _patch_repositories(monkeypatch, module_prefix: str):
    class DummyLoadCaseRepo:
        def __init__(self, session):
            pass

        def get_by_project(self, project_id):
            return [1, 2]

    class DummyStoryRepo:
        def __init__(self, session):
            pass

        def get_by_project(self, project_id):
            return [1]

    monkeypatch.setattr(f"{module_prefix}.LoadCaseRepository", DummyLoadCaseRepo)
    monkeypatch.setattr(f"{module_prefix}.StoryRepository", DummyStoryRepo)


def test_enhanced_folder_importer_shares_aggregator(tmp_path, monkeypatch):
    folder = tmp_path / "enhanced"
    folder.mkdir()
    file1 = folder / "file1.xlsx"
    file1.write_text("", encoding="utf-8")

    class StubSelectiveImporter:
        def __init__(self, file_path, *args, **kwargs):
            self.file_path = file_path
            self.result_set_id = 1

        def import_all(self, session):
            return {
                "project": "Tower",
                "project_id": 1,
                "result_set_id": 1,
                "displacements": 4,
                "errors": ["resolved"],
                "phase_timings": [{"phase": "dummy", "duration": 0.1}],
            }

    monkeypatch.setattr(
        "processing.folder_importer.DataImporter",
        StubSelectiveImporter,
    )
    _patch_repositories(monkeypatch, "processing.folder_importer")

    def fake_prescan(self):
        return PrescanResult(
            file_load_cases={file1.name: {"Story Drifts": ["LC1"]}},
            file_summaries={
                file1.name: FilePrescanSummary(
                    load_cases_by_sheet={"Story Drifts": ["LC1"]},
                    available_sheets={"Story Drifts"},
                    foundation_joints=[],
                    unrecognised_sheets=[],
                )
            },
            files_scanned=1,
        )

    monkeypatch.setattr(EnhancedFolderImporter, "_prescan", fake_prescan)

    importer = EnhancedFolderImporter(
        folder_path=str(folder),
        project_name="Tower",
        result_set_name="DES",
        session_factory=_dummy_session_factory,
        selected_load_cases={"LC1"},
    )

    stats = importer.import_all()

    assert stats.files_processed == 1
    assert stats.record_counts == {"displacements": 4}
    assert stats.errors == [ImportIssue("file1.xlsx", None, "resolved")]


def test_enhanced_folder_importer_allows_load_cases_by_result_type_task(tmp_path):
    folder = tmp_path / "enhanced_task_scope"
    folder.mkdir()

    importer = EnhancedFolderImporter(
        folder_path=str(folder),
        project_name="Tower",
        result_set_name="DES",
        session_factory=_dummy_session_factory,
        selected_load_cases={"LC1"},
    )

    allowed_by_task = importer._get_allowed_load_cases_by_task(
        file_name="file1.xlsx",
        file_sheets={
            "Story Drifts": ["LC1"],
            "Story Forces": ["LC1"],
        },
        selected_load_cases={"LC1"},
        resolution={},
        already_imported={"Story Drifts": {"LC1"}},
    )

    assert "Story Drifts" not in allowed_by_task
    assert allowed_by_task["Story Forces"] == {"LC1"}


def test_a_task_missing_from_the_load_case_scope_imports_nothing():
    """A filtered import never falls back to the workbook's other tasks' load cases."""
    tasks = {task.label: task for task in DEFAULT_IMPORT_TASKS}
    built = []
    importer = DataImporter.__new__(DataImporter)
    importer.allowed_load_cases_by_task = {"Story Forces": {"LC1"}}
    importer.file_summary = None
    importer._imported_scope = {}
    importer._build_importer = lambda task, session, project_id, allowed: built.append(
        (task.label, allowed)
    ) or types.SimpleNamespace(**{task.method: lambda: {"forces": 1}})

    assert importer._run_task(tasks["Story Drifts"], None, 1) == {}
    assert importer._run_task(tasks["Story Forces"], None, 1) == {"forces": 1}
    assert built == [("Story Forces", {"LC1"})]
    assert importer._imported_scope == {"Story Forces": ["LC1"]}  # provenance scope


def test_enhanced_folder_importer_reads_nested_existing_resolution(tmp_path):
    folder = tmp_path / "enhanced_nested_resolution"
    folder.mkdir()

    importer = EnhancedFolderImporter(
        folder_path=str(folder),
        project_name="Tower",
        result_set_name="DES",
        session_factory=_dummy_session_factory,
        selected_load_cases={"LC1"},
        existing_data_resolution={
            "LC1": {
                "Story Drifts": "keep",
                "Story Forces": "replace",
            }
        },
    )

    assert importer._existing_data_action("LC1", "Story Drifts") == "keep"
    assert importer._existing_data_action("LC1", "Story Forces") == "replace"


def test_result_types_normalized_and_matched_case_insensitively():
    importer = BaseImporter(
        result_types=[" Story Drifts ", "PIER FORCES", "", "   "],
        session_factory=_dummy_session_factory,
    )

    assert importer.result_types == {"story drifts", "pier forces"}
    assert importer._should_import("Story Drifts")
    assert importer._should_import("  pier forces  ")
    assert not importer._should_import("Story Forces")


def test_empty_result_types_selection_imports_everything():
    for empty in (None, [], ["", "   "]):
        importer = BaseImporter(result_types=empty, session_factory=_dummy_session_factory)

        assert importer.result_types is None
        assert importer._should_import("Story Drifts")
        assert importer._should_import("Anything At All")

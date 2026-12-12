"""A failed workbook in a folder import cannot lose existing results (plan R8).

Each workbook commits on its own, caches included. A project is seeded from one Story Drifts
workbook (LC1, LC2). A second folder import replaces LC1 with new values while a failure is
injected after the replacement delete, during the insert, or during cache generation; the
reopened database must hold the seeded rows and cache. A clean retry then replaces LC1 without
duplicates, and in a three-workbook folder a failing middle workbook leaves the other two
imported. Synthetic workbooks in the ETABS layout.

Provenance (plan P6): each committed workbook has exactly one `result_materializations` event,
written in its transaction; every failure above leaves no event, a failed event write rolls the
workbook back, and an older database gains the empty table on open with nothing backfilled.
"""

from __future__ import annotations

import hashlib
import sqlite3

import pytest
from openpyxl import Workbook

from database.base import dispose_project_engine
from database.models import (
    GlobalResultsCache,
    LoadCase,
    ResultMaterialization,
    ResultSet,
    Story,
    StoryDrift,
)
from database.repositories import MaterializationRepository
from database.repositories.story import StoryDriftDataRepository
from processing import cache_builder
from processing.folder_importer import EnhancedFolderImporter
from processing.data_importer import DataImporter
from services.data_access import DataAccessService
from services.project_service import ensure_project_context

STORIES = ["L2", "L1"]
HEADERS = ["Story", "Output Case", "Case Type", "Step Type", "Direction", "Drift", "Drift/"]
HEADERS += ["Label", "X", "Y", "Z"]


def _write_drifts(path, drift_by_case):
    """One Story Drifts sheet: Max/Min rows per story, case and direction."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Story Drifts"
    sheet.append(["TABLE:  Story Drifts"])
    sheet.append(HEADERS)
    sheet.append([""] * 5 + [None] + [""] * 2 + ["m", "m", "m"])
    for story_index, story in enumerate(STORIES):
        for case, drift in drift_by_case.items():
            value = drift * (story_index + 1)
            for step in ("Max", "Min"):
                for direction in ("X", "Y"):
                    sheet.append(
                        [story, case, "NonDirHist", step, direction, value, "", "1", 0, 0, 0]
                    )
    workbook.save(path)
    workbook.close()


def _folder(tmp_path, name, workbooks):
    folder = tmp_path / name
    folder.mkdir()
    for file_name, drift_by_case in workbooks.items():
        _write_drifts(folder / file_name, drift_by_case)
    return folder


def _import(context, folder, resolution=None):
    return EnhancedFolderImporter(
        folder_path=str(folder),
        project_name=context.name,
        result_set_name="DES",
        session_factory=context.session_factory(),
        existing_data_resolution=resolution,
    ).import_all()


def _events(session):
    """Recorded imports: operation, outcome, scope and source files, oldest first."""
    return [
        (row.operation, row.outcome, row.scope, row.sources)
        for row in session.query(ResultMaterialization).order_by(ResultMaterialization.id)
    ]


def _source(folder, name):
    return {"name": name, "sha256": hashlib.sha256((folder / name).read_bytes()).hexdigest()}


def _snapshot(context):
    """Drift rows, drift cache and import events, keyed by names so ids do not matter."""
    with context.session() as session:
        stories = {story.id: story.name for story in session.query(Story)}
        cases = {case.id: case.name for case in session.query(LoadCase)}
        drifts = sorted(
            (stories[row.story_id], cases[row.load_case_id], row.direction, row.drift)
            for row in session.query(StoryDrift)
        )
        cache = sorted(
            (row.result_type, stories[row.story_id], sorted(row.results_matrix.items()))
            for row in session.query(GlobalResultsCache)
        )
        events = _events(session)
    return {"drifts": drifts, "cache": cache, "events": events}


@pytest.fixture
def seeded(isolated_application_storage, tmp_path):
    isolated_application_storage("folder")
    context = ensure_project_context("Folder Transaction")
    seed = _folder(tmp_path, "seed", {"A.xlsx": {"LC1": 0.001, "LC2": 0.002}})
    stats = _import(context, seed)
    assert stats.errors == [] and stats.files_processed == 1
    before = _snapshot(context)
    assert len(before["drifts"]) == 8 and before["cache"]
    [(operation, outcome, _, sources)] = before["events"]
    assert (operation, outcome) == ("nltha_import", "complete")
    assert sources == f'[{{"name": "A.xlsx", "sha256": "{_source(seed, "A.xlsx")["sha256"]}"}}]'
    replacement = _folder(tmp_path, "replace", {"A2.xlsx": {"LC1": 0.005}})
    return context, before, replacement


REPLACE_LC1 = {"LC1": {"Story Drifts": "replace"}}
_run_task = DataImporter._run_task


def _fail_story_drifts(message):
    """A task runner whose Story Drifts reader fails; the other tasks run normally."""

    def run_task(self, task, session, project_id):
        if task.label == "Story Drifts":
            raise RuntimeError(message)
        return _run_task(self, task, session, project_id)

    return run_task


def test_failure_after_replacement_delete_keeps_old_rows(seeded, monkeypatch):
    context, before, replacement = seeded

    monkeypatch.setattr(DataImporter, "_run_task", _fail_story_drifts("injected reader failure"))
    stats = _import(context, replacement, REPLACE_LC1)

    assert stats.files_processed == 0
    assert any("injected reader failure" in error.message for error in stats.errors)
    assert _snapshot(context) == before


def test_failure_during_insert_keeps_old_rows(seeded, monkeypatch):
    context, before, replacement = seeded
    insert = StoryDriftDataRepository.bulk_create

    def insert_then_fail(self, drifts):
        insert(self, drifts)
        raise RuntimeError("injected insert failure")

    monkeypatch.setattr(StoryDriftDataRepository, "bulk_create", insert_then_fail)
    stats = _import(context, replacement, REPLACE_LC1)

    assert stats.files_processed == 0
    assert any("injected insert failure" in error.message for error in stats.errors)
    assert _snapshot(context) == before


def test_cache_failure_rolls_back_its_workbook(seeded, monkeypatch):
    context, before, replacement = seeded

    def fail(self):
        raise RuntimeError("injected cache failure")

    monkeypatch.setattr(cache_builder.CacheBuilder, "generate_all", fail)
    stats = _import(context, replacement, REPLACE_LC1)

    assert stats.files_processed == 0
    assert any("injected cache failure" in error.message for error in stats.errors)
    assert _snapshot(context) == before


def test_retry_after_failure_replaces_without_duplicates(seeded, monkeypatch):
    context, before, replacement = seeded
    with monkeypatch.context() as patch:
        patch.setattr(DataImporter, "_run_task", _fail_story_drifts("once"))
        _import(context, replacement, REPLACE_LC1)

    stats = _import(context, replacement, REPLACE_LC1)

    assert stats.errors == [] and stats.files_processed == 1
    after = _snapshot(context)
    expected = [row for row in before["drifts"] if row[1] == "LC2"] + [
        (story, "LC1", direction, 0.005 * (index + 1))
        for index, story in enumerate(STORIES)
        for direction in ("X", "Y")
    ]
    assert after["drifts"] == sorted(expected)
    assert after["cache"] != before["cache"]


def test_failed_middle_workbook_leaves_the_others_imported(
    isolated_application_storage, tmp_path, monkeypatch
):
    isolated_application_storage("three")
    context = ensure_project_context("Three Workbooks")
    folder = _folder(
        tmp_path,
        "workbooks",
        {"A.xlsx": {"LCA": 0.001}, "B.xlsx": {"LCB": 0.002}, "C.xlsx": {"LCC": 0.003}},
    )
    original = DataImporter._run_task

    def fail_for_b(self, task, session, project_id):
        stats = original(self, task, session, project_id)
        if task.label == "Story Drifts" and self.file_path.name == "B.xlsx":
            raise RuntimeError("injected failure in B")
        return stats

    monkeypatch.setattr(DataImporter, "_run_task", fail_for_b)
    stats = _import(context, folder)

    assert stats.files_processed == 2
    assert [error.file for error in stats.errors] == ["B.xlsx"]
    snapshot = _snapshot(context)
    assert {case for _, case, _, _ in snapshot["drifts"]} == {"LCA", "LCC"}
    assert len(snapshot["drifts"]) == 8
    with context.session() as session:
        assert {case.name for case in session.query(LoadCase)} == {"LCA", "LCC"}
    cached_cases = {key.split("_")[0] for _, _, matrix in snapshot["cache"] for key, _ in matrix}
    assert cached_cases == {"LCA", "LCC"}


def test_failed_event_write_rolls_back_its_workbook(seeded, monkeypatch):
    context, before, replacement = seeded

    def refuse(self, **_kwargs):
        raise RuntimeError("injected event failure")

    monkeypatch.setattr(MaterializationRepository, "record", refuse)
    stats = _import(context, replacement, REPLACE_LC1)

    assert stats.files_processed == 0
    assert any("injected event failure" in error.message for error in stats.errors)
    assert _snapshot(context) == before


def test_replacement_is_recorded_as_a_second_event(seeded):
    context, before, replacement = seeded

    _import(context, replacement, REPLACE_LC1)

    events = _snapshot(context)["events"]
    assert events[0] == before["events"][0]
    operation, outcome, scope, sources = events[1]
    assert (operation, outcome) == ("nltha_import", "complete")
    assert scope == '{"load_cases_by_family": {"Story Drifts": ["LC1"]}}'
    assert (
        sources
        == f'[{{"name": "A2.xlsx", "sha256": "{_source(replacement, "A2.xlsx")["sha256"]}"}}]'
    )


def test_an_older_database_shows_not_recorded_and_records_new_imports(seeded):
    """A database written before P6 gains the empty table on open; nothing is backfilled."""
    context, before, replacement = seeded
    dispose_project_engine(context.db_path)
    with sqlite3.connect(context.db_path) as connection:
        connection.execute("DROP TABLE result_materializations")
    dispose_project_engine(context.db_path)

    with context.session() as session:
        result_set_id = session.query(ResultSet).filter_by(name="DES").one().id
    history = DataAccessService(context.session_factory()).get_result_set_history(result_set_id)

    assert history.events == [] and history.orphaned == 0
    assert {k: v for k, v in _snapshot(context).items() if k != "events"} == {
        k: v for k, v in before.items() if k != "events"
    }

    _import(context, replacement, REPLACE_LC1)
    history = DataAccessService(context.session_factory()).get_result_set_history(result_set_id)
    assert [event.sources[0]["name"] for event in history.events] == ["A2.xlsx"]

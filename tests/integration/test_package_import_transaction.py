"""A failed package import leaves only pre-import rows (plan R7).

Failures are injected into the OPS pilot import: on the first drift insert (after all metadata
was written) and while metadata is still being written. Either way the project database must
hold the project row and nothing from the package, provenance events included (plan P6).
"""

import hashlib
import json
from pathlib import Path

import pytest

from database.models import (
    Element,
    LoadCase,
    Project,
    ResultCategory,
    ResultMaterialization,
    ResultSet,
    Story,
    StoryDrift,
)
from services import import_database_json, import_metadata
from services.import_models import ImportProjectExcelOptions
from services.import_service import ImportService
from services.project_service import get_project_context

FIXTURE = Path(__file__).resolve().parents[2] / "tests/resources/result_package/ops-pilot-v0.xlsx"
# The package's own digest (its document field), kept as the producer stated it
PACKAGE_DIGEST = "37bf340642ce48b5559f19f2fcc256090b32a9aa9b86b88f1620126e55f0a675"
PAYLOAD_MODELS = (
    ResultSet,
    ResultCategory,
    LoadCase,
    Story,
    Element,
    StoryDrift,
    ResultMaterialization,
)


def _payload_row_counts(project_name):
    context = get_project_context(project_name)
    with context.session() as session:
        projects = session.query(Project).count()
        payload = {model.__name__: session.query(model).count() for model in PAYLOAD_MODELS}
    return projects, payload


def _ops_project_name():
    return ImportService().preview_import(FIXTURE).project_name


def test_failure_on_first_result_insert_leaves_no_payload(
    isolated_application_storage, monkeypatch
):
    isolated_application_storage("drift-failure")

    def refuse(**_kwargs):
        raise RuntimeError("injected drift insert failure")

    monkeypatch.setattr(import_database_json, "StoryDrift", refuse)

    with pytest.raises(RuntimeError, match="injected drift insert failure"):
        ImportService().import_project_excel(ImportProjectExcelOptions(FIXTURE))

    projects, payload = _payload_row_counts(_ops_project_name())
    assert projects == 1
    assert payload == {model.__name__: 0 for model in PAYLOAD_MODELS}


def test_failure_during_metadata_leaves_no_payload(isolated_application_storage, monkeypatch):
    isolated_application_storage("metadata-failure")

    class RefusingStoryRepository(import_metadata.StoryRepository):
        def create(self, **_kwargs):
            raise RuntimeError("injected story insert failure")

    monkeypatch.setattr(import_metadata, "StoryRepository", RefusingStoryRepository)

    with pytest.raises(RuntimeError, match="injected story insert failure"):
        ImportService().import_project_excel(ImportProjectExcelOptions(FIXTURE))

    projects, payload = _payload_row_counts(_ops_project_name())
    assert projects == 1
    assert payload == {model.__name__: 0 for model in PAYLOAD_MODELS}


def test_successful_import_commits_everything(isolated_application_storage):
    isolated_application_storage("success")
    context = ImportService().import_project_excel(ImportProjectExcelOptions(FIXTURE))

    projects, payload = _payload_row_counts(context.name)
    assert projects == 1
    assert payload["ResultSet"] >= 1 and payload["Story"] == 13 and payload["StoryDrift"] > 0


def test_restore_records_one_event_per_result_set(isolated_application_storage):
    isolated_application_storage("provenance")
    context = ImportService().import_project_excel(ImportProjectExcelOptions(FIXTURE))
    digest = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()

    with context.session() as session:
        sets = {result_set.id: result_set.name for result_set in session.query(ResultSet)}
        events = session.query(ResultMaterialization).all()
        assert sorted(event.result_set_id for event in events) == sorted(sets)
        for event in events:
            assert event.operation == "package_restore" and event.outcome == "complete"
            assert event.result_set_name == sets[event.result_set_id]
            assert json.loads(event.sources) == [{"name": FIXTURE.name, "sha256": digest}]
            scope = json.loads(event.scope)
            assert scope["caches"] == "restored"
            assert scope["package"]["schema_version"] == "rps.result-package.v0"
            assert scope["package"]["producer"]["software"] == "OPS"
            assert scope["package"]["digest"] == PACKAGE_DIGEST

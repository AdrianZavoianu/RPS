"""A failed package import leaves only pre-import rows (plan R7).

Failures are injected into the OPS pilot import: on the first drift insert (after all metadata
was written) and while metadata is still being written. Either way the project database must
hold the project row and nothing from the package.
"""

from pathlib import Path

import pytest

from database.models import (
    Element,
    LoadCase,
    Project,
    ResultCategory,
    ResultSet,
    Story,
    StoryDrift,
)
from services import import_database_json, import_metadata
from services.import_models import ImportProjectExcelOptions
from services.import_service import ImportService
from services.project_service import get_project_context

FIXTURE = Path(__file__).resolve().parents[2] / "tests/resources/result_package/ops-pilot-v0.xlsx"
PAYLOAD_MODELS = (ResultSet, ResultCategory, LoadCase, Story, Element, StoryDrift)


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

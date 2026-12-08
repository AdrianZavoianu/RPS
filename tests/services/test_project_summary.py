"""A project database that cannot be read is reported, not shown as an empty project (R5)."""

import pytest

from services.export.metadata import ExportMetadataBuilder
from services.project_service import ensure_project_context, get_project_summary


def test_readable_project_has_counts_and_no_error(isolated_application_storage):
    isolated_application_storage("ok")
    context = ensure_project_context("Tower")

    summary = get_project_summary(context)

    assert summary.error is None
    assert (summary.load_cases, summary.stories, summary.result_sets) == (0, 0, 0)


def test_corrupt_database_reports_an_error(isolated_application_storage):
    isolated_application_storage("corrupt")
    context = ensure_project_context("Tower")
    from database.base import dispose_project_engine

    dispose_project_engine(context.db_path)
    context.db_path.write_bytes(b"not a database" * 100)

    summary = get_project_summary(context)

    assert summary.error and context.db_path.name in summary.error


def test_database_without_the_project_record_reports_an_error(isolated_application_storage):
    isolated_application_storage("missing")
    context = ensure_project_context("Tower")
    with context.session() as session:
        from database.models import Project

        session.query(Project).delete()
        session.commit()

    summary = get_project_summary(context)

    assert summary.error == f"{context.db_path.name} holds no project record"


def test_export_metadata_refuses_an_unreadable_project(isolated_application_storage, monkeypatch):
    isolated_application_storage("export")
    context = ensure_project_context("Tower")
    monkeypatch.setattr(
        "services.export.metadata.get_project_summary",
        lambda ctx: type("S", (), {"error": "Cannot read tower.db: boom"})(),
    )
    builder = ExportMetadataBuilder(context, result_service=None)
    monkeypatch.setattr(builder, "_get_catalog_project", lambda: None)

    with pytest.raises(ValueError, match="Cannot read tower.db"):
        builder.build_metadata()

"""Deleting a project removes only its folder under the active data root's projects folder."""

import pytest

from database.catalog_base import get_catalog_session
from database.catalog_repository import CatalogProjectRepository
from services.project_service import delete_project_context, ensure_project_context


def _set_catalog_row(name: str, **fields) -> None:
    session = get_catalog_session()
    try:
        record = CatalogProjectRepository(session).get_by_name(name)
        for key, value in fields.items():
            setattr(record, key, value)
        session.commit()
    finally:
        session.close()


def _catalog_has(name: str) -> bool:
    session = get_catalog_session()
    try:
        return CatalogProjectRepository(session).get_by_name(name) is not None
    finally:
        session.close()


def test_delete_ignores_a_stored_path_from_another_data_root(isolated_application_storage):
    # A catalog copied from another data root still holds that root's absolute db_path.
    other = isolated_application_storage("other") / "projects" / "tower"
    other.mkdir(parents=True)
    (other / "tower.db").write_bytes(b"another root's project")
    isolated_application_storage("active")
    context = ensure_project_context("Tower")
    _set_catalog_row("Tower", db_path=str(other / "tower.db"))

    assert delete_project_context("Tower") is True

    assert not context.db_path.parent.exists()
    assert (other / "tower.db").read_bytes() == b"another root's project"
    assert not _catalog_has("Tower")


def test_delete_refuses_a_slug_outside_the_projects_folder(isolated_application_storage):
    root = isolated_application_storage("escape")
    ensure_project_context("Tower")
    _set_catalog_row("Tower", slug="..")

    with pytest.raises(ValueError, match="not a folder directly inside"):
        delete_project_context("Tower")

    assert (root / "projects" / "tower" / "tower.db").exists()
    assert _catalog_has("Tower")

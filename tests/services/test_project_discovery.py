"""Copied project folders: discovery, registration and stale registrations (plan P4).

Discovery and listing only read: every inspected database stays byte-identical.
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

from config import runtime_paths
from database.base import _get_or_create_engine, dispose_project_engine
from database.models import LoadCase, Story
from services import project_discovery
from services.project_discovery import (
    discover_project_folders,
    register_all_projects,
    register_project,
    remove_registration,
)
from services.project_service import (
    delete_project_context,
    ensure_project_context,
    get_project_context,
    list_project_summaries,
)


def make_project(name: str, description: str | None = None) -> Path:
    """A project with one story and one load case in the bound root; returns its folder."""
    context = ensure_project_context(name, description)
    with context.session() as session:
        from database.models import Project

        project = session.query(Project).filter_by(name=name).one()
        session.add_all(
            [
                Story(project_id=project.id, name="L1", sort_order=1),
                LoadCase(project_id=project.id, name="TH01", case_type="Time History"),
            ]
        )
        session.commit()
    dispose_project_engine(context.db_path)
    return context.db_path.parent


def copy_project(source: Path, root: Path, slug: str | None = None) -> Path:
    """Copy a project folder into `root`/projects as `slug`, renaming its database to match."""
    slug = slug or source.name
    target = root / "projects" / slug
    shutil.copytree(source, target)
    if slug != source.name:
        (target / f"{source.name}.db").rename(target / f"{slug}.db")
    return target


def hashes(root: Path) -> dict:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


@pytest.fixture
def source_project(isolated_application_storage):
    root = isolated_application_storage("a")
    folder = make_project("Tower", "Hamilton retrofit")
    return root, folder


def test_copied_project_registers_once_and_works_in_the_new_root(
    isolated_application_storage, source_project, tmp_path
):
    from tests.integration.test_result_package_round_trip import export_project

    root_a, folder_a = source_project
    before_a = hashes(root_a)
    root_b = isolated_application_storage("b")
    copy_project(folder_a, root_b)
    copied = hashes(root_b / "projects")

    (candidate,) = discover_project_folders()
    assert (candidate.slug, candidate.name, candidate.description) == (
        "tower",
        "Tower",
        "Hamilton retrofit",
    )
    assert candidate.registrable and candidate.created_at is not None
    assert list_project_summaries() == []  # nothing registered yet
    assert hashes(root_b / "projects") == copied  # inspection wrote nothing

    context = register_project("tower")
    assert register_project("tower") == context  # idempotent
    assert register_all_projects().registered == []
    assert discover_project_folders() == []
    (summary,) = list_project_summaries()
    assert summary.error is None
    assert (summary.load_cases, summary.stories) == (1, 1)
    assert summary.context.created_at == candidate.created_at  # from the project database

    opened = get_project_context("Tower")
    assert opened.db_path == root_b / "projects" / "tower" / "tower.db"
    with opened.session() as session:
        session.add(Story(project_id=1, name="L2", sort_order=2))
        session.commit()
    export_project(opened, tmp_path / "export.xlsx")
    assert delete_project_context("Tower")
    assert not (root_b / "projects" / "tower").exists()

    assert hashes(root_a) == before_a  # the source root is untouched


def _malformed_slug(target: Path) -> str:
    target.rename(target.with_name("Tower Copy"))
    return "Tower Copy"


def _mismatched_file(target: Path) -> str:
    (target / "tower.db").rename(target / "other.db")
    return "tower"


def _case_variant_file(target: Path) -> str:
    (target / "tower.db").rename(target / "Tower.db")
    return "tower"


def _corrupt(target: Path) -> str:
    (target / "tower.db").write_bytes(b"not a database" * 200)
    return "tower"


def _interrupted_copy(target: Path) -> str:
    db = target / "tower.db"
    db.write_bytes(db.read_bytes()[: db.stat().st_size // 2])
    return "tower"


def _journal(target: Path) -> str:
    (target / "tower.db-journal").write_bytes(b"\0" * 512)
    return "tower"


def _two_records(target: Path) -> str:
    with sqlite3.connect(target / "tower.db") as connection:
        connection.execute("INSERT INTO projects (name) VALUES ('Tower annex')")
    return "tower"


def _redirected(target: Path) -> str:
    elsewhere = target.parents[2] / "elsewhere"
    target.rename(elsewhere)
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(elsewhere), str(target))
    else:
        target.symlink_to(elsewhere, target_is_directory=True)
    return "tower"


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        (_malformed_slug, "is not a project folder name"),
        (_mismatched_file, "has no tower.db"),
        (_case_variant_file, "tower.db in folder tower is named Tower.db"),
        (_corrupt, "Cannot read tower.db"),
        (_interrupted_copy, "tower.db"),
        (_journal, "copied while open"),
        (_two_records, "holds 2 project records"),
        (_redirected, "redirects to"),
    ],
)
def test_unsound_folders_are_refused_with_the_reason(
    isolated_application_storage, source_project, damage, reason
):
    _, folder_a = source_project
    root_b = isolated_application_storage("b")
    slug = damage(copy_project(folder_a, root_b))
    before = hashes(root_b / "projects")

    (candidate,) = discover_project_folders()
    assert candidate.slug == slug and not candidate.registrable
    assert reason in candidate.reason
    with pytest.raises(ValueError):
        register_project(slug)
    assert list_project_summaries() == []
    assert hashes(root_b / "projects") == before


@pytest.mark.parametrize("registered_name", ["Tower", "TOWER"])
def test_a_name_already_registered_is_refused(
    isolated_application_storage, source_project, registered_name
):
    _, folder_a = source_project
    root_b = isolated_application_storage("b")
    ensure_project_context(registered_name)  # takes folder "tower"
    copy_project(folder_a, root_b, "tower-copy")

    (candidate,) = discover_project_folders()
    assert candidate.slug == "tower-copy"
    assert candidate.reason == (
        f"A project named {registered_name!r} is already registered (folder tower)"
    )
    with pytest.raises(ValueError, match="already registered"):
        register_project("tower-copy")


def test_two_copies_of_one_project_are_both_refused(isolated_application_storage, source_project):
    _, folder_a = source_project
    root_b = isolated_application_storage("b")
    copy_project(folder_a, root_b, "tower-1")
    copy_project(folder_a, root_b, "tower-2")

    candidates = discover_project_folders()
    assert [c.slug for c in candidates] == ["tower-1", "tower-2"]
    assert not any(c.registrable for c in candidates)
    assert "Folder tower-2 holds a project with the same name" in candidates[0].reason
    result = register_all_projects()
    assert result.registered == [] and result.refused == {}  # nothing registrable


def test_creating_a_project_leaves_an_unregistered_folder_alone(
    isolated_application_storage, source_project
):
    _, folder_a = source_project
    root_b = isolated_application_storage("b")
    copy_project(folder_a, root_b)
    copied = hashes(root_b / "projects" / "tower")

    created = ensure_project_context("Tower")

    assert created.slug == "tower-1"
    assert hashes(root_b / "projects" / "tower") == copied
    (candidate,) = discover_project_folders()
    assert "already registered (folder tower-1)" in candidate.reason


def test_a_missing_project_keeps_its_registration_until_removed(isolated_application_storage):
    root = isolated_application_storage("missing")
    folder = make_project("Tower")
    shutil.rmtree(folder)

    (summary,) = list_project_summaries()
    assert summary.error == "tower.db is missing"
    assert not folder.exists()  # listing created nothing

    assert remove_registration("Tower")
    assert list_project_summaries() == []
    assert not folder.exists() and (root / "catalog.db").is_file()
    assert not remove_registration("Tower")


def test_removing_an_unreadable_registration_keeps_its_files(isolated_application_storage):
    root = isolated_application_storage("corrupt")
    folder = make_project("Tower")
    (folder / "tower.db").write_bytes(b"not a database" * 200)
    before = hashes(folder)

    (summary,) = list_project_summaries()
    assert summary.error.startswith("Cannot read tower.db")
    assert remove_registration("Tower")
    assert hashes(folder) == before
    # The folder is now a copied project awaiting registration, refused with its reason
    (candidate,) = discover_project_folders()
    assert candidate.slug == "tower" and "Cannot read tower.db" in candidate.reason
    assert root.is_dir()


def test_schema_touch_up_runs_only_on_writable_opens(isolated_application_storage):
    isolated_application_storage("touch-up")
    folder = make_project("Tower")
    db = folder / "tower.db"
    with sqlite3.connect(db) as connection:
        connection.execute("ALTER TABLE beam_rotations DROP COLUMN frame_unique_name")
    before = hashes(folder)

    list_project_summaries()
    discover_project_folders()
    previous = runtime_paths.swap_paths(
        runtime_paths.RuntimePaths(
            runtime_paths.paths().data,
            runtime_paths.paths().state,
            existing_only=True,
            read_only=True,
        )
    )
    try:
        _get_or_create_engine(db)
        dispose_project_engine(db)
    finally:
        runtime_paths.swap_paths(previous)
    assert hashes(folder) == before  # summary, discovery and a read-only open: no DDL

    get_project_context("Tower").session().close()  # writable open adds the column
    with sqlite3.connect(db) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(beam_rotations)")}
    assert "frame_unique_name" in columns


def test_registration_racing_another_window_returns_the_same_project(
    isolated_application_storage, source_project, monkeypatch
):
    from database.catalog_repository import CatalogProjectRepository
    from database.session import get_catalog_session, get_project_db_path

    _, folder_a = source_project
    root_b = isolated_application_storage("b")
    copy_project(folder_a, root_b)
    real = project_discovery.discover_project_folders

    def other_window_registers_first():
        found = real()
        session = get_catalog_session()
        try:
            CatalogProjectRepository(session).create("Tower", "tower", get_project_db_path("tower"))
        finally:
            session.close()
        return found

    monkeypatch.setattr(project_discovery, "discover_project_folders", other_window_registers_first)

    context = register_project("tower")

    assert (context.name, context.slug) == ("Tower", "tower")
    assert [summary.context.name for summary in list_project_summaries()] == ["Tower"]

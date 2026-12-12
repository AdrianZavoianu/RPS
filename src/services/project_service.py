"""Helpers for managing project catalog and per-project databases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, List
import logging
import shutil

from database.session import (
    get_project_db_path,
    get_project_folder,
    init_project_db,
    get_project_session,
    init_catalog_db,
    get_catalog_session,
    project_session_factory,
    dispose_project_engine,
)
from database.catalog_repository import CatalogProjectRepository
from database.inspection import UnreadableProject, read_project_counts
from database.repositories import ProjectRepository, ResultSetRepository
from utils.slug import slugify
from config.runtime_paths import paths

logger = logging.getLogger(__name__)


@dataclass
class ProjectContext:
    name: str
    slug: str
    db_path: Path
    description: Optional[str] = None
    created_at: Optional[datetime] = None

    def session(self):
        return project_session_factory(self.db_path)()

    def session_factory(self):
        return project_session_factory(self.db_path)


@dataclass
class ProjectSummary:
    context: ProjectContext
    load_cases: int = 0
    stories: int = 0
    result_sets: int = 0
    # Why the project database could not be read; the counts are then meaningless
    error: Optional[str] = None


def verify_receipt_selection(context: ProjectContext, project: dict, result_set: dict) -> None:
    """Check an import observation against current native identities without writes."""
    from database.models import Project, ResultSet

    with context.session() as session:
        saved = session.get(Project, project["id"])
        result = session.get(ResultSet, result_set["id"])
        if saved is None or saved.name != project["name"]:
            raise ValueError("Native project differs from the receipt")
        if (
            result is None
            or result.project_id != saved.id
            or result.name != result_set["name"]
            or result.analysis_type != result_set["analysis_type"]
        ):
            raise ValueError("Native result set differs from the receipt")


def _migrate_old_database_if_needed(db_path: Path) -> None:
    """Migrate old project.db to {slug}.db if it exists.

    This provides automatic migration when accessing projects with old naming.
    """
    if paths().existing_only:
        return
    old_db_path = db_path.parent / "project.db"
    if old_db_path.exists() and not db_path.exists():
        old_db_path.rename(db_path)


def ensure_project_context(name: str, description: Optional[str] = None) -> ProjectContext:
    """Ensure catalog entry and project database exist for the given project name."""
    init_catalog_db()
    catalog_session = get_catalog_session()
    repo = CatalogProjectRepository(catalog_session)

    record = repo.get_by_name(name)
    if record:
        slug = record.slug
        # Always use canonical path based on slug
        db_path = get_project_db_path(slug)

        # Auto-migrate old database naming if needed
        _migrate_old_database_if_needed(db_path)
    else:
        base_slug = slugify(name)
        slug = base_slug
        counter = 1
        # A folder on disk without a catalog row (a copied project awaiting registration)
        # keeps its slug: the new project takes the next free one.
        while repo.get_by_slug(slug) or get_project_db_path(slug).parent.exists():
            slug = f"{base_slug}-{counter}"
            counter += 1
        db_path = get_project_db_path(slug)
        record = repo.create(name=name, slug=slug, db_path=db_path, description=description)

    catalog_session.close()

    init_project_db(db_path)

    session = get_project_session(db_path)
    try:
        project_repo = ProjectRepository(session)
        if not project_repo.get_by_name(name):
            project_repo.create(name=name, description=description)
            session.commit()
    finally:
        session.close()

    return ProjectContext(
        name=record.name,
        slug=record.slug,
        db_path=db_path,  # Use the canonical path we computed
        description=record.description,
        created_at=record.created_at,
    )


def get_project_context(name: str) -> Optional[ProjectContext]:
    init_catalog_db()
    session = get_catalog_session()
    try:
        record = CatalogProjectRepository(session).get_by_name(name)
        if not record:
            return None

        # Use canonical path based on slug, not what's stored in catalog
        # This handles migration from old project.db to {slug}.db naming
        canonical_db_path = get_project_db_path(record.slug)

        # Auto-migrate old database naming if needed
        _migrate_old_database_if_needed(canonical_db_path)

        return ProjectContext(
            name=record.name,
            slug=record.slug,
            db_path=canonical_db_path,
            description=record.description,
            created_at=record.created_at,
        )
    finally:
        session.close()


def list_project_contexts() -> List[ProjectContext]:
    """Registered projects; listing writes nothing (legacy renames happen on open)."""
    init_catalog_db()
    session = get_catalog_session()
    try:
        return [
            ProjectContext(
                name=record.name,
                slug=record.slug,
                db_path=get_project_db_path(record.slug),
                description=record.description,
                created_at=record.created_at,
            )
            for record in CatalogProjectRepository(session).get_all()
        ]
    finally:
        session.close()


def get_project_summary(context: ProjectContext) -> ProjectSummary:
    """Counts of load cases, stories and result sets for a project context, read-only.

    A database that is missing, cannot be read or holds no record of the project gives a
    summary with `error` set, so it is not shown as an empty project. Nothing is created or
    migrated: a legacy ``project.db`` is read where it is and renamed when the project opens.
    """
    db_path = context.db_path
    legacy = db_path.parent / "project.db"
    if not db_path.is_file() and legacy.is_file():
        db_path = legacy
    if not db_path.is_file():
        return ProjectSummary(context=context, error=f"{context.db_path.name} is missing")
    try:
        counts = read_project_counts(db_path, context.name)
    except UnreadableProject as exc:
        logger.warning("Could not read project database %s: %s", db_path, exc)
        return ProjectSummary(context=context, error=str(exc))
    return ProjectSummary(
        context=context,
        load_cases=counts.load_cases,
        stories=counts.stories,
        result_sets=counts.result_sets,
    )


def list_project_summaries() -> List[ProjectSummary]:
    """Return summaries for all known projects."""
    summaries: List[ProjectSummary] = []
    for context in list_project_contexts():
        summaries.append(get_project_summary(context))
    return summaries


def dispose_project_engine_for_path(db_path: Path) -> None:
    """Dispose the SQLAlchemy engine for a specific project database."""
    dispose_project_engine(db_path)


def result_set_exists(context: ProjectContext, result_set_name: str) -> bool:
    session = context.session()
    try:
        project_repo = ProjectRepository(session)
        project = project_repo.get_by_name(context.name)
        if not project:
            return False
        result_repo = ResultSetRepository(session)
        return result_repo.check_duplicate(project.id, result_set_name)
    finally:
        session.close()


def get_result_sets_for_project(context: ProjectContext) -> List[tuple]:
    """Return (id, name) pairs for all result sets in the project."""
    session = context.session()
    try:
        project_repo = ProjectRepository(session)
        project = project_repo.get_by_name(context.name)
        if not project:
            return []
        result_repo = ResultSetRepository(session)
        result_sets = result_repo.get_by_project(project.id)
        return [(rs.id, rs.name) for rs in result_sets]
    finally:
        session.close()


def delete_project_context(name: str) -> bool:
    """Delete a project from catalog and remove its database and folder.

    This will:
    1. Remove the project entry from the catalog database
    2. Dispose of the project's database engine to close all connections
    3. Delete the project's database file ({slug}.db)
    4. Remove the entire project folder (data/projects/{slug}/)

    The folder comes from the slug under the active data root, as for opening a project.
    The catalog's stored db_path is not used: a catalog copied from another data root
    still names that root's folders.

    Args:
        name: Project name to delete

    Returns:
        True if project was deleted, False if project not found

    Raises:
        ValueError: the slug does not name a folder directly inside the projects folder;
            nothing is deleted.
    """
    from database.session import dispose_project_engine
    import gc
    import time

    init_catalog_db()
    session = get_catalog_session()
    repo = CatalogProjectRepository(session)
    record = repo.get_by_name(name)
    if not record:
        session.close()
        return False

    # Resolve and check the folder before the catalog row goes, so a refusal deletes nothing
    try:
        project_folder = get_project_folder(record.slug)
    except ValueError:
        session.close()
        raise
    db_path = get_project_db_path(record.slug)

    # Delete from catalog
    repo.delete(record)
    session.close()

    # Dispose of the project's database engine to close all connections
    # This is critical on Windows where locked files cannot be deleted
    dispose_project_engine(db_path)

    # Force garbage collection to close any lingering connections
    gc.collect()

    # Give a brief moment for file handles to be released
    time.sleep(0.1)

    # Delete the entire project folder (includes database and any other files)
    if project_folder.exists():
        try:
            shutil.rmtree(project_folder)
        except Exception:
            # On Windows, files might still be locked. Try again after a brief pause.
            time.sleep(0.2)
            gc.collect()
            try:
                shutil.rmtree(project_folder)
            except Exception as e2:
                # If still failing, raise with details
                raise RuntimeError(
                    f"Failed to delete project folder '{project_folder}': {e2}. "
                    f"The project may still have open database connections."
                )

    return True

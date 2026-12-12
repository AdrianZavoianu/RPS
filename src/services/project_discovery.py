"""Copied project folders: find them, register them, and drop stale registrations.

A project folder copied into ``<data root>/projects/`` from another machine is a candidate
until the user registers it (docs/PLAN-portable-data.md P4). Discovery only reads: it opens
nothing with an engine, so every inspected database stays byte-identical. Registration
inserts one catalog row and touches no project file. Removing a registration deletes only
the catalog row, never the folder.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
import logging
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy.exc import IntegrityError

from database.catalog_repository import CatalogProjectRepository
from database.inspection import ProjectRecord, UnreadableProject, read_project_record
from database.session import (
    dispose_project_engine,
    get_catalog_session,
    get_project_db_path,
    init_catalog_db,
    projects_dir,
)
from services.project_service import ProjectContext
from utils.slug import slugify

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProjectCandidate:
    """An unregistered folder in the projects folder.

    `reason` None means it can be registered; otherwise it says why not. `name` is the
    project's name from its database, or None when the database could not be read.
    """

    slug: str
    name: Optional[str] = None
    description: Optional[str] = None
    created_at: Optional[datetime] = None
    reason: Optional[str] = None

    @property
    def registrable(self) -> bool:
        return self.reason is None


@dataclass
class RegistrationResult:
    registered: List[str] = field(default_factory=list)  # slugs
    refused: Dict[str, str] = field(default_factory=dict)  # slug -> reason


def inspect_project_folder(folder: Path) -> ProjectRecord:
    """The project record of `folder`, refused unless it is a sound, unredirected project."""
    slug = folder.name
    if not _is_slug(slug):
        raise UnreadableProject(
            f"Folder name {slug!r} is not a project folder name "
            "(lowercase letters, digits and single hyphens)"
        )
    expected = projects_dir().resolve() / slug
    if folder.resolve() != expected:
        raise UnreadableProject(f"Folder {slug} redirects to {folder.resolve()}")
    db_path = folder / f"{slug}.db"
    if not db_path.is_file():
        raise UnreadableProject(f"Folder {slug} has no {slug}.db")
    # Windows matches a differently cased name; a case-sensitive file system would not.
    actual = next(
        (path.name for path in folder.iterdir() if path.name.casefold() == db_path.name), None
    )
    if actual != db_path.name:
        raise UnreadableProject(f"{slug}.db in folder {slug} is named {actual}")
    if db_path.resolve() != expected / db_path.name:
        raise UnreadableProject(f"{slug}.db in folder {slug} redirects to {db_path.resolve()}")
    return read_project_record(db_path, check_integrity=True)


def discover_project_folders() -> List[ProjectCandidate]:
    """Unregistered folders in the projects folder, each registrable or refused with a reason.

    Folders of registered projects are not candidates: their state shows on their own card.
    """
    init_catalog_db()
    session = get_catalog_session()
    try:
        records = CatalogProjectRepository(session).get_all()
        registered_slugs = {record.slug for record in records}
        registered_names = {record.name.casefold(): record for record in records}
    finally:
        session.close()

    root = projects_dir()
    if not root.is_dir():
        return []
    candidates: List[ProjectCandidate] = []
    for folder in sorted(root.iterdir(), key=lambda path: path.name):
        if folder.name in registered_slugs or not folder.is_dir():
            continue
        try:
            record = inspect_project_folder(folder)
        except UnreadableProject as error:
            candidates.append(ProjectCandidate(folder.name, reason=str(error)))
            continue
        owner = registered_names.get(record.name.casefold())
        reason = None
        if owner is not None:
            reason = f"A project named {owner.name!r} is already registered (folder {owner.slug})"
        candidates.append(
            ProjectCandidate(
                folder.name, record.name, record.description, record.created_at, reason
            )
        )
    return _refuse_name_clashes(candidates)


def _refuse_name_clashes(candidates: List[ProjectCandidate]) -> List[ProjectCandidate]:
    """Two unregistered folders naming the same project: neither is registrable."""
    by_name = defaultdict(list)
    for candidate in candidates:
        if candidate.registrable:
            by_name[candidate.name.casefold()].append(candidate.slug)
    clashes = {name: slugs for name, slugs in by_name.items() if len(slugs) > 1}
    result = []
    for candidate in candidates:
        slugs = clashes.get(candidate.name.casefold()) if candidate.registrable else None
        if slugs:
            others = ", ".join(slug for slug in slugs if slug != candidate.slug)
            candidate = ProjectCandidate(
                candidate.slug,
                candidate.name,
                candidate.description,
                candidate.created_at,
                f"Folder {others} holds a project with the same name; register one of them "
                "after removing the other from the projects folder",
            )
        result.append(candidate)
    return result


def register_project(slug: str) -> ProjectContext:
    """Add the folder `slug` to the catalog; registering it again returns the same project.

    Every check is repeated here, so a folder that changed since it was listed is refused.
    """
    if not _is_slug(slug):
        raise ValueError(f"{slug!r} is not a project folder name")
    init_catalog_db()
    db_path = get_project_db_path(slug)
    session = get_catalog_session()
    try:
        repo = CatalogProjectRepository(session)
        existing = repo.get_by_slug(slug)
        if existing is not None:
            return _registered_context(existing, slug)
        candidate = next((c for c in discover_project_folders() if c.slug == slug), None)
        if candidate is None:
            raise ValueError(f"There is no unregistered project folder {slug} in {projects_dir()}")
        if not candidate.registrable:
            raise ValueError(candidate.reason)
        try:
            record = repo.create(
                name=candidate.name,
                slug=slug,
                db_path=db_path,
                description=candidate.description,
                created_at=candidate.created_at,
            )
        except IntegrityError:
            # Registered meanwhile (another window): the same project is fine, else refuse.
            session.rollback()
            existing = repo.get_by_slug(slug)
            if existing is None:
                raise ValueError(
                    f"A project named {candidate.name!r} was registered meanwhile"
                ) from None
            return _registered_context(existing, slug)
        logger.info("Registered project folder %s as %r", slug, record.name)
        return ProjectContext(
            name=record.name,
            slug=record.slug,
            db_path=db_path,
            description=record.description,
            created_at=record.created_at,
        )
    finally:
        session.close()


def _registered_context(existing, slug: str) -> ProjectContext:
    db_path = get_project_db_path(slug)
    record = read_project_record(db_path, check_integrity=False)
    if record.name != existing.name:
        raise ValueError(
            f"Folder {slug} is registered as {existing.name!r}, but its database names "
            f"{record.name!r}"
        )
    return ProjectContext(
        name=existing.name,
        slug=slug,
        db_path=db_path,
        description=existing.description,
        created_at=existing.created_at,
    )


def register_all_projects() -> RegistrationResult:
    """Register every registrable candidate; each failure is reported with its reason."""
    result = RegistrationResult()
    for candidate in discover_project_folders():
        if not candidate.registrable:
            continue
        try:
            register_project(candidate.slug)
        except ValueError as error:
            result.refused[candidate.slug] = str(error)
        else:
            result.registered.append(candidate.slug)
    return result


def remove_registration(name: str) -> bool:
    """Delete the catalog row of project `name`; its folder and files stay as they are."""
    init_catalog_db()
    session = get_catalog_session()
    try:
        repo = CatalogProjectRepository(session)
        record = repo.get_by_name(name)
        if record is None:
            return False
        db_path = get_project_db_path(record.slug)
        repo.delete(record)
    finally:
        session.close()
    dispose_project_engine(db_path)
    logger.info("Removed the registration of %r; folder %s kept", name, db_path.parent)
    return True


def _is_slug(text: str) -> bool:
    try:
        return slugify(text) == text
    except ValueError:
        return False

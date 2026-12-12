"""Pushover rows belong to their result set (plan R9).

Two pushover result sets import the same workbook, so they share every case name; set B's values
are scaled by 1000 so a mixed row is visible. Covers the global, column rotation and column shear
importers, their caches, a re-import, the column rotation reader with legacy unscoped rows, and
the pushover story export.
"""

import copy
import shutil
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from database.base import Base
from database.models import (
    ColumnRotation,
    ColumnShear,
    ElementResultsCache,
    GlobalResultsCache,
    Project,
    PushoverCase,
    ResultCategory,
    ResultSet,
    StoryDrift,
)
from processing.pushover import pushover_column_parser, pushover_column_shear_parser
from processing.pushover import pushover_global_parser
from processing.pushover.pushover_column_importer import PushoverColumnImporter
from processing.pushover.pushover_column_shear_importer import PushoverColumnShearImporter
from processing.pushover.pushover_global_importer import PushoverGlobalImporter
from services.export.discovery import ExportDiscovery
from services.result_service.service import ResultDataService

# Trimmed from 711Vic_Push_DES_All.xlsx by tests/resources/build_trimmed_fixtures.py
WORKBOOK = Path(__file__).resolve().parents[1] / "resources" / "pushover" / "push_trimmed.xlsx"
CASES_X = ["Push Modal X", "Push Uniform X"]
SCALE_B = 1000.0


def _scaled(parse):
    """Wrap a parser's parse() so every numeric result column is multiplied by SCALE_B."""

    def scaled(self, direction):
        result = copy.copy(parse(self, direction))  # parsers cache their result objects
        for name, value in vars(result).items():
            if isinstance(value, pd.DataFrame):
                frame = value.copy()
                for column in frame.columns:
                    if column in CASES_X:
                        frame[column] = frame[column] * SCALE_B
                setattr(result, name, frame)
        return result

    return scaled


PARSERS = [
    pushover_global_parser.PushoverGlobalParser,
    pushover_column_parser.PushoverColumnParser,
    pushover_column_shear_parser.PushoverColumnShearParser,
]


def _import(session, project_id, result_set, scale=False):
    """Run the three importers into `result_set`; with `scale`, values are multiplied."""
    with pytest.MonkeyPatch.context() as patch:
        if scale:
            for parser in PARSERS:
                patch.setattr(parser, "parse", _scaled(parser.parse))
        PushoverGlobalImporter(
            project_id, session, WORKBOOK.parent, result_set.name, [WORKBOOK], CASES_X, []
        ).import_all()
        for importer in (PushoverColumnImporter, PushoverColumnShearImporter):
            importer(project_id, session, result_set.id, WORKBOOK, CASES_X, []).import_all()


@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    """Sets A and B imported once into a file database; tests work on copies."""
    path = tmp_path_factory.mktemp("pushover_scope") / "template.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        project = Project(name="Scope")
        session.add(project)
        session.flush()
        sets = []
        for name in ("A", "B"):
            result_set = ResultSet(project_id=project.id, name=name, analysis_type="Pushover")
            session.add(result_set)
            session.flush()
            for case in CASES_X:
                session.add(
                    PushoverCase(
                        project_id=project.id,
                        result_set_id=result_set.id,
                        name=case,
                        direction="X",
                    )
                )
            sets.append(result_set)
        session.commit()
        _import(session, project.id, sets[0])
        _import(session, project.id, sets[1], scale=True)
        ids = (project.id, sets[0].id, sets[1].id)
    engine.dispose()
    return path, ids


@pytest.fixture
def db(template_db, tmp_path):
    """A session on a fresh copy of the template, with (project, set A, set B) ids."""
    path, ids = template_db
    copy_path = tmp_path / "project.db"
    shutil.copyfile(path, copy_path)
    engine = create_engine(f"sqlite:///{copy_path}")
    session = Session(engine)
    yield session, ids
    session.close()
    engine.dispose()


def _rows_by_set(session, model):
    """{result set id: sorted values} through each row's category."""
    rows = (
        session.query(ResultCategory.result_set_id, model)
        .outerjoin(ResultCategory, model.result_category_id == ResultCategory.id)
        .all()
    )
    by_set = {}
    for set_id, row in rows:
        value = getattr(row, "drift", None)
        if value is None:
            value = getattr(row, "rotation", None)
        if value is None:
            value = row.force
        by_set.setdefault(set_id, []).append(value)
    return {key: sorted(values) for key, values in by_set.items()}


@pytest.mark.parametrize("model", [StoryDrift, ColumnRotation, ColumnShear])
def test_rows_carry_their_result_set(db, model):
    session, (_, set_a, set_b) = db
    by_set = _rows_by_set(session, model)

    assert set(by_set) == {set_a, set_b}
    assert by_set[set_a]
    assert [value * SCALE_B for value in by_set[set_a]] == pytest.approx(by_set[set_b])


@pytest.mark.parametrize("cache", [GlobalResultsCache, ElementResultsCache])
def test_caches_hold_only_their_own_values(db, cache):
    session, (_, set_a, set_b) = db

    def values(result_set_id):
        entries = session.query(cache).filter_by(result_set_id=result_set_id).all()
        assert entries
        return sorted(v for entry in entries for v in entry.results_matrix.values())

    assert [value * SCALE_B for value in values(set_a)] == pytest.approx(values(set_b))


def test_reimport_replaces_only_its_own_rows(db):
    session, (project_id, set_a, _) = db
    before = {model: _rows_by_set(session, model) for model in (StoryDrift, ColumnShear)}

    _import(session, project_id, session.get(ResultSet, set_a))

    for model, rows in before.items():
        assert _rows_by_set(session, model) == rows


def test_column_rotations_prefer_scoped_rows_over_legacy(db):
    session, (project_id, set_a, _) = db
    service = ResultDataService(
        project_id,
        MagicMock(),
        MagicMock(),
        MagicMock(),
        element_repo=MagicMock(),
        session=session,
    )
    scoped = service.get_all_column_rotations_dataset(set_a, "Max")

    source = session.query(ColumnRotation).first()
    legacy = ColumnRotation(
        element_id=source.element_id,
        story_id=source.story_id,
        load_case_id=source.load_case_id,
        direction=source.direction,
        rotation=0.987,
        story_sort_order=source.story_sort_order,
    )
    session.add(legacy)
    legacy_only = ResultSet(project_id=project_id, name="Legacy", analysis_type="Pushover")
    session.add(legacy_only)
    session.flush()

    assert len(service.get_all_column_rotations_dataset(set_a, "Max")) == len(scoped)
    legacy_rows = service.get_all_column_rotations_dataset(legacy_only.id, "Max")
    assert legacy_rows["Rotation"].tolist() == pytest.approx([98.7])


def test_story_export_holds_only_its_set(db, tmp_path):
    session, (_, set_a, _) = db

    class Context:
        @contextmanager
        def session(self):
            yield session

    sheets = {"global": []}
    path = tmp_path / "export.xlsx"
    with pd.ExcelWriter(path) as writer:
        ExportDiscovery(None, Context())._export_global_tables(session, writer, set_a, sheets, None)
    drifts = pd.read_excel(path, sheet_name="Drifts_X")
    exported = sorted(drifts[CASES_X].to_numpy().ravel().tolist())
    stored = _rows_by_set(session, StoryDrift)[set_a]

    assert exported == pytest.approx(stored)


def test_rebuilt_cache_ignores_another_sets_rows(db):
    """Rebuilding A's cache after B was imported must not pick up B's rows of the same cases."""
    session, (project_id, set_a, _) = db
    importer = PushoverColumnShearImporter(project_id, session, set_a, WORKBOOK, CASES_X, [])
    for case in CASES_X:
        importer._get_or_create_load_case(case)
    expected = sorted(
        value
        for entry in session.query(ElementResultsCache).filter_by(result_set_id=set_a)
        if entry.result_type.startswith("ColumnShears")
        for value in entry.results_matrix.values()
    )

    importer._build_cache()

    rebuilt = sorted(
        value
        for entry in session.query(ElementResultsCache).filter_by(result_set_id=set_a)
        if entry.result_type.startswith("ColumnShears")
        for value in entry.results_matrix.values()
    )
    assert rebuilt == pytest.approx(expected)

"""The GUI reaches data through services, and does not hold sessions across user input (R10).

GUI modules are imported inside the tests, after qt_app exists.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

GUI = Path(__file__).resolve().parents[2] / "src" / "gui"


def test_gui_modules_do_not_import_the_database_package():
    offenders = []
    for path in GUI.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            if any(name == "database" or name.startswith("database.") for name in names):
                offenders.append(f"{path.relative_to(GUI)}:{node.lineno}")
    assert offenders == []


def test_gui_modules_do_not_reach_the_runtime_repositories():
    """Repositories are bound to the window's session; the GUI goes through the services."""
    offenders = [
        f"{path.relative_to(GUI)}:{node.lineno}"
        for path in GUI.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Attribute) and node.attr == "repos"
    ]
    assert offenders == []


class _Session:
    closed = False

    def close(self):
        self.closed = True


class _Recorder:
    def __init__(self):
        self.lines = []

    def append(self, text):
        self.lines.append(text)

    def setText(self, text):
        self.lines.append(text)


def test_conflict_check_closes_its_session_before_asking_the_user(qt_app, monkeypatch):
    import processing.import_preparation as preparation
    import gui.dialogs.load_case.existing_data_conflict_dialog as conflict_module
    from gui.dialogs.import_.folder_import_dialog import FolderImportDialog

    session = _Session()
    seen_at_prompt = {}

    class _Dialog:
        def __init__(self, conflicts, parent):
            self.conflicts = conflicts

        def exec(self):
            seen_at_prompt["session_closed"] = session.closed
            return True

        def get_resolution(self):
            return {"TH01": {"Story Drifts": "replace"}}

    monkeypatch.setattr(
        preparation, "detect_existing_result_set_conflicts", lambda *a, **k: {"TH01": {"Drifts"}}
    )
    monkeypatch.setattr(conflict_module, "ExistingDataConflictDialog", _Dialog)
    dialog_state = SimpleNamespace(
        progress_label=_Recorder(),
        log_output=_Recorder(),
        _prescan_result=None,
        result_types=None,
    )
    context = SimpleNamespace(name="P", session_factory=lambda: (lambda: session))

    resolution = FolderImportDialog._handle_existing_data_conflicts(
        dialog_state, context, "DES", {"TH01"}
    )

    assert resolution == {"TH01": {"Story Drifts": "replace"}}
    assert seen_at_prompt == {"session_closed": True}


def test_report_view_lists_the_context_result_sets(qt_app):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database.base import Base
    from database.models import Project, ResultSet
    from gui.reporting.report_view import ReportView
    from services.project_runtime import build_project_runtime

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    project = Project(name="Tower")
    session.add(project)
    session.flush()
    session.add_all(
        [
            ResultSet(project_id=project.id, name="MCE", analysis_type="NLTHA"),
            ResultSet(project_id=project.id, name="DES", analysis_type="NLTHA"),
            ResultSet(project_id=project.id, name="PUSH", analysis_type="Pushover"),
        ]
    )
    session.commit()
    session.close()
    runtime = build_project_runtime(SimpleNamespace(name="Tower", session=SessionLocal))
    try:
        nltha = ReportView(runtime, analysis_context="NLTHA")
        pushover = ReportView(runtime, analysis_context="Pushover")

        def names(view):
            combo = view.result_set_combo
            return [combo.itemText(i) for i in range(combo.count())]

        assert names(nltha) == ["DES", "MCE"]
        assert names(pushover) == ["PUSH"]
    finally:
        runtime.dispose()

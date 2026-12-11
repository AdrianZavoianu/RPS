"""The report view names what it leaves out and reports failures (plan: report stage 2, item 3).

Before, sections without data vanished from the PDF without notice, a selection of only such
sections was answered with "Please select at least one section", and a printer whose painter
failed to start printed nothing and said nothing. GUI modules are imported inside the tests,
after qt_app exists.
"""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest


@pytest.fixture
def view(qt_app, monkeypatch):
    """A report view on an empty in-memory project, with two selectable sections.

    Story Drifts X has data; Story Forces Y has none.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from config.result_config import get_config
    from database.base import Base
    from database.models import Project, ResultSet
    from gui.reporting.report_models import ReportSection
    from gui.reporting.report_view import ReportView
    from services.project_runtime import build_project_runtime
    from services.result_service.models import ResultDataset, ResultDatasetMeta

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    project = Project(name="Tower")
    session.add(project)
    session.flush()
    session.add(ResultSet(project_id=project.id, name="DES", analysis_type="NLTHA"))
    session.commit()
    session.close()
    runtime = build_project_runtime(SimpleNamespace(name="Tower", session=SessionLocal))

    drifts = ResultDataset(
        meta=ResultDatasetMeta("Drifts", "X", 1, "Story Drifts"),
        data=pd.DataFrame({"Story": ["L1"], "TH01": [0.5], "Avg": [0.5]}),
        config=get_config("Drifts_X"),
        load_case_columns=["TH01"],
    )
    datasets = {"Drifts": drifts, "Forces": None}
    monkeypatch.setattr(
        runtime.result_service,
        "get_standard_dataset",
        lambda result_type, *args, **kwargs: datasets[result_type],
    )

    report_view = ReportView(runtime, analysis_context="NLTHA")
    report_view._selected_result_set_id = 1
    selection = [
        ReportSection("Story Drifts [%] - X Direction", "Drifts", "X", 1),
        ReportSection("Story Forces [kN] - Y Direction", "Forces", "Y", 1),
    ]
    monkeypatch.setattr(
        report_view.checkbox_tree,
        "get_selected_sections",
        lambda *args: [ReportSection(s.title, s.result_type, s.direction, 1) for s in selection],
    )
    report_view.selection = selection
    yield report_view
    report_view.deleteLater()
    runtime.dispose()


@pytest.fixture
def messages(monkeypatch):
    """Record the view's message boxes; question boxes answer `answers["question"]`."""
    from PyQt6.QtWidgets import QMessageBox

    shown = []
    answers = {"question": QMessageBox.StandardButton.No}

    def record(kind):
        def show(parent, title, text, *args, **kwargs):
            shown.append((kind, title, text))
            return answers.get(kind, QMessageBox.StandardButton.Ok)

        return show

    for kind in ("warning", "critical", "information", "question"):
        monkeypatch.setattr(QMessageBox, kind, record(kind))
    return SimpleNamespace(shown=shown, answers=answers)


def test_preview_names_the_sections_without_data(view, messages):
    view._do_update_preview()

    pages = view.preview_widget._pages
    assert [s.title for page in pages for s in page.sections] == ["Story Drifts [%] - X Direction"]
    assert not view._skipped_label.isHidden()
    assert "Story Forces [kN] - Y Direction" in view._skipped_label.text()
    assert "Story Drifts" not in view._skipped_label.text()


def test_export_names_the_left_out_sections_and_stops_when_declined(view, messages, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog

    asked_for_path = []
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *args: asked_for_path.append(1) or ("", "")
    )

    view._on_export_clicked()

    ((kind, title, text),) = messages.shown
    assert kind == "question"
    assert "Story Forces [kN] - Y Direction" in text
    assert "Story Drifts" not in text
    assert asked_for_path == []


def test_a_selection_without_any_data_says_no_data(view, messages):
    view.selection.pop(0)  # only Story Forces Y, which has no data

    view._on_export_clicked()
    view._on_print_clicked()

    assert [(kind, title) for kind, title, _ in messages.shown] == [
        ("warning", "No Data"),
        ("warning", "No Data"),
    ]
    assert all("Story Forces [kN] - Y Direction" in text for _, _, text in messages.shown)
    assert not any("select at least one" in text for _, _, text in messages.shown)


def test_print_reports_a_printer_that_does_not_start(view, messages, monkeypatch):
    from PyQt6.QtPrintSupport import QPrintDialog
    from PyQt6.QtWidgets import QMessageBox

    from gui.reporting import pdf_generator

    class AcceptedDialog:
        DialogCode = QPrintDialog.DialogCode

        def __init__(self, *args):
            pass

        def setWindowTitle(self, title):
            pass

        def exec(self):
            return QPrintDialog.DialogCode.Accepted

    class FailingPainter:
        def begin(self, device):
            return False

    monkeypatch.setattr(pdf_generator, "QPrintDialog", AcceptedDialog)
    monkeypatch.setattr(pdf_generator, "QPainter", FailingPainter)
    messages.answers["question"] = QMessageBox.StandardButton.Yes

    view._on_print_clicked()

    assert [(kind, title) for kind, title, _ in messages.shown] == [
        ("question", "Sections Without Data"),
        ("critical", "Print Failed"),
    ]


def test_report_tree_offers_global_types_only_with_a_direction(qt_app):
    """A global type whose load cases carry no X/Y suffix cannot make a section: not offered.

    Before, it was a checkable leaf that added nothing to the report.
    """
    from gui.reporting.report_checkbox_tree import ReportCheckboxTree

    matrices = [
        ("Drifts", {"TH01_X": [0.1], "TH01_Y": [0.2]}),
        ("Forces", {"TH01_VY": [10.0]}),
        ("Accelerations", {"TH01_UZ": [0.3]}),
    ]
    data_service = SimpleNamespace(get_global_cache_with_matrix=lambda result_set_id: matrices)

    assert ReportCheckboxTree._get_available_types(None, 1, data_service) == {
        "Drifts": {"X", "Y"},
        "Forces": {"Y"},
    }

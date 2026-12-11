"""Global tables and plots mark what they leave out (plan: report stage 2, item 3).

A global table prints at most 20 stories and 11 load cases and its plot at most 12 lines.
Before, the rest was cut without notice, and as rows run bottom-up the top stories were the
ones lost. Now the table keeps the stories with the largest values and says so, in both
stacks. GUI modules are imported inside the tests, after qt_app exists.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from tests.gui.test_report_drawers_contract import RecordingPainter

FONTS = [Path("C:/Windows/Fonts") / name for name in ("segoeui.ttf", "seguisb.ttf")]


def _tall_dataset(stories: int = 34, load_cases: int = 16):
    """Displacements growing with height (rows bottom-up), as a tall building's do."""
    from config.result_config import get_config
    from services.result_service.models import ResultDataset, ResultDatasetMeta

    cases = [f"TH{j + 1:02d}" for j in range(load_cases)]
    data = pd.DataFrame(
        {"Story": [f"L{i + 1:02d}" for i in range(stories)]}
        | {case: [10.0 * (i + 1) + j for i in range(stories)] for j, case in enumerate(cases)}
    )
    numeric = data[cases]
    data["Avg"] = numeric.mean(axis=1)
    data["Max"] = numeric.max(axis=1)
    data["Min"] = numeric.min(axis=1)
    return ResultDataset(
        meta=ResultDatasetMeta("Displacements", "X", 1, "Floor Displacements"),
        data=data,
        config=get_config("Displacements_X"),
        load_case_columns=cases,
        summary_columns=["Avg", "Max", "Min"],
    )


def _texts(painter) -> list:
    return [call[-1] for call in painter.calls if call[0] == "drawText"]


def test_preview_table_keeps_the_largest_stories_and_says_so(qt_app):
    from gui.reporting.report_table_renderer import ReportTableRenderer

    painter = RecordingPainter()
    ReportTableRenderer().draw_table(painter, 0, 0, 485, _tall_dataset())

    texts = _texts(painter)
    printed_stories = [t for t in texts if t.startswith("L") and len(t) == 3]
    assert printed_stories == [f"L{i:02d}" for i in range(15, 35)]
    assert any("20 of 34 stories" in t and "11 of 16 load cases" in t for t in texts)


def test_short_tables_and_plots_carry_no_mark(qt_app):
    from types import SimpleNamespace

    from gui.reporting.report_plot_renderer import ReportPlotRenderer
    from gui.reporting.report_table_renderer import ReportTableRenderer

    dataset = _tall_dataset(stories=20, load_cases=11)
    painter = RecordingPainter()
    ReportTableRenderer().draw_table(painter, 0, 0, 485, dataset)
    ReportPlotRenderer().draw_plot(
        painter, 0, 300, 485, 300, SimpleNamespace(dataset=dataset, title="", result_type="")
    )

    texts = _texts(painter)
    assert [t for t in texts if t.startswith("L") and len(t) == 3][:20] == [
        f"L{i:02d}" for i in range(1, 21)
    ]
    assert not any(" of " in t for t in texts)


def test_preview_plot_says_how_many_lines_it_draws(qt_app):
    from types import SimpleNamespace

    from gui.reporting.report_plot_renderer import ReportPlotRenderer

    painter = RecordingPainter()
    section = SimpleNamespace(dataset=_tall_dataset(), title="", result_type="")
    ReportPlotRenderer().draw_plot(painter, 0, 0, 485, 400, section)

    assert "12 of 16 load cases plotted" in _texts(painter)


@pytest.fixture
def pdf_text(qt_app, tmp_path):
    from PyQt6.QtGui import QFontDatabase
    from PyQt6.QtPdf import QPdfDocument

    from gui.reporting.pdf_generator import PDFGenerator

    loaded = [QFontDatabase.addApplicationFont(str(font)) for font in FONTS if font.exists()]
    assert loaded and all(font_id >= 0 for font_id in loaded), "Segoe UI is required"

    def render(sections):
        path = tmp_path / "report.pdf"
        PDFGenerator("Tower").generate(sections, str(path))
        document = QPdfDocument(None)
        document.load(str(path))
        try:
            return [document.getAllText(page).text() for page in range(document.pageCount())]
        finally:
            document.close()

    return render


def test_pdf_table_and_plot_mark_what_they_leave_out(pdf_text):
    from gui.reporting.report_models import ReportSection

    section = ReportSection("Floor Displacements", "Displacements", "X", 1)
    section.dataset = _tall_dataset()

    (page,) = pdf_text([section])

    assert "20 of 34 stories" in page and "11 of 16 load cases shown" in page
    assert "12 of 16 load cases plotted" in page
    # Table rows: the top stories are kept, the bottom ones left out
    assert "L34 340 341" in page
    assert "L01 10 11" not in page

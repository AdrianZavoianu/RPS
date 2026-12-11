"""The report offers pushover curves (plan: report stage 2, item 4).

A pushover result set's main output, base shear against roof displacement per case, had no
report section. It now has one per direction, read through the data service methods the
app's pushover curve view uses, drawn by the preview's drawer and replayed by the PDF.
GUI modules are imported inside the tests, after qt_app exists.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.gui.test_report_drawers_contract import RecordingPainter

FONTS = [Path("C:/Windows/Fonts") / name for name in ("segoeui.ttf", "seguisb.ttf")]

# Two X cases and one Y case, as 711-victoria-hamilton stores them
CASES = [
    SimpleNamespace(id=1, name="Push Modal X", direction="X"),
    SimpleNamespace(id=2, name="Push Uniform X", direction="X"),
    SimpleNamespace(id=3, name="Push Modal Y", direction="Y"),
]
POINTS = {
    1: [(0, 0.0, 0.0), (1, 3000.0, 50.0), (2, 6675.1, 291.2)],
    2: [(0, 0.0, 0.0), (1, 7594.2, 234.1)],
    3: [(0, 0.0, 0.0), (1, 6011.9, 392.4)],
}


def _data_service():
    return SimpleNamespace(
        get_global_load_cases=lambda project_id, result_set_id: [
            "Push Modal X_UX",
            "Push Uniform X_UX",
            "Push Modal Y_UY",
        ],
        get_pushover_cases=lambda result_set_id: list(CASES),
        get_pushover_curve_data=lambda case_id: [
            SimpleNamespace(step_number=step, base_shear=shear, displacement=disp)
            for step, shear, disp in POINTS[case_id]
        ],
    )


def _curve_section(direction: str = "X"):
    from gui.reporting.report_models import ReportSection
    from gui.reporting.report_section_loader import ReportSectionLoader

    loader = ReportSectionLoader(None, None, _data_service(), 1, "Pushover")
    section = ReportSection(
        f"Pushover Curves - {direction} Direction",
        "PushoverCurves",
        direction,
        3,
        "Curves",
        analysis_context="Pushover",
    )
    return loader.get_sections_with_data([section])


def test_curve_section_loads_the_cases_of_its_direction_with_shorthands(qt_app):
    (section,) = _curve_section("X")

    assert section.curve_data == {
        "load_cases": ["Px1", "Px2"],
        "curves": [([0.0, 50.0, 291.2], [0.0, 3000.0, 6675.1]), ([0.0, 234.1], [0.0, 7594.2])],
    }
    assert section.load_case_key == {"Px1": "Push Modal X", "Px2": "Push Uniform X"}


def test_curve_section_without_cases_in_its_direction_has_no_data(qt_app):
    from gui.reporting.report_models import ReportSection
    from gui.reporting.report_section_loader import ReportSectionLoader

    loader = ReportSectionLoader(None, None, _data_service(), 1, "Pushover")
    section = ReportSection("Pushover Curves - Z", "PushoverCurves", "Z", 3, "Curves")

    assert loader.get_sections_with_data([section]) == []


def test_report_tree_offers_pushover_curves_per_direction(qt_app):
    from gui.reporting.report_checkbox_tree import ReportCheckboxTree

    tree = ReportCheckboxTree()
    tree._get_available_types = lambda *args: {}
    tree._get_available_element_types = lambda *args: []
    tree._get_available_joint_types = lambda *args: []
    tree._get_available_curve_directions = lambda *args: ["X", "Y"]
    tree.populate_from_result_set(3, lambda: None)
    tree.select_all()

    curves = tree.topLevelItem(0)
    assert curves.text(0) == "Pushover Curves"
    assert [
        (s.category, s.result_type, s.direction, s.title)
        for s in tree.get_selected_sections(3, "Pushover")
    ] == [
        ("Curves", "PushoverCurves", "X", "Pushover Curves - X Direction"),
        ("Curves", "PushoverCurves", "Y", "Pushover Curves - Y Direction"),
    ]
    assert ReportCheckboxTree._get_available_curve_directions(None, 3, _data_service()) == [
        "X",
        "Y",
    ]
    tree._signal_timer.stop()


def test_curve_plot_starts_at_the_origin_and_draws_every_segment(qt_app):
    from gui.reporting.constants import PLOT_COLORS
    from gui.reporting.report_plot_renderer import ReportPlotRenderer

    (section,) = _curve_section("X")
    painter = RecordingPainter()
    ReportPlotRenderer().draw_pushover_curves(
        painter, 0, 0, 485, 400, section.curve_data["load_cases"], section.curve_data["curves"]
    )

    # The plot frame is the first rectangle; its lower-left corner is (0 mm, 0 kN)
    _, plot_x, plot_y, plot_w, plot_h = next(c for c in painter.calls if c[0] == "drawRect")
    origin = [plot_x, plot_y + plot_h]

    # Segments by pen color, inside the frame (the legend's swatches sit below it)
    by_color: dict = {}
    pen = None
    for call in painter.calls:
        if call[0] == "setPen" and isinstance(call[1], list):
            pen = call[1][1]
        elif call[0] == "drawLine" and plot_y <= call[2] <= plot_y + plot_h:
            by_color.setdefault(pen, []).append(call[1:])
    first, second = (by_color[f"#ff{color[1:]}"] for color in PLOT_COLORS[:2])
    assert len(first) == 2 and len(second) == 1  # points - 1 segments per curve
    assert first[0][:2] == origin and second[0][:2] == origin
    # Px2 ends at less displacement (234.1 < 291.2 mm) and more shear (7594 > 6675 kN)
    assert second[-1][2] < first[-1][2] and second[-1][3] < first[-1][3]
    assert plot_x < first[-1][2] <= plot_x + plot_w and first[-1][3] > plot_y
    texts = [c[-1] for c in painter.calls if c[0] == "drawText"]
    assert "Displacement (mm)" in texts and "Base Shear (kN)" in texts
    assert "Px1" in texts and "Px2" in texts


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


def test_pdf_prints_the_curve_section(pdf_text):
    (page,) = pdf_text(_curve_section("X"))

    body = page.split("Pushover Curves - X Direction", 1)[1]
    assert "Px1 = Push Modal X" in body and "Px2 = Push Uniform X" in body
    assert "Displacement (mm)" in body
    assert "Px1 Px2" in body  # the legend

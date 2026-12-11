"""Report tables print each result type's configured decimals, in the preview and the PDF.

The PDF draws global, rotation and soil pressure tables with its own drawers and replays the
preview's drawers for the other sections, so the preview tables are checked here directly.
GUI modules are imported inside the tests, after qt_app exists.
"""

from __future__ import annotations

import pandas as pd

from tests.gui.test_report_drawers_contract import PDF_MM_TO_PX, RecordingPainter


def _texts(painter: RecordingPainter) -> list:
    return [call[-1] for call in painter.calls if call[0] == "drawText"]


def _soil_pressure_data():
    top_10 = pd.DataFrame(
        {
            "Shell Object": ["F104"],
            "Unique Name": ["33"],
            "TH01": [187.25],
            "TH02": [232.5],
            "Avg": [209.875],
            "Max": [232.5],
            "Min": [187.25],
        }
    )
    return {"top_10": top_10, "load_cases": ["TH01", "TH02"], "plot_data": [(0, 187.25)]}


def test_preview_soil_pressure_table_prints_one_decimal(qt_app):
    from types import SimpleNamespace

    from gui.reporting.report_header_footer import ReportHeaderFooter
    from gui.reporting.report_page_builder import ReportPageBuilder
    from gui.reporting.report_plot_renderer import ReportPlotRenderer
    from gui.reporting.report_table_renderer import ReportTableRenderer

    builder = ReportPageBuilder(ReportHeaderFooter(), ReportTableRenderer(), ReportPlotRenderer())
    painter = RecordingPainter()
    section = SimpleNamespace(joint_data=_soil_pressure_data())

    builder._draw_soil_pressures_section(painter, 20, 40, 485, 330, section)

    texts = _texts(painter)
    assert ["187.2", "232.5", "209.9", "232.5", "187.2"] == texts[texts.index("33") + 1 :][:5]


def test_preview_global_table_prints_the_dataset_decimals(qt_app):
    from types import SimpleNamespace

    from gui.reporting.report_table_renderer import ReportTableRenderer

    data = pd.DataFrame({"Story": ["L1"], "TH01": [1234.5], "Avg": [1234.5]})
    dataset = SimpleNamespace(data=data, config=SimpleNamespace(decimal_places=0))
    painter = RecordingPainter()

    ReportTableRenderer().draw_table(painter, 0, 0, 485, dataset)

    assert ["L1", "1234", "1234"] == _texts(painter)[-3:]


def test_pdf_rotation_and_generic_tables_keep_two_decimals_where_configured(qt_app):
    """Rotations and hinges are configured with 2 decimals: their output does not change."""
    from types import SimpleNamespace

    from gui.reporting.pdf_section_drawers import PushoverSectionDrawer

    top_10 = pd.DataFrame(
        {"Column": ["C1"], "Story": ["L1"], "Dir": ["R2"], "TH01": [0.12345], "Max": [0.12345]}
    )
    data = {
        "top_10": top_10,
        "load_cases": ["TH01"],
        "stories": ["L1"],
        "plot_data_max": [("L1", 0, 0.12345)],
        "plot_data_min": [],
    }
    painter = RecordingPainter()
    drawer = PushoverSectionDrawer(lambda *args: None)

    drawer._draw_rotations_section(
        "column", painter, 0, 0, 2200, 1600, SimpleNamespace(element_data=data), PDF_MM_TO_PX
    )

    texts = _texts(painter)
    assert texts[texts.index("R2") + 1 : texts.index("R2") + 3] == ["0.12", "0.12"]

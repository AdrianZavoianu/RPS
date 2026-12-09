"""The PDF prints the element and joint sections the preview draws (plan R6).

Before R6 the PDF drew only beam and column rotations and soil pressures; any other element or
joint section printed its title alone. The checks read the PDF's text and look for the
section's axis label and a table value, which a title-only page does not contain.
GUI modules are imported inside the tests, after qt_app exists.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

FONTS = [Path("C:/Windows/Fonts") / name for name in ("segoeui.ttf", "seguisb.ttf")]


@pytest.fixture
def pdf_text(qt_app, tmp_path):
    """Write the sections to a PDF and return the text of each page."""
    from PyQt6.QtGui import QFontDatabase
    from PyQt6.QtPdf import QPdfDocument

    from gui.reporting.pdf_generator import PDFGenerator

    # The offscreen platform has no system fonts; without one no text reaches the PDF
    loaded = [QFontDatabase.addApplicationFont(str(font)) for font in FONTS if font.exists()]
    assert loaded and all(font_id >= 0 for font_id in loaded), "Segoe UI is required"

    def render(sections):
        path = tmp_path / "report.pdf"
        PDFGenerator("Tower").generate(sections, str(path))
        document = QPdfDocument(None)
        document.load(str(path))
        return [document.getAllText(page).text() for page in range(document.pageCount())]

    return render


def _column_shear_section():
    from gui.reporting.report_models import ReportSection

    top_10 = pd.DataFrame(
        {
            "Story": ["L2", "L1"],
            "StoryOrder": [0, 1],
            "Column": ["C7", "C3"],
            "Dir": ["V2", "V2"],
            "TH01": [1234.56, 812.25],
            "TH02": [1100.0, 790.5],
            "Avg": [1167.28, 801.38],
            "Max": [1234.56, 812.25],
            "Min": [1100.0, 790.5],
        }
    )
    element_data = {
        "all_data": top_10,
        "top_10": top_10,
        "load_cases": ["TH01", "TH02"],
        "stories": ["L2", "L1"],
        "plot_data_max": [("L2", 0, 1234.56), ("L1", 1, 812.25)],
        "plot_data_min": [("L2", 0, 1100.0), ("L1", 1, 790.5)],
    }
    return ReportSection(
        title="Column Shears",
        result_type="ColumnShears",
        direction="",
        result_set_id=1,
        category="Element",
        element_data=element_data,
    )


def _vertical_displacement_section():
    from gui.reporting.report_models import ReportSection
    from gui.reporting.report_section_loader import ReportSectionLoader

    data = pd.DataFrame(
        {"Shell Object": ["F1", "F2"], "Unique Name": ["11", "12"], "TH01": [-61.37, -40.0]}
    )
    dataset = SimpleNamespace(data=data, load_case_columns=["TH01"])
    service = SimpleNamespace(get_joint_dataset=lambda *args, **kwargs: dataset)
    loader = ReportSectionLoader(service, None, 1, "NLTHA")
    section = ReportSection(
        title="Vertical Displacements",
        result_type="VerticalDisplacements_Min",
        direction="",
        result_set_id=1,
        category="Joint",
    )
    return loader.get_sections_with_data([section])[0]


def _body(page_text: str, title: str) -> str:
    """Text after the section heading."""
    assert title in page_text
    return page_text.split(title, 1)[1]


def test_generic_element_section_prints_its_table_and_plot(pdf_text):
    (page,) = pdf_text([_column_shear_section()])

    body = _body(page, "Column Shears")
    assert "Column Shear [kN]" in body
    assert "1234.56" in body


def test_generic_joint_section_prints_its_table_and_plot(pdf_text):
    (page,) = pdf_text([_vertical_displacement_section()])

    body = _body(page, "Vertical Displacements")
    assert "Load Case" in body  # the plot's x axis; the rotated y label extracts split
    assert "-61.37" in body


def _rotation_section(result_type: str, name_column: str, tag_column: str):
    from gui.reporting.report_models import ReportSection

    top_10 = pd.DataFrame(
        {
            "Story": ["L2", "L1"],
            name_column: ["E7", "E3"],
            tag_column: ["R3", "R3"],
            "TH01": [1.2345, -0.8125],
            "Avg": [1.2345, 0.8125],
            "Max": [1.2345, 0.8125],
            "Min": [1.2345, 0.8125],
        }
    )
    element_data = {
        "top_10": top_10,
        "load_cases": ["TH01"],
        "stories": ["L2", "L1"],
        "plot_data_max": [("L2", 1, 1.2345)],
        "plot_data_min": [("L1", 0, -0.8125)],
    }
    return ReportSection(
        title=result_type,
        result_type=result_type,
        direction="",
        result_set_id=1,
        category="Element",
        element_data=element_data,
    )


@pytest.mark.parametrize(
    "result_type, name_column, tag_column, x_label",
    [
        ("BeamRotations", "Frame/Wall", "Hinge", "Beam Rotation [%]"),
        ("ColumnRotations", "Column", "Dir", "Column Rotation [%]"),
    ],
)
def test_rotation_sections_print_their_table_and_plot(
    pdf_text, result_type, name_column, tag_column, x_label
):
    (page,) = pdf_text([_rotation_section(result_type, name_column, tag_column)])

    body = _body(page, result_type)
    assert x_label in body
    assert tag_column in body
    assert "-0.81" in body


def test_report_tree_offers_only_joint_types_it_can_load(qt_app):
    from gui.reporting.report_checkbox_tree import ReportCheckboxTree

    stored = [
        "SoilPressures_Min",
        "VerticalDisplacements_Min",
        "JointDrifts_X",
        "JointAccelerations_Y",
        "JointDisplacements_X",
    ]
    data_service = SimpleNamespace(
        get_available_types=lambda ids: SimpleNamespace(joint_types=stored)
    )

    offered = ReportCheckboxTree._get_available_joint_types(None, 1, data_service)

    assert offered == ["SoilPressures_Min", "VerticalDisplacements_Min"]

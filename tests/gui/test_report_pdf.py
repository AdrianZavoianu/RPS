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
        try:
            return [document.getAllText(page).text() for page in range(document.pageCount())]
        finally:
            document.close()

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


def _loaded_joint_section(result_type: str, title: str, entries: list):
    """A joint section loaded from the real joint provider's output for `entries`."""
    from gui.reporting.report_models import ReportSection
    from gui.reporting.report_section_loader import ReportSectionLoader
    from services.result_service.providers import JointDatasetProvider

    repo = SimpleNamespace(get_all_for_type=lambda **kwargs: entries)
    stories = SimpleNamespace(stories=[SimpleNamespace(name="L02"), SimpleNamespace(name="L01")])
    provider = JointDatasetProvider(1, repo, story_provider=stories)
    loader = ReportSectionLoader(
        SimpleNamespace(get_joint_dataset=provider.get), None, None, 1, "NLTHA"
    )
    section = ReportSection(
        title=title, result_type=result_type, direction="", result_set_id=1, category="Joint"
    )
    return loader.get_sections_with_data([section])[0]


def _joint_entry(shell_object: str, unique_name: str, values: dict):
    return SimpleNamespace(
        shell_object=shell_object, unique_name=unique_name, results_matrix=values
    )


def _vertical_displacement_section():
    entries = [
        _joint_entry("F1", "11", {"TH01": -61.37, "TH02": -58.25}),
        _joint_entry("F2", "12", {"TH01": -40.0, "TH02": -44.5}),
    ]
    return _loaded_joint_section("VerticalDisplacements_Min", "Vertical Displacements", entries)


def _body(page_text: str, title: str) -> str:
    """Text after the section heading."""
    assert title in page_text
    return page_text.split(title, 1)[1]


def test_generic_element_section_prints_its_table_and_plot(pdf_text):
    (page,) = pdf_text([_column_shear_section()])

    body = _body(page, "Column Shears")
    assert "Column Shear [kN]" in body
    # Column shears are configured with 0 decimals
    assert "L2 C7 V2 1235 1100 1167 1235 1100" in body


def test_hinge_section_prints_one_row_per_hinge(pdf_text):
    from gui.reporting.report_models import ReportSection

    top_10 = pd.DataFrame(
        {
            "Story": ["GFL", "GFL"],
            "StoryOrder": [8, 8],
            "Wall": ["W12", "W12"],
            "Hinge": ["W12H3", "W12H4"],
            "TH01": [11.11, -4.85],
            "TH02": [16.03, 7.53],
            "Avg": [13.57, 1.34],
            "Max": [16.03, 7.53],
            "Min": [11.11, -4.85],
        }
    )
    element_data = {
        "all_data": top_10,
        "top_10": top_10,
        "load_cases": ["TH01", "TH02"],
        "stories": ["GFL"],
        "plot_data_max": [("GFL", 8, 11.11), ("GFL", 8, 16.03)],
        "plot_data_min": [("GFL", 8, -4.85), ("GFL", 8, 7.53)],
    }
    section = ReportSection(
        title="Wall Shear Hinges [mm]",
        result_type="WallShearHinges",
        direction="",
        result_set_id=1,
        category="Element",
        element_data=element_data,
    )

    (page,) = pdf_text([section])

    body = _body(page, "Wall Shear Hinges [mm]")
    assert "Story Wall Hinge TH01 TH02 Avg Max Min" in body
    assert "GFL W12 W12H4 -4.85 7.53 1.34 7.53 -4.85" in body
    assert "Wall Shear Hinge Displacement (mm)" in body


def test_generic_joint_section_prints_its_table_and_plot(pdf_text):
    (page,) = pdf_text([_vertical_displacement_section()])

    body = _body(page, "Vertical Displacements")
    assert "Load Case" in body  # the plot's x axis; the rotated y label extracts split
    assert "-61.37" in body
    # The provider's summary columns are not printed as identity columns
    assert "Averag" not in body and "Maximu" not in body
    # F1's Avg is printed once, signed like its load cases
    assert body.count("59.81") == body.count("-59.81") == 1


def test_joint_reaction_section_prints_signed_reactions(pdf_text):
    entries = [
        _joint_entry("Base-11", "629", {"TH01": 116.0, "TH02": -128.0}),
        _joint_entry("BML-1271", "1846", {"TH01": 676.0, "TH02": 682.0}),
    ]
    section = _loaded_joint_section(
        "JointReactions_Min", "Joint Reactions - Tension (Min FZ) [kN]", entries
    )

    (page,) = pdf_text([section])

    body = _body(page, "Joint Reactions - Tension (Min FZ) [kN]")
    assert "Shell Unique TH01 TH02 Avg Max Min" in body
    # Joint reactions are configured with 0 decimals; before, every table printed 2
    assert "Base-1 629 116 -128 -6 116 -128" in body
    assert "Load Case" in body


def test_story_joint_section_prints_a_story_table_and_scatter(pdf_text):
    entries = [
        _joint_entry("L02 - 1", "1", {"TH01": 1.25, "TH02": -0.6}),
        _joint_entry("L01 - 7", "70", {"TH01": 0.4, "TH02": 0.3}),
    ]
    section = _loaded_joint_section("JointDrifts_X", "Joint Drifts [%] - X Direction", entries)

    (page,) = pdf_text([section])

    body = _body(page, "Joint Drifts [%] - X Direction")
    assert "Story Joint Unique TH01 TH02 Avg Max Min" in body
    assert "L02 1 1 1.250 -0.600 0.325 1.250 -0.600" in body  # joint drifts: 3 decimals
    assert "Joint Drift X [%]" in body  # the plot's value axis
    assert "Load Case" not in body  # a story scatter, not the load-case scatter


def test_pushover_sections_print_shorthand_headers_and_their_key(pdf_text):
    """Before, every pushover header printed as "Push"; now Px1.. with a key under the title."""
    from config.result_config import get_config
    from gui.reporting.report_models import ReportSection
    from gui.reporting.report_section_loader import ReportSectionLoader
    from services.result_service.models import ResultDataset, ResultDatasetMeta

    names = ["Push Modal X", "Push Uniform X"]
    dataset = ResultDataset(
        meta=ResultDatasetMeta("Drifts", "X", 3, "Story Drifts"),
        data=pd.DataFrame(
            {
                "Story": ["GFL", "L01"],
                names[0]: [0.08, 0.73],
                names[1]: [0.08, 0.93],
                "Max": [0.08, 0.93],
            }
        ),
        config=get_config("Drifts_X"),
        load_case_columns=names,
        summary_columns=["Max"],
    )
    loader = ReportSectionLoader(
        SimpleNamespace(get_standard_dataset=lambda *args, **kwargs: dataset),
        None,
        SimpleNamespace(
            get_global_load_cases=lambda *args: ["Push Modal X_UX", "Push Uniform X_UX"]
        ),
        1,
        "Pushover",
    )
    title = "Story Drifts [%] - X Direction"
    section = ReportSection(title, "Drifts", "X", 3, "Global", analysis_context="Pushover")

    (page,) = pdf_text(loader.get_sections_with_data([section]))

    body = _body(page, title)
    assert "Px1 = Push Modal X" in body and "Px2 = Push Uniform X" in body
    assert "Story Px1 Px2 Max" in body
    assert "L01 0.73 0.93 0.93" in body
    assert "Push M" not in body.replace("Push Modal", "")


def test_soil_pressure_section_prints_its_configured_decimals(pdf_text):
    entries = [
        _joint_entry("F104", "33", {"TH01": -187.25, "TH02": -232.5}),
        _joint_entry("F105", "812", {"TH01": -89.0, "TH02": -97.0}),
    ]
    section = _loaded_joint_section("SoilPressures_Min", "Soil Pressures", entries)

    (page,) = pdf_text([section])

    # Soil pressures are configured with 1 decimal; before, the PDF printed none
    assert "F104 33 187.2 232.5 209.9 232.5 187.2" in _body(page, "Soil Pressures")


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

    # As a result set's joint cache lists them; the pushover Ux/Uy/Uz types are not reportable
    stored = [
        "JointDisplacements_Y",
        "JointDrifts_X",
        "SoilPressures_Min",
        "JointReactions_Min",
        "JointDisplacements_Ux",
        "JointAccelerations_Y",
        "VerticalDisplacements_Min",
        "JointDisplacements_X",
        "JointReactions_Max",
        "JointDisplacements_Uz",
    ]
    data_service = SimpleNamespace(
        get_available_types=lambda ids: SimpleNamespace(joint_types=stored)
    )

    offered = ReportCheckboxTree._get_available_joint_types(None, 1, data_service)

    assert offered == [
        "SoilPressures_Min",
        "VerticalDisplacements_Min",
        "JointReactions_Max",
        "JointReactions_Min",
        "JointDrifts_X",
        "JointAccelerations_Y",
        "JointDisplacements_X",
        "JointDisplacements_Y",
    ]


def test_report_tree_groups_story_joint_types_by_direction(qt_app, monkeypatch):
    from PyQt6.QtCore import Qt

    from gui.reporting.report_checkbox_tree import ReportCheckboxTree

    tree = ReportCheckboxTree()
    monkeypatch.setattr(tree, "_get_available_types", lambda *args: {})
    monkeypatch.setattr(tree, "_get_available_element_types", lambda *args: [])
    monkeypatch.setattr(tree, "_get_available_curve_directions", lambda *args: [])
    monkeypatch.setattr(
        tree,
        "_get_available_joint_types",
        lambda *args: [
            "SoilPressures_Min",
            "JointReactions_Max",
            "JointDrifts_X",
            "JointDrifts_Y",
            "JointAccelerations_X",
        ],
    )
    tree.populate_from_result_set(3, lambda: None)

    joints = tree.topLevelItem(0)
    children = [joints.child(i) for i in range(joints.childCount())]
    assert [child.text(0) for child in children] == [
        "Soil Pressures (Min)",
        "Joint Reactions - Compression (Max FZ) [kN]",
        "Joint Drifts [%]",
        "Joint Accelerations [g]",
    ]
    drifts = children[2]
    assert [drifts.child(i).text(0) for i in range(drifts.childCount())] == [
        "X Direction",
        "Y Direction",
    ]

    tree.select_all()
    sections = tree.get_selected_sections(3)
    assert [(s.category, s.result_type, s.direction, s.title) for s in sections] == [
        ("Joint", "SoilPressures_Min", "", "Soil Pressures (Min) [kN/m\u00b2]"),
        ("Joint", "JointReactions_Max", "", "Joint Reactions - Compression (Max FZ) [kN]"),
        ("Joint", "JointDrifts_X", "X", "Joint Drifts [%] - X Direction"),
        ("Joint", "JointDrifts_Y", "Y", "Joint Drifts [%] - Y Direction"),
        ("Joint", "JointAccelerations_X", "X", "Joint Accelerations [g] - X Direction"),
    ]

    drifts.child(1).setCheckState(0, Qt.CheckState.Unchecked)
    assert drifts.checkState(0) == Qt.CheckState.PartiallyChecked
    tree.deleteLater()


def test_report_tree_offers_hinge_sections(qt_app):
    from gui.reporting.report_checkbox_tree import ReportCheckboxTree

    stored = [
        "WallShears_V2",
        "WallShearHinges_Displacement",
        "BraceAxials_Max",
        "BraceAxialHinges_Displacement",
    ]
    data_service = SimpleNamespace(
        get_available_types=lambda ids: SimpleNamespace(element_types=stored)
    )

    offered = ReportCheckboxTree._get_available_element_types(None, 1, data_service)

    assert offered == ["WallShears", "WallShearHinges", "BraceAxials", "BraceAxialHinges"]
    assert [ReportCheckboxTree._element_title(t) for t in offered] == [
        "Wall Shears [kN]",
        "Wall Shear Hinges [mm]",
        "Brace Axials [kN]",
        "Brace Axial Hinges [mm]",
    ]

"""What each tree selection shows: the view, the data it asks for, titles and messages (plan R19).

Drives the two event-handler entry points with a recording result service, so it holds while
the per-view loader functions are merged into parameterised families.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest
from PyQt6.QtWidgets import QTableWidget

from config.analysis_types import AnalysisType
from gui.project_detail import event_handlers


class _Service:
    """Result service stand-in: records each call and answers with ``answer(name, args)``."""

    def __init__(self, answer):
        self.calls = []
        self._answer = answer

    def __getattr__(self, name):
        if not name.startswith("get_"):
            raise AttributeError(name)

        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return self._answer(name, args)

        return call


def _boom(name, args):
    raise RuntimeError("boom")


def _window(qt_app, answer, analysis_type="NLTHA"):
    sets = {1: "RS1", 2: "RS2"}
    window = SimpleNamespace(
        data_service=MagicMock(),
        _switch_context=MagicMock(),
        controller=MagicMock(),
        content_area=MagicMock(),
        view_controller=MagicMock(),
        result_service=_Service(answer),
    )
    window.data_service.get_result_set_by_id.side_effect = lambda rs: (
        SimpleNamespace(id=rs, name=sets[rs], analysis_type=analysis_type) if rs in sets else None
    )
    window.data_service.get_comparison_set_by_id.return_value = SimpleNamespace(
        result_set_ids=[1, 3, 2]
    )
    window.controller.get_active_context.return_value = (
        AnalysisType.PUSHOVER if analysis_type == "Pushover" else AnalysisType.NLTHA
    )
    window.content_area.beam_rotations_table = QTableWidget()
    window.view_controller.apply_mapping_to_headers.side_effect = lambda cols, rs: list(cols)
    return window


def _select(window, tree_type):
    event_handlers.on_browser_selection_changed(window, 1, "Envelopes", tree_type, "", 0)


def _table(table):
    headers = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
    cells = [
        [table.item(r, c).text() if table.item(r, c) else None for c in range(table.columnCount())]
        for r in range(table.rowCount())
    ]
    return headers, cells


# --- "All ..." point views ------------------------------------------------------------------

POINT_VIEWS = [
    (
        "AllQuadRotations",
        "get_all_quad_rotations_dataset",
        "All Quad Rotations",
        "Quad Rotation (%)",
        "No quad rotation data available",
        "Error loading all quad rotations",
    ),
    (
        "AllWallShearHingeDisplacements",
        "get_all_wall_shear_hinge_displacements_dataset",
        "All Wall Shear Hinge Displacements",
        "Wall Shear Hinge U2 Plastic Displacement (mm)",
        "No wall shear-hinge displacement data available",
        "Error loading all wall shear hinge displacements",
    ),
    (
        "AllBraceAxialHingeDisplacements",
        "get_all_brace_axial_hinge_displacements_dataset",
        "All Brace Axial Hinge Displacements",
        "Brace Axial Hinge U1 Plastic Displacement (mm)",
        "No brace axial-hinge displacement data available",
        "Error loading all brace axial hinge displacements",
    ),
    (
        "AllColumnRotations",
        "get_all_column_rotations_dataset",
        "All Column Rotations",
        "Column Rotation (%)",
        "No column rotation data available",
        "Error loading all column rotations",
    ),
    (
        "AllBeamRotations",
        "get_all_beam_rotations_dataset",
        "All Beam Rotations",
        "R3 Plastic Rotation (%)",
        "No beam rotation data available",
        "Error loading all beam rotations",
    ),
    (
        "AllBraceAxials",
        "get_all_brace_axials_dataset",
        "All Brace Axial Forces",
        "Brace Axial Force (kN)",
        "No brace axial data available",
        "Error loading all brace axial forces",
    ),
]


@pytest.mark.parametrize("analysis_type", ["NLTHA", "Pushover"])
@pytest.mark.parametrize("tree_type,getter,title,x_label,empty,error", POINT_VIEWS)
def test_point_view(qt_app, tree_type, getter, title, x_label, empty, error, analysis_type):
    frames = {"Max": pd.DataFrame({"Rotation": [1.0]}), "Min": pd.DataFrame({"Rotation": [-1.0]})}
    window = _window(qt_app, lambda name, args: frames[args[1]], analysis_type)
    area = window.content_area

    _select(window, tree_type)

    area.show_all_rotations.assert_called_once_with()
    assert window.result_service.calls == [(getter, (1, "Max"), {}), (getter, (1, "Min"), {})]
    area.all_rotations_widget.set_x_label.assert_called_once_with(x_label)
    args, kwargs = area.all_rotations_widget.load_dataset.call_args
    assert args == (frames["Max"], frames["Min"])
    assert kwargs == {"show_averages": analysis_type == "NLTHA"}
    area.content_title.setText.assert_called_with(title)
    area.show_message.assert_not_called()


@pytest.mark.parametrize("tree_type,getter,title,x_label,empty,error", POINT_VIEWS)
def test_point_view_without_data(qt_app, tree_type, getter, title, x_label, empty, error):
    window = _window(qt_app, lambda name, args: None if args[1] == "Max" else pd.DataFrame())
    area = window.content_area

    _select(window, tree_type)

    area.all_rotations_widget.clear_data.assert_called_once_with()
    area.all_rotations_widget.load_dataset.assert_not_called()
    area.content_title.setText.assert_called_with(title)
    area.show_message.assert_called_once_with(empty)


@pytest.mark.parametrize("tree_type,getter,title,x_label,empty,error", POINT_VIEWS)
def test_point_view_error(qt_app, tree_type, getter, title, x_label, empty, error):
    window = _window(qt_app, _boom)
    area = window.content_area

    _select(window, tree_type)

    area.all_rotations_widget.clear_data.assert_called_once_with()
    area.show_message.assert_called_once_with(f"{error}: boom", error=True)


# --- Comparison point views -----------------------------------------------------------------

COMPARISON_POINT_VIEWS = [
    (
        ("All", "QuadRotations"),
        "get_all_quad_rotations_dataset",
        "All Quad Rotations - RS1 vs RS2 Comparison",
        "All Quad Rotations Comparison",
        "Quad Rotation (%)",
        "No quad rotation data available for comparison",
        "Error loading all quad rotations comparison",
    ),
    (
        ("AllWallShearHinges", "WallShearHinges"),
        "get_all_wall_shear_hinge_displacements_dataset",
        "All Wall Shear Hinge Displacements - RS1 vs RS2 Comparison",
        "All Wall Shear Hinge Displacements Comparison",
        "Wall Shear Hinge U2 Plastic Displacement (mm)",
        "No wall shear-hinge displacement data available for comparison",
        "Error loading all wall shear hinge displacements comparison",
    ),
    (
        ("AllBraceAxialHinges", "BraceAxialHinges"),
        "get_all_brace_axial_hinge_displacements_dataset",
        "All Brace Axial Hinge Displacements - RS1 vs RS2 Comparison",
        "All Brace Axial Hinge Displacements Comparison",
        "Brace Axial Hinge U1 Plastic Displacement (mm)",
        "No brace axial-hinge displacement data available for comparison",
        "Error loading all brace axial hinge displacements comparison",
    ),
    (
        ("AllColumns", "ColumnRotations"),
        "get_all_column_rotations_dataset",
        "All Column Rotations - RS1 vs RS2 Comparison",
        "All Column Rotations Comparison",
        "Column Rotation (%)",
        "No column rotation data available for comparison",
        "Error loading all column rotations comparison",
    ),
    (
        ("AllBeams", "BeamRotations"),
        "get_all_beam_rotations_dataset",
        "All Beam Rotations - RS1 vs RS2 Comparison",
        "All Beam Rotations Comparison",
        "R3 Plastic Rotation (%)",
        "No beam rotation data available for comparison",
        "Error loading all beam rotations comparison",
    ),
]


def _compare(window, selection):
    direction, result_type = selection
    event_handlers.on_comparison_selected(window, 5, result_type, direction)


@pytest.mark.parametrize(
    "selection,getter,title,empty_title,x_label,empty,error", COMPARISON_POINT_VIEWS
)
def test_comparison_point_view(
    qt_app, selection, getter, title, empty_title, x_label, empty, error
):
    def answer(name, args):
        result_set_id, max_min = args
        if result_set_id == 2 and max_min == "Max":
            return pd.DataFrame()
        return pd.DataFrame({"Rotation": [result_set_id * (1 if max_min == "Max" else -1)]})

    window = _window(qt_app, answer)
    area = window.content_area

    _compare(window, selection)

    area.show_comparison_rotations.assert_called_once_with()
    assert window.result_service.calls == [
        (getter, (rs, max_min), {}) for rs in (1, 2) for max_min in ("Max", "Min")
    ]
    area.comparison_all_rotations_widget.set_x_label.assert_called_once_with(x_label)
    [datasets], _ = area.comparison_all_rotations_widget.load_comparison_datasets.call_args
    assert [(name, frame["Rotation"].tolist()) for name, frame in datasets] == [
        ("RS1", [1, -1]),
        ("RS2", [-2]),
    ]
    area.content_title.setText.assert_called_with(title)


@pytest.mark.parametrize(
    "selection,getter,title,empty_title,x_label,empty,error", COMPARISON_POINT_VIEWS
)
def test_comparison_point_view_without_data(
    qt_app, selection, getter, title, empty_title, x_label, empty, error
):
    window = _window(qt_app, lambda name, args: None)
    area = window.content_area

    _compare(window, selection)

    area.comparison_all_rotations_widget.clear_data.assert_called_once_with()
    area.content_title.setText.assert_called_with(empty_title)
    area.show_message.assert_called_once_with(empty)


@pytest.mark.parametrize(
    "selection,getter,title,empty_title,x_label,empty,error", COMPARISON_POINT_VIEWS
)
def test_comparison_point_view_error(
    qt_app, selection, getter, title, empty_title, x_label, empty, error
):
    window = _window(qt_app, _boom)
    area = window.content_area

    _compare(window, selection)

    area.comparison_all_rotations_widget.clear_data.assert_called_once_with()
    area.show_message.assert_called_once_with(f"{error}: boom", error=True)


# --- Foundation and joint-reaction views ----------------------------------------------------


def _joint_dataset():
    data = pd.DataFrame(
        {"Shell Object": ["F1"], "Unique Name": ["7"], "TH01": [-1.5], "Max": [-1.5]}
    )
    return SimpleNamespace(
        data=data,
        load_case_columns=["TH01"],
        summary_columns=["Max"],
        meta=SimpleNamespace(display_name="Display name"),
        config=SimpleNamespace(color_scheme="blue_orange", decimal_places=2),
    )


JOINT_PLOTS = [
    (
        "AllSoilPressures",
        "SoilPressures_Min",
        "Soil Pressures (Min)",
        {},
        "No soil pressure data available",
        "Error loading soil pressures",
    ),
    (
        "AllVerticalDisplacements",
        "VerticalDisplacements_Min",
        "Vertical Displacements (Min)",
        {"result_type": "VerticalDisplacements"},
        "No vertical displacement data available",
        "Error loading vertical displacements",
    ),
    (
        "AllJointReactionsMax",
        "JointReactions_Max",
        "Joint Reactions - Compression (Max FZ)",
        {"value_label": "Reaction FZ - Compression (kN)"},
        "No joint reaction data available",
        "Error loading joint reactions",
    ),
    (
        "AllJointReactionsMin",
        "JointReactions_Min",
        "Joint Reactions - Tension (Min FZ)",
        {"value_label": "Reaction FZ - Tension (kN)"},
        "No joint reaction data available",
        "Error loading joint reactions",
    ),
]


@pytest.mark.parametrize("analysis_type", ["NLTHA", "Pushover"])
@pytest.mark.parametrize("tree_type,result_type,title,extra,empty,error", JOINT_PLOTS)
def test_joint_plot(qt_app, tree_type, result_type, title, extra, empty, error, analysis_type):
    dataset = _joint_dataset()
    window = _window(qt_app, lambda name, args: dataset, analysis_type)
    area = window.content_area

    _select(window, tree_type)

    area.show_soil_pressure.assert_called_once_with()
    assert window.result_service.calls == [
        ("get_joint_dataset", (result_type, 1), {"is_pushover": analysis_type == "Pushover"})
    ]
    area.soil_pressure_plot_widget.load_dataset.assert_called_once_with(
        dataset.data, ["TH01"], **extra
    )
    area.content_title.setText.assert_called_with(f"{title} - Distribution by Load Case")


@pytest.mark.parametrize("tree_type,result_type,title,extra,empty,error", JOINT_PLOTS)
def test_joint_plot_without_data(qt_app, tree_type, result_type, title, extra, empty, error):
    window = _window(qt_app, lambda name, args: None)
    area = window.content_area

    _select(window, tree_type)

    area.soil_pressure_plot_widget.clear_data.assert_called_once_with()
    area.content_title.setText.assert_called_with(title)
    area.show_message.assert_called_once_with(empty)


@pytest.mark.parametrize("tree_type,result_type,title,extra,empty,error", JOINT_PLOTS)
def test_joint_plot_error(qt_app, tree_type, result_type, title, extra, empty, error):
    window = _window(qt_app, _boom)
    area = window.content_area

    _select(window, tree_type)

    area.soil_pressure_plot_widget.clear_data.assert_called_once_with()
    area.show_message.assert_called_once_with(f"{error}: boom", error=True)


JOINT_TABLES = [
    (
        "SoilPressuresTable",
        "SoilPressures_Min",
        "Soil Pressures (Min)",
        "No soil pressure data available",
        "Error loading soil pressures table",
    ),
    (
        "VerticalDisplacementsTable",
        "VerticalDisplacements_Min",
        "Vertical Displacements (Min)",
        "No vertical displacement data available",
        "Error loading vertical displacements table",
    ),
    (
        "JointReactionsMaxTable",
        "JointReactions_Max",
        "Joint Reactions - Compression (Max FZ)",
        "No joint reaction data available",
        "Error loading joint reactions table",
    ),
    (
        "JointReactionsMinTable",
        "JointReactions_Min",
        "Joint Reactions - Tension (Min FZ)",
        "No joint reaction data available",
        "Error loading joint reactions table",
    ),
]


@pytest.mark.parametrize("tree_type,result_type,title,empty,error", JOINT_TABLES)
def test_joint_table(qt_app, tree_type, result_type, title, empty, error):
    window = _window(qt_app, lambda name, args: _joint_dataset())
    area = window.content_area

    _select(window, tree_type)

    area.show_beam_table.assert_called_once_with()
    assert window.result_service.calls == [
        ("get_joint_dataset", (result_type, 1), {"is_pushover": False})
    ]
    area.content_title.setText.assert_called_with("Display name")
    headers, cells = _table(area.beam_rotations_table)
    assert headers == ["Shell Object", "Unique Name", "TH01", "Max"]
    assert [cells[0][0], cells[0][1]] == ["F1", "7"]
    assert len(cells) == 1
    area.show_message.assert_not_called()


@pytest.mark.parametrize(
    "tree_type,result_type,expected",
    [
        ("SoilPressuresTable", "SoilPressures_Min", ["-630.5", "-630.5"]),
        ("VerticalDisplacementsTable", "VerticalDisplacements_Min", ["-630.46", "-630.46"]),
        ("JointReactionsMaxTable", "JointReactions_Max", ["-630", "-630"]),
        ("JointReactionsMinTable", "JointReactions_Min", ["-630", "-630"]),
    ],
)
def test_joint_table_uses_the_configured_decimals(qt_app, tree_type, result_type, expected):
    from config.result_config import get_config

    dataset = _joint_dataset()
    dataset.data = dataset.data.assign(TH01=[-630.456], Max=[-630.456])
    dataset.config = get_config(result_type)
    window = _window(qt_app, lambda name, args: dataset)

    _select(window, tree_type)

    _, cells = _table(window.content_area.beam_rotations_table)
    assert cells[0][2:] == expected


@pytest.mark.parametrize("tree_type,result_type,title,empty,error", JOINT_TABLES)
def test_joint_table_without_data(qt_app, tree_type, result_type, title, empty, error):
    window = _window(qt_app, lambda name, args: None)
    area = window.content_area

    _select(window, tree_type)

    area.content_title.setText.assert_called_with(title)
    assert _table(area.beam_rotations_table) == (["Message"], [[empty]])
    area.show_message.assert_called_once_with(empty)


@pytest.mark.parametrize("tree_type,result_type,title,empty,error", JOINT_TABLES)
def test_joint_table_error(qt_app, tree_type, result_type, title, empty, error):
    window = _window(qt_app, _boom)
    area = window.content_area

    _select(window, tree_type)

    area.show_message.assert_called_once_with(f"{error}: boom", error=True)


# --- Element tables ---------------------------------------------------------------------------

ELEMENT_TABLES = [
    (
        "BeamRotationsTable",
        "get_beam_rotations_table_dataset",
        "Beam Rotations - R3 Plastic (%)",
        "Beam Rotations - R3 Plastic",
        "No beam rotation data available",
        "Error loading beam rotations table",
        pd.DataFrame(
            {
                "Story": ["L1"],
                "Frame/Wall": ["B1"],
                "Unique Name": ["101"],
                "Step Type": ["Max"],
                "Hinge": ["H1"],
                "Generated Hinge": ["G1"],
                "Rel Dist": [0.5],
                "TH01": [1.25],
                "Avg": [1.25],
                "Max": [1.25],
                "Min": [1.25],
            }
        ),
    ),
    (
        "BraceAxialsTable",
        "get_brace_axials_table_dataset",
        "Brace Axial Forces (kN)",
        "Brace Axial Forces",
        "No brace axial data available",
        "Error loading brace axial table",
        pd.DataFrame(
            {
                "Story": ["L1"],
                "Brace": ["D1"],
                "TH01_Min": [-12.0],
                "TH01_Max": [10.0],
                "Avg Max": [10.0],
                "Avg Min": [-12.0],
                "Max": [10.0],
                "Min": [-12.0],
            }
        ),
    ),
]


def test_brace_axial_table_uses_the_result_type_decimals(qt_app):
    """Brace axials are configured with 0 decimals; the table follows the config."""
    frame = pd.DataFrame(
        {
            "Story": ["L1"],
            "Brace": ["D1"],
            "TH01_Min": [-512.4],
            "TH01_Max": [301.6],
            "Avg Max": [301.6],
            "Avg Min": [-512.4],
            "Max": [301.6],
            "Min": [-512.4],
        }
    )
    window = _window(qt_app, lambda name, args: frame)

    _select(window, "BraceAxialsTable")

    _, cells = _table(window.content_area.beam_rotations_table)
    assert cells[0][2:] == ["-512", "302", "302", "-512", "302", "-512"]


@pytest.mark.parametrize("tree_type,getter,title,empty_title,empty,error,frame", ELEMENT_TABLES)
def test_element_table(qt_app, tree_type, getter, title, empty_title, empty, error, frame):
    window = _window(qt_app, lambda name, args: frame)
    area = window.content_area

    _select(window, tree_type)

    area.show_beam_table.assert_called_once_with()
    assert window.result_service.calls == [(getter, (1,), {})]
    area.content_title.setText.assert_called_with(title)
    headers, cells = _table(area.beam_rotations_table)
    assert headers == list(frame.columns)
    assert cells[0][:2] == [str(v) for v in frame.iloc[0, :2]]
    area.show_message.assert_not_called()


@pytest.mark.parametrize("tree_type,getter,title,empty_title,empty,error,frame", ELEMENT_TABLES)
def test_element_table_without_data(
    qt_app, tree_type, getter, title, empty_title, empty, error, frame
):
    window = _window(qt_app, lambda name, args: pd.DataFrame())
    area = window.content_area

    _select(window, tree_type)

    area.content_title.setText.assert_called_with(empty_title)
    assert _table(area.beam_rotations_table) == (["Message"], [[empty]])
    area.show_message.assert_called_once_with(empty)


@pytest.mark.parametrize("tree_type,getter,title,empty_title,empty,error,frame", ELEMENT_TABLES)
def test_element_table_error(qt_app, tree_type, getter, title, empty_title, empty, error, frame):
    window = _window(qt_app, _boom)
    area = window.content_area

    _select(window, tree_type)

    area.show_message.assert_called_once_with(f"{error}: boom", error=True)


# --- Story-scoped joint views -----------------------------------------------------------------

STORY_JOINT_ROUTES = [
    (f"{prefix}{name}{axis}{suffix}", f"{name}_{axis}", kind)
    for name in ("JointDrifts", "JointAccelerations", "JointDisplacements")
    for axis in ("X", "Y")
    for prefix, suffix, kind in (("All", "", "plot"), ("", "Table", "table"))
]


@pytest.mark.parametrize("tree_type,result_type,kind", STORY_JOINT_ROUTES)
def test_story_joint_route(qt_app, tree_type, result_type, kind):
    window = _window(qt_app, lambda name, args: None)
    area = window.content_area

    _select(window, tree_type)

    shown = area.show_soil_pressure if kind == "plot" else area.show_beam_table
    shown.assert_called_once_with()
    assert window.result_service.calls == [
        ("get_joint_dataset", (result_type, 1), {"is_pushover": False})
    ]
    assert window.story_joint_view == {
        "kind": kind,
        "result_type": result_type,
        "result_set_id": 1,
    }
    area.hide_story_selector.assert_called_once_with()


# --- Pushover joint displacements (story-scoped, one route pair per component) ----------------

PUSHOVER_JOINT_DISPLACEMENT_ROUTES = [
    (f"{prefix}JointDisplacements{component}{suffix}", f"JointDisplacements_{component}", kind)
    for component in ("Ux", "Uy", "Uz")
    for prefix, suffix, kind in (("All", "", "plot"), ("", "Table", "table"))
]


def _pushover_joint_dataset(result_type):
    from config.result_config import get_config

    data = pd.DataFrame(
        {
            "Story": ["PLR", "PLR", "L07"],
            "Label": ["1", "2", "1"],
            "Unique Name": ["171", "172", "288"],
            "Push Modal X": [260.777, 12.04, 200.0],
        }
    )
    return SimpleNamespace(
        data=data,
        load_case_columns=["Push Modal X"],
        summary_columns=[],
        meta=SimpleNamespace(display_name=f"{result_type} display"),
        config=get_config(result_type),
    )


@pytest.mark.parametrize("tree_type,result_type,kind", PUSHOVER_JOINT_DISPLACEMENT_ROUTES)
def test_pushover_joint_displacement_route(qt_app, tree_type, result_type, kind):
    window = _window(qt_app, lambda name, args: _pushover_joint_dataset(args[0]), "Pushover")
    window.current_joint_story = None
    area = window.content_area

    event_handlers.on_browser_selection_changed(window, 1, "Pushover", tree_type, "", -7)

    shown = area.show_soil_pressure if kind == "plot" else area.show_beam_table
    shown.assert_called_once_with()
    assert window.result_service.calls == [
        ("get_joint_dataset", (result_type, 1), {"is_pushover": True})
    ]
    area.set_story_options.assert_called_once_with(["PLR", "L07"], "PLR")
    component = result_type.rsplit("_", 1)[1]
    if kind == "plot":
        frame, load_cases = area.soil_pressure_plot_widget.load_dataset.call_args.args
        assert frame["Label"].tolist() == ["1", "2"]
        assert load_cases == ["Push Modal X"]
        assert area.soil_pressure_plot_widget.load_dataset.call_args.kwargs == {
            "result_type": result_type,
            "value_label": f"Joint Displacement {component} (mm)",
        }
        area.content_title.setText.assert_called_with(f"Joint Displacements - {component} - PLR")
    else:
        headers, cells = _table(area.beam_rotations_table)
        assert headers == ["Joint", "Unique Name", "Push Modal X"]
        # The configured one decimal for joint displacements
        assert cells == [["1", "171", "260.8"], ["2", "172", "12.0"]]
        area.content_title.setText.assert_called_with(f"{result_type} display - PLR")
    area.show_message.assert_not_called()


# --- Result set summary ---------------------------------------------------------------------

SUMMARY_HEADERS = [
    "Result",
    "Governing Value",
    "Location",
    "Load Case",
    "Mean at Location",
    "Load Cases",
]


def _summary_row(label, value, load_case, mean, decimals, **location):
    from services.result_service.summary_builder import SummaryRow

    keys = {"story": None, "element": None, "joint": None, "unique_name": None, **location}
    return SummaryRow(
        cache_type="T",
        direction=None,
        label=label,
        value=value,
        load_case=load_case,
        mean=mean,
        load_case_count=2,
        decimal_places=decimals,
        **keys,
    )


@pytest.mark.parametrize("analysis_type", ["NLTHA", "Pushover"])
def test_result_set_summary(qt_app, analysis_type):
    from services.result_service.summary_builder import ResultSetSummary

    pushover = analysis_type == "Pushover"
    rows = (
        _summary_row("Story Drifts [%] - X Direction", 2.584, "TH03", None if pushover else 1.5, 2, story="GFL"),
        _summary_row("Min Axial Force [kN]", -7567.4, "TH01", None if pushover else -6937.0, 0, element="C33", story="GFL"),
        _summary_row("Joint Reactions - Tension (Min FZ) [kN]", -1842.0, "TH02", None if pushover else -1270.0, 0, joint="Base-117", unique_name="641"),
    )  # fmt: skip
    summary = ResultSetSummary(result_set_id=1, is_pushover=pushover, rows=rows)
    window = _window(qt_app, lambda name, args: summary, analysis_type)
    # Pushover sets show their load cases under the set's shorthand names
    window.view_controller.apply_mapping_to_headers.side_effect = lambda cols, rs: [
        f"<{col}>" for col in cols
    ]
    area = window.content_area

    event_handlers.on_browser_selection_changed(window, 1, analysis_type, "ResultSetSummary", "", 0)

    area.show_beam_table.assert_called_once_with()
    assert window.result_service.calls == [("get_result_set_summary", (1, pushover), {})]
    headers, cells = _table(area.beam_rotations_table)
    assert headers == SUMMARY_HEADERS
    # Each row keeps its own decimals; a pushover mean is blank, not zero
    assert cells == [
        ["Story Drifts [%] - X Direction", "2.58", "GFL", "<TH03>", "" if pushover else "1.50", "2"],
        ["Min Axial Force [kN]", "-7567", "C33, GFL", "<TH01>", "" if pushover else "-6937", "2"],
        ["Joint Reactions - Tension (Min FZ) [kN]", "-1842", "Base-117 (Unique Name 641)", "<TH02>", "" if pushover else "-1270", "2"],
    ]  # fmt: skip
    area.content_title.setText.assert_called_with("Summary - Governing Values")
    area.show_message.assert_not_called()


def test_result_set_summary_without_results(qt_app):
    from services.result_service.summary_builder import ResultSetSummary

    empty = ResultSetSummary(result_set_id=1, is_pushover=False, rows=())
    window = _window(qt_app, lambda name, args: empty)
    area = window.content_area

    _select(window, "ResultSetSummary")

    area.show_message.assert_called_once_with("No results stored for this result set")
    area.content_title.setText.assert_called_with("Summary - Governing Values")


def test_result_set_summary_error(qt_app):
    window = _window(qt_app, _boom)
    area = window.content_area

    _select(window, "ResultSetSummary")

    area.show_message.assert_called_once_with("Error loading summary: boom", error=True)

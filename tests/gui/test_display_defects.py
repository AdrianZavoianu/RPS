"""Regressions for the R10 display defects, on the real widgets.

GUI modules are imported inside the tests, after qt_app exists.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pandas as pd

SRC = Path(__file__).resolve().parents[2] / "src"


def _axis_label(plot_widget, side="bottom") -> str:
    return plot_widget.getAxis(side).labelText


def test_hinge_comparison_keeps_its_displacement_label(qt_app):
    from gui.comparison_all_rotations_widget import ComparisonAllRotationsWidget

    widget = ComparisonAllRotationsWidget()
    frame = pd.DataFrame(
        {
            "Element": ["W1", "W1"],
            "Story": ["L2", "L1"],
            "LoadCase": ["TH01", "TH01"],
            "Rotation": [3.5, 1.2],
            "StoryOrder": [0, 1],
            "StoryIndex": [0, 1],
        }
    )

    widget.set_x_label("Wall Shear Hinge U2 Plastic Displacement (mm)")
    widget.load_comparison_datasets([("DES", frame), ("MCE", frame)])

    assert _axis_label(widget.plot_widget) == "Wall Shear Hinge U2 Plastic Displacement (mm)"


def _maxmin(columns: dict):
    from services.result_service.models import MaxMinDataset, ResultDatasetMeta

    data = pd.DataFrame({"Story": ["L2", "L1"], **columns})
    meta = ResultDatasetMeta(
        result_type="Drifts", direction=None, result_set_id=1, display_name="Drifts"
    )
    return MaxMinDataset(meta=meta, data=data, directions=("X", "Y"))


def test_combined_responses_list_each_load_case(qt_app):
    from gui.combined_responses_widget import CombinedResponsesWidget

    widget = CombinedResponsesWidget()
    drifts = _maxmin(
        {
            "Max_MCE_TH01_X": [0.4, 0.2],
            "Min_MCE_TH01_X": [-0.4, -0.2],
            "Max_MCE_TH02_X": [0.5, 0.3],
            "Min_MCE_TH02_X": [-0.5, -0.3],
            "Max_MCE_TH01_Y": [0.1, 0.1],
            "Min_MCE_TH01_Y": [-0.1, -0.1],
        }
    )

    widget.load_datasets({"Drifts": drifts})

    combo = [widget.loadcase_combo.itemText(i) for i in range(widget.loadcase_combo.count())]
    assert combo == ["Average", "MCE_TH01", "MCE_TH02"]


def test_combined_responses_keep_a_finite_axis_when_a_story_has_no_values(qt_app):
    """A story without values has no average (NaN); the value axis must ignore it."""
    import math

    from gui.combined_responses_widget import CombinedResponsesWidget

    widget = CombinedResponsesWidget()
    drifts = _maxmin(
        {
            "Max_TH01_X": [float("nan"), 0.2],
            "Min_TH01_X": [float("nan"), -0.2],
            "Max_TH01_Y": [0.1, 0.1],
            "Min_TH01_Y": [-0.1, -0.1],
        }
    )

    widget.load_datasets({"Drifts": drifts})

    (x_min, x_max), _ = widget.plots["Drifts"].getPlotItem().getViewBox().viewRange()
    assert math.isfinite(x_min) and math.isfinite(x_max)
    assert x_min <= 0.0 and x_max >= 0.2


def test_combined_responses_set_their_own_title(qt_app):
    from types import SimpleNamespace

    from gui.project_detail.content import build_content_area
    from gui.project_detail.loaders.combined import load_combined_responses

    area = build_content_area()
    area.content_title.setText("Story Drifts - X Direction")
    drifts = _maxmin({"Max_TH01_X": [0.4, 0.2], "Min_TH01_X": [-0.4, -0.2]})
    window = SimpleNamespace(
        result_service=SimpleNamespace(
            get_maxmin_dataset=lambda base_result_type, result_set_id: (
                drifts if base_result_type == "Drifts" else None
            )
        )
    )

    load_combined_responses(window, 1, area)

    assert area.content_title.text() == "Combined Responses"


def test_clearing_the_joint_scatter_forgets_inspected_points(qt_app):
    from gui.comparison_joint_scatter_widget import ComparisonJointScatterWidget

    widget = ComparisonJointScatterWidget()
    frame = pd.DataFrame(
        {"Shell Object": ["F1", "F2"], "Unique Name": ["F1", "F2"], "TH01": [-10.0, -12.0]}
    )
    widget.load_comparison_datasets(
        [("DES", frame, ["TH01"]), ("MCE", frame, ["TH01"])], "SoilPressures"
    )
    assert widget._inspector._entries

    widget.clear_data()

    assert widget._inspector._entries == []


def test_no_plain_string_holds_doubled_braces():
    """'{{' is only an escape inside an f-string; in a plain stylesheet Qt drops the rule."""
    offenders = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        in_fstring = {
            id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values
        }
        offenders += [
            f"{path.relative_to(SRC)}:{node.lineno}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and "{{" in node.value
            and id(node) not in in_fstring
        ]
    assert offenders == []

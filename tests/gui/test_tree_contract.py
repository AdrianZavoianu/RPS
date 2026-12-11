"""Tree contract: what the results tree shows and emits, pinned before R14 changes the builders.

For each scenario the browser is populated and every node is recorded in depth-first order:
its path, text, complete UserRole data, flags, expansion, semantic icon and whether an icon
is set. Then every node is clicked in that order and the signals each click emits are
recorded. The golden file was written from the builders as they stood before R14
(`python -m tests.gui.test_tree_contract` regenerates it; only do so for an intended change).
GUI modules are imported inside functions, after qt_app exists.
"""

from __future__ import annotations

import copy
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

GOLDEN = Path(__file__).with_name("golden") / "tree_contract.json"

SIGNALS = (
    "selection_changed",
    "comparison_selected",
    "comparison_element_selected",
    "result_set_rename_requested",
    "result_set_delete_requested",
    "comparison_set_edit_requested",
    "comparison_set_rename_requested",
    "comparison_set_delete_requested",
    "manage_results_requested",
)


@dataclass
class _ResultSet:
    id: int
    name: str
    analysis_type: str


@dataclass
class _Element:
    id: int
    name: str
    element_type: str


@dataclass
class _Case:
    id: int
    name: str
    direction: str
    result_set_id: int


@dataclass
class _Comparison:
    id: int
    name: str
    result_set_ids: List[int]
    result_types: List[str] = field(default_factory=list)


ELEMENTS = [
    _Element(1, "P1", "Wall"),
    _Element(2, "P2", "Wall"),
    _Element(3, "C1", "Column"),
    _Element(4, "B1", "Beam"),
    _Element(5, "D1", "Brace"),
    _Element(6, "Q1", "Quad"),
]

ELEMENT_TYPES = {
    "WallShears",
    "QuadRotations",
    "WallShearHinges",
    "ColumnShears",
    "ColumnAxials",
    "ColumnRotations",
    "BeamRotations",
    "BraceAxials",
    "BraceAxialHinges",
}
GLOBAL_TYPES = {"Drifts", "Accelerations", "Forces", "Displacements"}
JOINT_TYPES = {
    "SoilPressures",
    "SoilPressures_Min",
    "VerticalDisplacements",
    "VerticalDisplacements_Min",
    "JointReactions",
    "JointReactions_Max",
    "JointReactions_Min",
    "JointDrifts",
    "JointDrifts_X",
    "JointDrifts_Y",
    "JointAccelerations",
    "JointAccelerations_X",
    "JointAccelerations_Y",
    "JointDisplacements",
    "JointDisplacements_X",
    "JointDisplacements_Y",
}
EVERYTHING = GLOBAL_TYPES | ELEMENT_TYPES | JOINT_TYPES | {"TimeSeriesGlobal"}

PUSHOVER_CASES = [
    _Case(11, "Push_Mod_X+", "X", 3),
    _Case(12, "Push_Mod_X-", "X", 3),
    _Case(13, "Push_Mod_Y+", "Y", 3),
]


def scenarios():
    """(name, populate_tree kwargs) pairs."""
    nltha_dense = _ResultSet(1, "DES", "NLTHA")
    nltha_sparse = _ResultSet(2, "SLE", "NLTHA")
    pushover = _ResultSet(3, "PUSH", "Pushover")
    pushover_x_only = _ResultSet(4, "PUSH-X", "Pushover")
    return [
        (
            "dense_and_sparse_nltha",
            dict(
                result_sets=[nltha_dense, nltha_sparse],
                stories=[],
                elements=ELEMENTS,
                available_result_types={1: set(EVERYTHING), 2: {"Drifts", "JointDrifts_X"}},
                time_series_load_cases={1: ["TH01", "TH02"]},
            ),
        ),
        (
            "joint_x_only_and_y_only",
            dict(
                result_sets=[nltha_dense],
                stories=[],
                elements=ELEMENTS,
                available_result_types={
                    1: {
                        "JointDrifts",
                        "JointDrifts_X",
                        "JointAccelerations",
                        "JointAccelerations_Y",
                        "JointDisplacements",
                        "JointDisplacements_X",
                    }
                },
            ),
        ),
        (
            "element_types_without_elements",
            dict(
                result_sets=[nltha_dense],
                stories=[],
                elements=[],
                available_result_types={1: GLOBAL_TYPES | ELEMENT_TYPES},
            ),
        ),
        (
            "pushover",
            dict(
                result_sets=[pushover, pushover_x_only],
                stories=[],
                elements=ELEMENTS,
                available_result_types={
                    3: GLOBAL_TYPES | ELEMENT_TYPES | JOINT_TYPES,
                    4: {"Drifts"},
                },
                pushover_cases={3: PUSHOVER_CASES, 4: [_Case(21, "Push_X+", "X", 4)]},
            ),
        ),
        (
            "mixed_with_comparisons",
            dict(
                result_sets=[nltha_dense, nltha_sparse, pushover],
                stories=[],
                elements=ELEMENTS,
                available_result_types={
                    1: set(EVERYTHING),
                    2: set(EVERYTHING),
                    3: GLOBAL_TYPES,
                },
                comparison_sets=[
                    _Comparison(
                        7,
                        "DES vs SLE",
                        [1, 2],
                        sorted(GLOBAL_TYPES | ELEMENT_TYPES)
                        + ["SoilPressures", "VerticalDisplacements", "JointReactions"],
                    ),
                    _Comparison(8, "Drifts only", [1, 2], ["Drifts"]),
                ],
                pushover_cases={3: PUSHOVER_CASES},
                time_series_load_cases={1: ["TH01"], 2: ["TH01", "TH03"]},
            ),
        ),
    ]


def _plain(value):
    return json.loads(json.dumps(value, sort_keys=True, default=repr))


def snapshot(browser) -> dict:
    """Nodes in depth-first order, then the signals each node's click emits."""
    from PyQt6.QtCore import Qt

    from gui.icons.tree_binding import icon_id_for_tree_data

    nodes, items = [], []

    def visit(parent, path, ancestors):
        for index in range(parent.childCount()):
            item = parent.child(index)
            data = item.data(0, Qt.ItemDataRole.UserRole)
            node_path = path + [item.text(0)]
            nodes.append(
                {
                    "path": " / ".join(node_path),
                    "data": _plain(data),
                    "flags": item.flags().value,
                    "expanded": item.isExpanded(),
                    "icon": (
                        icon_id_for_tree_data(data, ancestors) if isinstance(data, dict) else None
                    ),
                    "has_icon": not item.icon(0).isNull(),
                }
            )
            items.append(item)
            next_ancestors = (data,) + ancestors if isinstance(data, dict) else ancestors
            visit(item, node_path, next_ancestors)

    visit(browser.tree.invisibleRootItem(), [], ())

    emitted = []
    for name in SIGNALS:
        getattr(browser, name).connect(
            lambda *args, name=name: emitted.append([name] + _plain(list(args)))
        )
    clicks = []
    for node, item in zip(nodes, items):
        emitted.clear()
        browser.on_item_clicked(item, 0)
        clicks.append({"path": node["path"], "emitted": list(emitted)})
    return {"nodes": nodes, "clicks": clicks}


def build_all() -> dict:
    from gui.tree_browser import ResultsTreeBrowser

    result = {}
    for name, kwargs in scenarios():
        browser = ResultsTreeBrowser(project_id=1)
        try:
            browser.populate_tree(**kwargs)
            result[name] = snapshot(browser)
        finally:
            browser.deleteLater()
    return result


def _differences(expected: dict, actual: dict) -> List[str]:
    found = []
    for name in sorted(set(expected) | set(actual)):
        if name not in expected or name not in actual:
            found.append(f"{name}: scenario missing on one side")
            continue
        for part in ("nodes", "clicks"):
            old, new = expected[name][part], actual[name][part]
            for index, (a, b) in enumerate(zip(old, new)):
                if a != b:
                    found.append(f"{name} {part}[{index}]: {a} != {b}")
                    break
            if len(old) != len(new):
                found.append(f"{name} {part}: {len(old)} entries expected, {len(new)} found")
    return found


def test_tree_matches_the_pre_r14_contract(qt_app):
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert _differences(expected, build_all()) == []


def test_every_node_has_a_label(qt_app):
    unlabelled = [
        f"{name}: {node['path']}"
        for name, tree in build_all().items()
        for node in tree["nodes"]
        if not node["path"].rsplit(" / ", 1)[-1].strip()
    ]
    assert unlabelled == []


def test_contract_detects_a_changed_payload_and_a_reordered_child(qt_app):
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    nodes = expected["mixed_with_comparisons"]["nodes"]
    leaf = next(index for index, node in enumerate(nodes) if node["data"].get("direction"))

    changed = copy.deepcopy(expected)
    changed["mixed_with_comparisons"]["nodes"][leaf]["data"]["direction"] = "Z"
    assert _differences(changed, expected)

    reordered = copy.deepcopy(expected)
    sibling_nodes = reordered["mixed_with_comparisons"]["nodes"]
    sibling_nodes[leaf], sibling_nodes[leaf + 1] = sibling_nodes[leaf + 1], sibling_nodes[leaf]
    assert _differences(reordered, expected)


if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication

    _app = QApplication(sys.argv[:1])
    GOLDEN.parent.mkdir(exist_ok=True)
    GOLDEN.write_text(json.dumps(build_all(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {GOLDEN}")

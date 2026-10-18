"""Presentation bindings for existing tree dictionaries; never mutate dispatch data."""

from collections.abc import Mapping, Sequence

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem

from .qt_adapter import get_icon
from .result_bindings import RESULT_ICONS

_CATEGORIES = {
    "Global": "object.global-results",
    "Element": "object.element-results",
    "Elements": "object.element-results",
    "Joint": "object.joint-results",
    "Joints": "object.joint-results",
    "Envelopes": "result.envelope",
    "Time-Series": "result.time-series",
}
_ELEMENTS = {
    "Walls": "object.wall",
    "Columns": "object.column",
    "Beams": "object.beam",
    "Braces": "object.brace",
}
_RESULTS = dict(RESULT_ICONS) | {
    "SoilPressures": "result.soil-pressure",
    "VerticalDisplacements": "result.vertical-displacement",
    "JointReactions": "result.joint-reaction",
    "JointDisplacements_Ux": "result.joint-displacement",
    "JointDisplacements_Uy": "result.joint-displacement",
    "JointDisplacements_Uz": "result.vertical-displacement",
    "CombinedResponses": "result.combined-responses",
    "AllWallShearHingeDisplacements": "result.wall-shear-hinge-displacement",
    "AllBraceAxialHingeDisplacements": "result.brace-axial-hinge-displacement",
}
# These are observed view wrappers, not a heuristic that classifies unknown keys.
for _base in (
    "Drifts",
    "Forces",
    "Accelerations",
    "Displacements",
    "WallShears",
    "ColumnShears",
    "ColumnAxials",
    "ColumnRotations",
    "BeamRotations",
    "QuadRotations",
    "BraceAxials",
    "BraceAxialHinges",
    "WallShearHinges",
    "SoilPressures",
    "VerticalDisplacements",
    "JointDrifts",
    "JointDisplacements",
    "JointAccelerations",
):
    for _prefix in ("MaxMin", "All"):
        _RESULTS[_prefix + _base] = _RESULTS[_base]

_TYPES = {
    "result_set": "object.result-set",
    "pushover_result_set": "object.result-set",
    "comparison_set": "object.comparison-set",
    "pushover_curves_category": "result.capacity-curve",
    "pushover_direction": "result.capacity-curve",
    "pushover_curve": "result.capacity-curve",
    "pushover_all_curves": "result.all-capacity-curves",
    "pushover_elements_category": "object.element-results",
    "pushover_global_category": "object.global-results",
    "pushover_joints_category": "object.joint-results",
    "pushover_wall_element": "object.wall",
    "pushover_column_element": "object.column",
    "pushover_soil_pressure_parent": "result.soil-pressure",
    "pushover_vertical_displacement_parent": "result.vertical-displacement",
    "pushover_joint_displacements_parent": "result.joint-displacement",
    "joint_reactions_envelope_parent": "result.joint-reaction",
    "time_series_load_case": "result.time-series",
    "time_series_global": "result.combined-responses",
}


# Pushover dispatch uses these human-readable identifiers in UserRole. These
# are exact data keys, never inferred from displayed text or user names.
_PUSHOVER_RESULTS = {
    "Story Drifts": "result.story-drift",
    "Story Forces": "result.story-shear",
    "Floor Displacements": "result.floor-displacement",
}


def icon_id_for_tree_data(data: Mapping, ancestors: Sequence[Mapping] = ()) -> str | None:
    """Resolve known semantic fields, never a display label or user name."""
    node_type = data.get("type", "")
    if node_type == "analysis_section":
        return {"NLTHA": "analysis.nltha", "Pushover": "analysis.pushover"}.get(
            data.get("analysis_type")
        )
    if node_type in _TYPES:
        return _TYPES[node_type]
    if node_type in {"pushover_global_result_parent", "pushover_global_result"}:
        return _PUSHOVER_RESULTS.get(data.get("result_type"))
    if node_type.endswith("_plot"):
        return "core.plot"
    if node_type.endswith("_table"):
        return "core.table"
    result = _RESULTS.get(data.get("result_type"))
    if result:
        return result
    if data.get("result_type"):
        return None  # Never silently turn an unknown quantity into its category.
    if node_type == "element_parent":
        for ancestor in ancestors:
            if ancestor.get("element_type") in _ELEMENTS:
                return _ELEMENTS[ancestor["element_type"]]
    if data.get("element_type") in _ELEMENTS:
        return _ELEMENTS[data["element_type"]]
    return _CATEGORIES.get(data.get("category_type", data.get("category")))


def apply_tree_icons(tree: QTreeWidget) -> None:
    """Bind icon slots after construction, leaving text, flags and UserRole intact."""
    icons = {}

    def visit(parent: QTreeWidgetItem, ancestors: tuple[Mapping, ...]) -> None:
        for index in range(parent.childCount()):
            item = parent.child(index)
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(data, dict):
                semantic_id = icon_id_for_tree_data(data, ancestors)
                if semantic_id:
                    if semantic_id not in icons:
                        icons[semantic_id] = get_icon(semantic_id)
                    item.setIcon(0, icons[semantic_id])
                visit(item, (data,) + ancestors)
            else:
                visit(item, ancestors)

    visit(tree.invisibleRootItem(), ())

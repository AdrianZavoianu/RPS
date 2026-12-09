"""Element and foundation subtrees shared by the NLTHA and pushover result sets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QTreeWidgetItem

if TYPE_CHECKING:
    from .browser import ResultsTreeBrowser


def add_brace_axials_section(
    browser: "ResultsTreeBrowser",
    parent_item: QTreeWidgetItem,
    result_set_id: int,
    brace_elements: List,
    category: str = "Envelopes",
) -> None:
    """Brace axial forces: all-brace plot and table, then Min / Max / Max-Min per brace.

    NLTHA envelopes and pushover sets share this subtree; they differ in ``category`` and in
    the parent node's type (``pushover_`` prefix).
    """
    parent_type = "brace_result_type_parent"
    if category == "Pushover":
        parent_type = f"pushover_{parent_type}"
    axials_parent = QTreeWidgetItem(parent_item)
    axials_parent.setText(0, "Axial Forces")
    axials_parent.setData(
        0,
        Qt.ItemDataRole.UserRole,
        {
            "type": parent_type,
            "result_set_id": result_set_id,
            "category": category,
            "result_type": "BraceAxials",
        },
    )
    axials_parent.setExpanded(False)

    plot_item = QTreeWidgetItem(axials_parent)
    plot_item.setText(0, "Plot")
    plot_item.setData(
        0,
        Qt.ItemDataRole.UserRole,
        {
            "type": "brace_axials_plot",
            "result_set_id": result_set_id,
            "category": category,
            "result_type": "AllBraceAxials",
            "element_id": -1,
        },
    )

    table_item = QTreeWidgetItem(axials_parent)
    table_item.setText(0, "Table")
    table_item.setData(
        0,
        Qt.ItemDataRole.UserRole,
        {
            "type": "brace_axials_table",
            "result_set_id": result_set_id,
            "category": category,
            "result_type": "BraceAxialsTable",
            "element_id": -1,
        },
    )

    if not brace_elements:
        placeholder = QTreeWidgetItem(axials_parent)
        placeholder.setText(0, "No braces found")
        placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
        return

    for element in brace_elements:
        brace_item = QTreeWidgetItem(axials_parent)
        brace_item.setText(0, element.name)
        brace_item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": "element_parent",
                "result_set_id": result_set_id,
                "category": category,
                "element_id": element.id,
                "element_name": element.name,
            },
        )
        brace_item.setExpanded(False)

        min_item = QTreeWidgetItem(brace_item)
        min_item.setText(0, "Min")
        min_item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": "result_type",
                "result_set_id": result_set_id,
                "category": category,
                "result_type": "BraceAxials",
                "direction": "Min",
                "element_id": element.id,
            },
        )

        max_item = QTreeWidgetItem(brace_item)
        max_item.setText(0, "Max")
        max_item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": "result_type",
                "result_set_id": result_set_id,
                "category": category,
                "result_type": "BraceAxials",
                "direction": "Max",
                "element_id": element.id,
            },
        )

        maxmin_item = QTreeWidgetItem(brace_item)
        maxmin_item.setText(0, "Max/Min")
        maxmin_item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": "maxmin_results",
                "result_set_id": result_set_id,
                "category": category,
                "result_type": "MaxMinBraceAxials",
                "element_id": element.id,
            },
        )


@dataclass(frozen=True)
class DirectionalFamily:
    """A per-element subtree whose leaves are directions (V2/V3, Min/Max)."""

    label: str
    parent_type: str
    empty_text: str
    directions: Tuple[str, ...]
    # Pushover element and leaf node types; None where the family has no pushover view
    pushover_types: Optional[Tuple[str, str]] = None


DIRECTIONAL_FAMILIES = {
    "WallShears": DirectionalFamily(
        "Shears",
        "wall_result_type_parent",
        "No piers/walls found",
        ("V2", "V3"),
        ("pushover_wall_element", "pushover_wall_result"),
    ),
    "ColumnShears": DirectionalFamily(
        "Shears",
        "column_result_type_parent",
        "No columns found",
        ("V2", "V3"),
        ("pushover_column_element", "pushover_column_shear_result"),
    ),
    "ColumnAxials": DirectionalFamily(
        "Axials", "column_result_type_parent", "No columns found", ("Min", "Max")
    ),
}


def add_directional_section(
    browser: "ResultsTreeBrowser",
    parent_item: QTreeWidgetItem,
    result_set_id: int,
    elements: List,
    result_type: str,
    category: str = "Envelopes",
) -> None:
    """One node per element with a leaf per direction.

    NLTHA envelopes add a Max/Min leaf and carry the category on every node; pushover nodes
    use the family's pushover types and carry the category on the parent only.
    """
    family = DIRECTIONAL_FAMILIES[result_type]
    pushover = category == "Pushover"
    parent = QTreeWidgetItem(parent_item)
    parent.setText(0, family.label)
    parent.setData(
        0,
        Qt.ItemDataRole.UserRole,
        {
            "type": f"pushover_{family.parent_type}" if pushover else family.parent_type,
            "result_set_id": result_set_id,
            "category": category,
            "result_type": result_type,
        },
    )
    parent.setExpanded(True)

    if not elements:
        placeholder = QTreeWidgetItem(parent)
        placeholder.setText(0, family.empty_text)
        placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
        return

    element_type, leaf_type = (
        family.pushover_types if pushover else ("element_parent", "result_type")
    )
    node_category = {} if pushover else {"category": category}
    for element in elements:
        element_item = QTreeWidgetItem(parent)
        element_item.setText(0, f"{element.name}")
        element_item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": element_type,
                "result_set_id": result_set_id,
                **node_category,
                "element_id": element.id,
                "element_name": element.name,
            },
        )
        element_item.setExpanded(True)

        for direction in family.directions:
            leaf = QTreeWidgetItem(element_item)
            leaf.setText(0, direction)
            leaf.setData(
                0,
                Qt.ItemDataRole.UserRole,
                {
                    "type": leaf_type,
                    "result_set_id": result_set_id,
                    **node_category,
                    "result_type": result_type,
                    "direction": direction,
                    "element_id": element.id,
                },
            )

        if pushover:
            continue
        maxmin_item = QTreeWidgetItem(element_item)
        maxmin_item.setText(0, "Max/Min")
        maxmin_item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": "maxmin_results",
                "result_set_id": result_set_id,
                "category": category,
                "result_type": f"MaxMin{result_type}",
                "element_id": element.id,
            },
        )


# Foundation views: label and node-type stem per cached base type
FOUNDATION_VIEWS = {
    "SoilPressures": ("Soil Pressures", "soil_pressure"),
    "VerticalDisplacements": ("Vertical Displacements", "vertical_displacement"),
}


def add_foundation_section(
    browser: "ResultsTreeBrowser",
    parent_item: QTreeWidgetItem,
    result_set_id: int,
    base_type: str,
    category: str = "Envelopes",
) -> None:
    """Minimum soil pressures or vertical displacements: Plot and Table, when cached."""
    if not browser._has_data_for(result_set_id, f"{base_type}_Min"):
        return
    label, stem = FOUNDATION_VIEWS[base_type]
    pushover = category == "Pushover"
    prefix = "pushover_" if pushover else ""

    parent = QTreeWidgetItem(parent_item)
    parent.setText(0, f"{label} (Min)")
    if pushover:
        parent_data = {"type": f"pushover_{stem}_parent", "result_set_id": result_set_id}
    else:
        parent_data = {
            "type": "joint_result_type_parent",
            "result_set_id": result_set_id,
            "category": category,
            "result_type": base_type,
        }
    parent.setData(0, Qt.ItemDataRole.UserRole, parent_data)
    parent.setExpanded(False)

    for text, view, result_type in (
        ("Plot", "plot", f"All{base_type}"),
        ("Table", "table", f"{base_type}Table"),
    ):
        item = QTreeWidgetItem(parent)
        item.setText(0, text)
        item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": f"{prefix}{stem}_{view}",
                "result_set_id": result_set_id,
                "category": category,
                "result_type": result_type,
            },
        )


def add_beam_rotations_section(
    browser: "ResultsTreeBrowser",
    parent_item: QTreeWidgetItem,
    result_set_id: int,
    beam_elements: List,
    category: str = "Envelopes",
) -> None:
    """Beam R3 plastic rotations: Plot and Table over all beams.

    Pushover names the section differently, shows a placeholder when there are no beams and
    keys both views by ``BeamRotations`` without an element id.
    """
    pushover = category == "Pushover"
    prefix = "pushover_" if pushover else ""
    rotations_parent = QTreeWidgetItem(parent_item)
    rotations_parent.setText(0, "Rotations (R3 Plastic)" if pushover else "R3 Plastic Rotations")
    rotations_parent.setData(
        0,
        Qt.ItemDataRole.UserRole,
        {
            "type": f"{prefix}beam_result_type_parent",
            "result_set_id": result_set_id,
            "category": category,
            "result_type": "BeamRotations",
        },
    )
    rotations_parent.setExpanded(False)

    if pushover and not beam_elements:
        placeholder = QTreeWidgetItem(rotations_parent)
        placeholder.setText(0, "No beams found")
        placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
        return

    for text, view, nltha_result_type in (
        ("Plot", "plot", "AllBeamRotations"),
        ("Table", "table", "BeamRotationsTable"),
    ):
        if pushover:
            keys = {"result_type": "BeamRotations"}
        else:
            keys = {"result_type": nltha_result_type, "element_id": -1}
        item = QTreeWidgetItem(rotations_parent)
        item.setText(0, text)
        item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": f"{prefix}beam_rotations_{view}",
                "result_set_id": result_set_id,
                "category": category,
                **keys,
            },
        )

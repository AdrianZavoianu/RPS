"""Shared tree-browser builder for Joint Reactions (FZ) foundation results.

Renders a 'Joint Reactions (FZ)' parent with two identical sections:
- Compression (Max FZ)
- Tension (Min FZ)
each exposing a Plot and a Table view. Used by both the NLTHA and Pushover
result-set builders.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QTreeWidgetItem

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gui.tree_browser import ResultsTreeBrowser


def add_joint_reactions_section(
    browser: "ResultsTreeBrowser",
    parent_item: QTreeWidgetItem,
    result_set_id: int,
    category: str = "Envelopes",
) -> None:
    """Add the Joint Reactions (FZ) section with Compression/Tension sub-sections."""
    has_max = browser._has_data_for(result_set_id, "JointReactions_Max")
    has_min = browser._has_data_for(result_set_id, "JointReactions_Min")

    if not has_max and not has_min:
        return

    reactions_parent = QTreeWidgetItem(parent_item)
    reactions_parent.setText(0, "› Joint Reactions (FZ)")
    reactions_parent.setData(
        0,
        Qt.ItemDataRole.UserRole,
        {
            "type": "joint_reactions_parent",
            "result_set_id": result_set_id,
            "category": category,
            "result_type": "JointReactions",
        },
    )
    reactions_parent.setExpanded(False)

    if has_max:
        _add_envelope_section(
            reactions_parent,
            result_set_id,
            category,
            title="Compression (Max)",
            plot_type="joint_reactions_compression_plot",
            table_type="joint_reactions_compression_table",
        )

    if has_min:
        _add_envelope_section(
            reactions_parent,
            result_set_id,
            category,
            title="Tension (Min)",
            plot_type="joint_reactions_tension_plot",
            table_type="joint_reactions_tension_table",
        )


def _add_envelope_section(
    parent_item: QTreeWidgetItem,
    result_set_id: int,
    category: str,
    title: str,
    plot_type: str,
    table_type: str,
) -> None:
    """Add a single Compression/Tension envelope with Plot + Table children."""
    section = QTreeWidgetItem(parent_item)
    section.setText(0, f"  › {title}")
    section.setData(
        0,
        Qt.ItemDataRole.UserRole,
        {
            "type": "joint_reactions_envelope_parent",
            "result_set_id": result_set_id,
            "category": category,
            "title": title,
        },
    )
    section.setExpanded(False)

    plot_item = QTreeWidgetItem(section)
    plot_item.setText(0, "    ├ Plot")
    plot_item.setData(
        0,
        Qt.ItemDataRole.UserRole,
        {
            "type": plot_type,
            "result_set_id": result_set_id,
            "category": category,
        },
    )

    table_item = QTreeWidgetItem(section)
    table_item.setText(0, "    └ Table")
    table_item.setData(
        0,
        Qt.ItemDataRole.UserRole,
        {
            "type": table_type,
            "result_set_id": result_set_id,
            "category": category,
        },
    )

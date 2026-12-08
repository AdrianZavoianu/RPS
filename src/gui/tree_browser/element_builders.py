"""Element subtrees shared by the NLTHA and pushover result sets."""

from __future__ import annotations

from typing import TYPE_CHECKING, List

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

"""Unit tests for value-based table sorting."""

from __future__ import annotations

import pandas as pd
from PyQt6.QtCore import Qt

from config.result_config import get_config
from gui.components.results_table_header import (
    ClickableTableWidget,
    NumericTableWidgetItem,
)
from gui.result_views.comparison_view import ComparisonTableWidget
from gui.result_views.pushover_curve_view import PushoverCurveView
from gui.results_table_widget import ResultsTableWidget
from services.result_service import ComparisonDataset, ResultDataset
from services.result_service.models import ResultDatasetMeta


def test_numeric_table_widget_item_sorting():
    """NumericTableWidgetItem sorts numbers numerically and handles strings/missing values."""
    # Positive and negative floats
    items = [
        NumericTableWidgetItem("10.50", sort_value=10.50),
        NumericTableWidgetItem("-2.30", sort_value=-2.30),
        NumericTableWidgetItem("1.10", sort_value=1.10),
        NumericTableWidgetItem("100.00", sort_value=100.00),
        NumericTableWidgetItem("—", sort_value=float("-inf")),
    ]
    items.sort()
    assert [x.text() for x in items] == ["—", "-2.30", "1.10", "10.50", "100.00"]

    items.sort(reverse=True)
    assert [x.text() for x in items] == ["100.00", "10.50", "1.10", "-2.30", "—"]


def test_numeric_table_widget_item_string_parsing():
    """NumericTableWidgetItem parses text when no explicit sort_value is passed."""
    # Automatic string float parsing
    items = [
        NumericTableWidgetItem("10.5"),
        NumericTableWidgetItem("2.3"),
        NumericTableWidgetItem("1.1"),
        NumericTableWidgetItem("-5.0"),
    ]
    items.sort()
    assert [x.text() for x in items] == ["-5.0", "1.1", "2.3", "10.5"]

    # Percentage string parsing
    pct_items = [
        NumericTableWidgetItem("10.0%"),
        NumericTableWidgetItem("1.5%"),
        NumericTableWidgetItem("0.2%"),
    ]
    pct_items.sort()
    assert [x.text() for x in pct_items] == ["0.2%", "1.5%", "10.0%"]

    # Natural story sorting
    story_items = [
        NumericTableWidgetItem("Story 10"),
        NumericTableWidgetItem("Story 2"),
        NumericTableWidgetItem("Story 1"),
        NumericTableWidgetItem("Base"),
        NumericTableWidgetItem("Roof"),
    ]
    story_items.sort()
    assert [x.text() for x in story_items] == ["Base", "Roof", "Story 1", "Story 2", "Story 10"]


def test_clickable_table_widget_header_sorting(qt_app):
    """ClickableTableWidget sorts on header section clicks."""
    table = ClickableTableWidget()
    table.setRowCount(3)
    table.setColumnCount(2)
    table.setHorizontalHeaderLabels(["Name", "Value"])

    table.setItem(0, 0, NumericTableWidgetItem("Item A"))
    table.setItem(0, 1, NumericTableWidgetItem("50", sort_value=50.0))
    table.setItem(1, 0, NumericTableWidgetItem("Item B"))
    table.setItem(1, 1, NumericTableWidgetItem("10", sort_value=10.0))
    table.setItem(2, 0, NumericTableWidgetItem("Item C"))
    table.setItem(2, 1, NumericTableWidgetItem("100", sort_value=100.0))

    # Click Value column header (col 1): defaults to Descending for numeric
    table.horizontalHeader().sectionClicked.emit(1)
    assert [table.item(r, 1).text() for r in range(3)] == ["100", "50", "10"]
    assert table.horizontalHeader().sortIndicatorSection() == 1
    assert table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.DescendingOrder

    # Click again: toggles to Ascending
    table.horizontalHeader().sectionClicked.emit(1)
    assert [table.item(r, 1).text() for r in range(3)] == ["10", "50", "100"]
    assert table.horizontalHeader().sortIndicatorOrder() == Qt.SortOrder.AscendingOrder


def test_results_table_widget_sorting(qt_app):
    """ResultsTableWidget sorts by Story, Load Cases, and Summary columns on header clicks."""
    widget = ResultsTableWidget()

    df = pd.DataFrame(
        {
            "Story": ["Story 1", "Story 2", "Story 3"],
            "LC1": [0.05, 0.01, 0.03],
            "LC2": [0.02, 0.08, 0.04],
            "Avg": [0.035, 0.045, 0.035],
            "Max": [0.05, 0.08, 0.04],
            "Min": [0.02, 0.01, 0.03],
        }
    )
    meta = ResultDatasetMeta(
        result_type="Drifts",
        direction="X",
        result_set_id=1,
        display_name="Drifts X",
    )
    config = get_config("Drifts")
    dataset = ResultDataset(
        data=df,
        meta=meta,
        load_case_columns=["LC1", "LC2"],
        summary_columns=["Avg", "Max", "Min"],
        config=config,
    )

    widget.load_dataset(dataset)

    # 1. Sort by LC1 (col 1): load cases default to Descending
    selected_signals = []
    widget.selection_changed.connect(selected_signals.append)

    widget.table.horizontalHeader().sectionClicked.emit(1)
    assert [widget.table.item(r, 0).text() for r in range(3)] == ["Story 1", "Story 3", "Story 2"]
    assert [widget.table.item(r, 1).text() for r in range(3)] == ["0.05", "0.03", "0.01"]
    assert "LC1" in widget._selected_load_cases
    assert len(selected_signals) > 0
    assert "LC1" in selected_signals[-1]

    # Click LC1 again: toggles to Ascending, stays selected
    widget.table.horizontalHeader().sectionClicked.emit(1)
    assert [widget.table.item(r, 0).text() for r in range(3)] == ["Story 2", "Story 3", "Story 1"]
    assert [widget.table.item(r, 1).text() for r in range(3)] == ["0.01", "0.03", "0.05"]
    assert "LC1" in widget._selected_load_cases

    # 2. Sort by Max (col 4): defaults to Descending
    widget.table.horizontalHeader().sectionClicked.emit(4)
    assert [widget.table.item(r, 0).text() for r in range(3)] == ["Story 2", "Story 1", "Story 3"]
    assert [widget.table.item(r, 4).text() for r in range(3)] == ["0.08", "0.05", "0.04"]

    # 3. Sort by Story (col 0): defaults to Ascending
    widget.table.horizontalHeader().sectionClicked.emit(0)
    assert [widget.table.item(r, 0).text() for r in range(3)] == ["Story 1", "Story 2", "Story 3"]

    # Click Story again: toggles to Descending
    widget.table.horizontalHeader().sectionClicked.emit(0)
    assert [widget.table.item(r, 0).text() for r in range(3)] == ["Story 3", "Story 2", "Story 1"]


def test_results_table_widget_row_selection_persistence_on_sort(qt_app):
    """Row selection by clicking Story column persists on the selected story after sorting."""
    widget = ResultsTableWidget()

    df = pd.DataFrame(
        {
            "Story": ["Story 1", "Story 2", "Story 3"],
            "LC1": [0.05, 0.01, 0.03],
            "Max": [0.05, 0.08, 0.04],
        }
    )
    meta = ResultDatasetMeta(
        result_type="Drifts",
        direction="X",
        result_set_id=1,
        display_name="Drifts X",
    )
    config = get_config("Drifts")
    dataset = ResultDataset(
        data=df,
        meta=meta,
        load_case_columns=["LC1"],
        summary_columns=["Max"],
        config=config,
    )

    widget.load_dataset(dataset)

    # Click Story 2 (row 1)
    widget._on_row_clicked(1)
    assert "Story 2" in widget._selected_story_names

    # Sort by Max (col 2): Story 2 will move to row 0
    widget.table.horizontalHeader().sectionClicked.emit(2)
    assert widget.table.item(0, 0).text() == "Story 2"
    assert "Story 2" in widget._selected_story_names
    assert 0 in widget._selected_rows


def test_comparison_table_widget_sorting(qt_app):
    """ComparisonTableWidget sorts columns by value when headers are clicked."""
    widget = ComparisonTableWidget()

    df = pd.DataFrame(
        {
            "Story": ["Story 1", "Story 2"],
            "Model A": [10.0, 30.0],
            "Model B": [20.0, 15.0],
            "Model A / Model B": [0.50, 2.00],
        }
    )
    config = get_config("Drifts")
    comp_dataset = ComparisonDataset(
        result_type="Drifts",
        direction="X",
        metric="Avg",
        config=config,
        series=[],
        data=df,
        meta=ResultDatasetMeta("Drifts", "X", 1, "Comparison: Drifts"),
    )

    widget.load_comparison_dataset(comp_dataset)

    # Sort by Model A / Model B ratio (col 3) - descending
    widget.table.horizontalHeader().sectionClicked.emit(3)
    assert [widget.table.item(r, 0).text() for r in range(2)] == ["Story 2", "Story 1"]
    assert [widget.table.item(r, 3).text() for r in range(2)] == ["2.00", "0.50"]


def test_pushover_curve_view_sorting(qt_app):
    """PushoverCurveView table sorts on header clicks."""
    view = PushoverCurveView()
    view.display_curve(
        case_name="PushX",
        step_numbers=[1, 2, 3],
        displacements=[10.5, 30.2, 5.0],
        base_shears=[100.0, 300.0, 50.0],
    )

    # Sort by Displacement (col 2): descending
    view.table.horizontalHeader().sectionClicked.emit(2)
    assert [float(view.table.item(r, 2).text()) for r in range(3)] == [30.2, 10.5, 5.0]

    # Click Displacement again: ascending
    view.table.horizontalHeader().sectionClicked.emit(2)
    assert [float(view.table.item(r, 2).text()) for r in range(3)] == [5.0, 10.5, 30.2]

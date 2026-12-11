"""Copying result tables to the clipboard as tab-separated text."""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QTableWidgetItem

from gui.components.results_table_header import ClickableTableWidget, NumericTableWidgetItem
from gui.components.table_clipboard import table_to_tsv
from gui.maxmin_drifts_widget import MaxMinDriftsWidget
from gui.styles import COLORS, get_stylesheet
from gui.results_table_widget import ResultsTableWidget


def _table(header, rows):
    table = ClickableTableWidget()
    table.setColumnCount(len(header))
    table.setHorizontalHeaderLabels(header)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            if text is not None:
                table.setItem(r, c, NumericTableWidgetItem(text))
    return table


def _grid(text):
    """Split clipboard text back into cells; every row ends with CRLF."""
    assert text.endswith("\r\n")
    return [line.split("\t") for line in text[: -len("\r\n")].split("\r\n")]


def test_header_first_then_rows_with_crlf(qt_app):
    table = _table(["Story", "TH01", "TH02"], [["L2", "0.25", "0.31"], ["L1", "0.12", "0.18"]])

    assert table_to_tsv(table) == (
        "Story\tTH01\tTH02\r\n" "L2\t0.25\t0.31\r\n" "L1\t0.12\t0.18\r\n"
    )


def test_absent_values_are_empty_cells(qt_app):
    table = _table(
        ["Story", "DES", "MCE", "MCE/DES"],
        [["L1", "-", "—", None], ["L2", "-0.50", "1.00", "2.00"]],
    )

    assert _grid(table_to_tsv(table)) == [
        ["Story", "DES", "MCE", "MCE/DES"],
        ["L1", "", "", ""],
        # A negative value starting with "-" is a value, not the placeholder
        ["L2", "-0.50", "1.00", "2.00"],
    ]


def test_hidden_rows_and_columns_are_left_out(qt_app):
    table = _table(["Story", "A", "B"], [["L3", "3", "30"], ["L2", "2", "20"], ["L1", "1", "10"]])
    table.setRowHidden(1, True)
    table.setColumnHidden(1, True)

    assert _grid(table_to_tsv(table)) == [["Story", "B"], ["L3", "30"], ["L1", "10"]]


def test_single_column(qt_app):
    table = _table(["Story", "A", "B"], [["L2", "2", "20"], ["L1", "1", "10"]])

    assert table_to_tsv(table, column=2) == "B\r\n20\r\n10\r\n"
    with pytest.raises(ValueError):
        table_to_tsv(table, column=3)


def test_cells_that_would_split_the_grid_are_quoted(qt_app):
    table = _table(["Note"], [["a\tb"], ['say "x"'], ["two\nlines"]])

    assert table_to_tsv(table) == 'Note\r\n"a\tb"\r\n"say ""x"""\r\n"two\nlines"\r\n'


def test_table_without_columns_copies_nothing(qt_app):
    assert table_to_tsv(ClickableTableWidget()) == ""


def test_header_click_sort_is_the_copied_order(qt_app, dispose_after):
    """Header-click sorting on a ClickableTableWidget carries through to the copy."""
    table = _table(["Story", "Drift"], [["L1", "0.10"], ["L2", "0.30"], ["L3", "0.20"]])
    dispose_after(table)
    table.show()
    qt_app.processEvents()

    header = table.horizontalHeader()
    QTest.mouseClick(
        header.viewport(),
        Qt.MouseButton.LeftButton,
        pos=QPoint(header.sectionViewportPosition(1) + 5, header.height() // 2),
    )
    qt_app.processEvents()

    assert [row[0] for row in _grid(table_to_tsv(table))[1:]] == ["L2", "L3", "L1"]


@pytest.fixture
def results_table(qt_app, dispose_after, sample_result_dataset):
    widget = ResultsTableWidget()
    dispose_after(widget)
    widget.load_dataset(sample_result_dataset)
    widget.resize(500, 200)
    widget.show()
    qt_app.processEvents()
    return widget


def test_results_table_copies_the_sorted_order(results_table, qt_app):
    results_table._on_header_clicked(1)  # LC1, numeric: descending
    qt_app.processEvents()

    assert _grid(table_to_tsv(results_table.table)) == [
        ["Story", "LC1", "LC2", "Avg", "Max", "Min"],
        ["Level 2", "0.02", "0.03", "0.02", "0.03", "0.02"],
        ["Level 1", "0.01", "0.01", "0.01", "0.01", "0.01"],
    ]


def test_ctrl_c_copies_the_whole_table(results_table, qt_app):
    table = results_table.table
    QApplication.clipboard().clear()
    QTest.mouseClick(
        table.viewport(),
        Qt.MouseButton.LeftButton,
        pos=table.visualItemRect(table.item(0, 2)).center(),
    )
    qt_app.processEvents()
    assert table.hasFocus()

    QTest.keyClick(table, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    qt_app.processEvents()

    assert QApplication.clipboard().text() == table_to_tsv(table)
    assert _grid(QApplication.clipboard().text())[0][0] == "Story"


def test_context_menu_copies_the_column_under_the_cursor(results_table, qt_app):
    table = results_table.table
    QApplication.clipboard().clear()
    position = table.visualItemRect(table.item(0, 2)).center()

    menu = table.clipboard.build_context_menu(position)
    actions = {action.text(): action for action in menu.actions()}
    assert list(actions) == ["Copy table", "Copy column"]
    actions["Copy column"].trigger()

    assert QApplication.clipboard().text() == "LC2\r\n0.01\r\n0.03\r\n"

    actions["Copy table"].trigger()
    assert QApplication.clipboard().text() == table_to_tsv(table)


def test_context_menu_has_the_app_menu_style(results_table, qt_app):
    """The table's container stylesheet must not cascade into the menu (it turned it black)."""
    app_stylesheet = qt_app.styleSheet()
    qt_app.setStyleSheet(get_stylesheet())
    try:
        menu = results_table.table.clipboard.build_context_menu(QPoint(5, 5))
        menu.popup(QPoint(100, 100))
        qt_app.processEvents()
        image = menu.grab().toImage()
        menu.hide()
    finally:
        qt_app.setStyleSheet(app_stylesheet)

    assert image.pixelColor(image.width() // 2, image.height() - 3).name() == COLORS["card"]
    assert image.pixelColor(0, image.height() // 2).name() == COLORS["border"]


def test_context_menu_outside_any_column_disables_copy_column(qt_app):
    table = _table(["Story"], [["L1"]])
    table.resize(400, 200)
    table.setColumnWidth(0, 50)
    assert table.columnAt(300) == -1

    menu = table.clipboard.build_context_menu(QPoint(300, 10))

    actions = {action.text(): action for action in menu.actions()}
    assert actions["Copy table"].isEnabled()
    assert not actions["Copy column"].isEnabled()


def test_clicking_a_table_keeps_selection_and_load_case_highlight(results_table, qt_app):
    """Click focus adds no Qt selection and does not touch the load-case selection."""
    table = results_table.table
    results_table._on_header_clicked(2)  # selects LC2
    selected_before = set(results_table._selected_load_cases)

    QTest.mouseClick(
        table.viewport(),
        Qt.MouseButton.LeftButton,
        pos=table.visualItemRect(table.item(1, 1)).center(),
    )
    qt_app.processEvents()

    assert table.focusPolicy() == Qt.FocusPolicy.ClickFocus
    assert table.hasFocus()
    assert table.selectedItems() == []
    assert results_table._selected_load_cases == selected_before == {"LC2"}


@pytest.fixture
def maxmin_widget(qt_app, dispose_after, sample_maxmin_dataset):
    widget = MaxMinDriftsWidget()
    dispose_after(widget)
    widget.load_dataset(sample_maxmin_dataset)
    widget.resize(900, 500)
    widget.show()
    qt_app.processEvents()
    return widget


def test_focus_draws_nothing_on_the_current_cell(maxmin_widget, qt_app):
    """The Max/Min stylesheet styles ::item:focus; focus must not change how cells look."""
    tables = [t for t in maxmin_widget.findChildren(ClickableTableWidget) if t.rowCount()]
    assert tables
    for table in tables:
        assert table.focusPolicy() == Qt.FocusPolicy.ClickFocus
        before = table.grab().toImage()
        table.setFocus()
        table.setCurrentCell(1, 1)
        qt_app.processEvents()

        assert table.hasFocus()
        assert table.grab().toImage() == before


def test_plain_item_tables_copy_too(qt_app):
    """Tables filled with plain QTableWidgetItem (pushover curve, beam rotations) copy alike."""
    table = ClickableTableWidget()
    table.setColumnCount(2)
    table.setHorizontalHeaderLabels(["Step", "Base Shear (kN)"])
    table.setRowCount(1)
    table.setItem(0, 0, QTableWidgetItem("1"))
    table.setItem(0, 1, QTableWidgetItem("125.40"))

    assert table_to_tsv(table) == "Step\tBase Shear (kN)\r\n1\t125.40\r\n"

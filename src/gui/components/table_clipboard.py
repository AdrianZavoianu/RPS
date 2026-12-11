"""Copy result tables to the clipboard as tab-separated text Excel pastes into cells."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QObject, QPoint, Qt
from PyQt6.QtGui import QAction, QGuiApplication, QKeySequence
from PyQt6.QtWidgets import QMenu, QTableWidget

# Text the result tables show for an absent value ("-" in result tables, an em dash in
# comparison tables); copied as an empty cell so a spreadsheet sees no value, not text.
MISSING_VALUE_TEXTS = frozenset({"-", "—"})

# Excel's own clipboard format ends every row with CRLF.
_ROW_END = "\r\n"


def table_to_tsv(table: QTableWidget, column: Optional[int] = None) -> str:
    """Return the table as displayed: header row first, rows in on-screen (sorted) order.

    Hidden rows and columns are left out. ``column`` (a logical column index) restricts
    the output to that one column. Returns an empty string when no column is visible.
    """
    horizontal = table.horizontalHeader()
    vertical = table.verticalHeader()
    if column is None:
        columns = [horizontal.logicalIndex(v) for v in range(table.columnCount())]
    else:
        if not 0 <= column < table.columnCount():
            raise ValueError(f"Column {column} is outside the table's {table.columnCount()}")
        columns = [column]
    columns = [c for c in columns if not table.isColumnHidden(c)]
    if not columns:
        return ""
    rows = [vertical.logicalIndex(v) for v in range(table.rowCount())]
    rows = [r for r in rows if not table.isRowHidden(r)]

    model = table.model()
    lines = [
        [
            _display_text(
                model.headerData(c, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
            )
            for c in columns
        ]
    ]
    for r in rows:
        cells = []
        for c in columns:
            text = _display_text(model.data(model.index(r, c), Qt.ItemDataRole.DisplayRole))
            cells.append("" if text.strip() in MISSING_VALUE_TEXTS else text)
        lines.append(cells)
    return "".join("\t".join(_tsv_field(cell) for cell in line) + _ROW_END for line in lines)


def _display_text(value) -> str:
    # A cell with no item displays nothing.
    return "" if value is None else str(value)


def _tsv_field(text: str) -> str:
    """Quote a field the way Excel does when it would otherwise split the grid."""
    if any(ch in text for ch in '\t\r\n"'):
        return '"' + text.replace('"', '""') + '"'
    return text


class TableClipboard(QObject):
    """Context menu ("Copy table", "Copy column") and Ctrl+C for one results table."""

    def __init__(self, table: QTableWidget):
        super().__init__(table)

        self.copy_table_action = QAction("Copy table", table)
        self.copy_table_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Copy))
        # Only while the table has focus, so Ctrl+C elsewhere keeps its own meaning.
        self.copy_table_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self.copy_table_action.triggered.connect(self.copy_table)
        table.addAction(self.copy_table_action)

        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(self._show_context_menu)

    @property
    def _table(self) -> QTableWidget:
        # Reached through the Qt parent rather than a Python attribute, so the table and
        # this object form no reference cycle that would keep the table alive until a
        # garbage collection.
        return self.parent()

    def copy_table(self) -> None:
        self._set_clipboard(table_to_tsv(self._table))

    def copy_column(self, column: int) -> None:
        self._set_clipboard(table_to_tsv(self._table, column))

    @staticmethod
    def _set_clipboard(text: str) -> None:
        if text:
            QGuiApplication.clipboard().setText(text)

    def build_context_menu(self, position: QPoint) -> QMenu:
        """Menu for a right-click at ``position`` (viewport coordinates)."""
        # No parent: the tables sit in containers whose unscoped stylesheets would cascade
        # into the menu (black or borderless); unparented it gets the app-wide QMenu style,
        # the same look as the tree browser's context menu.
        menu = QMenu()
        copy_table_action = menu.addAction("Copy table")
        # Shown as the hint; the table's own action handles Ctrl+C while the table has focus.
        copy_table_action.setShortcut(self.copy_table_action.shortcut())
        copy_table_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        copy_table_action.setEnabled(
            any(not self._table.isColumnHidden(c) for c in range(self._table.columnCount()))
        )
        copy_table_action.triggered.connect(self.copy_table)

        column = self._table.columnAt(position.x())
        copy_column_action = menu.addAction("Copy column")
        if column < 0:
            copy_column_action.setEnabled(False)
        else:
            copy_column_action.triggered.connect(lambda: self.copy_column(column))
        return menu

    def _show_context_menu(self, position: QPoint) -> None:
        menu = self.build_context_menu(position)
        menu.exec(self._table.viewport().mapToGlobal(position))
        menu.deleteLater()

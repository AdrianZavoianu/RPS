"""Shared table header and table widgets for results tables."""

from __future__ import annotations

import re
from typing import Any, Optional

import pandas as pd
from PyQt6.QtCore import Qt, QRect, QPointF, pyqtSignal, QModelIndex
from PyQt6.QtGui import QColor, QPainter, QPaintEvent, QBrush, QPolygonF
from PyQt6.QtWidgets import (
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
)

from gui.components.table_clipboard import TableClipboard


class NumericTableWidgetItem(QTableWidgetItem):
    """QTableWidgetItem that sorts numerically by value when possible, or naturally for alphanumeric text."""

    def __init__(self, text: str = "", sort_value: Any = None):
        super().__init__(text)
        self._sort_value = sort_value
        self._original_color: Optional[QColor] = None

    def get_sort_value(self) -> Any:
        """Return the sort key for this cell."""
        if self._sort_value is not None:
            if pd.isna(self._sort_value):
                return float("-inf")
            if isinstance(self._sort_value, (int, float)):
                return float(self._sort_value)
            return self._sort_value

        txt = self.text().strip()
        if not txt or txt in ("-", "—", "N/A", "nan", "None", "null"):
            return float("-inf")

        # Try parsing numeric values (handles % signs and commas)
        cleaned = txt.rstrip("%").replace(",", "")
        try:
            return float(cleaned)
        except ValueError:
            pass

        # For alphanumeric strings (e.g. 'Story 1', 'Story 10', 'Base', 'Roof')
        # Split into text and integer chunks for natural sorting
        parts = re.split(r"(\d+)", txt)
        return [int(p) if p.isdigit() else p.lower() for p in parts if p]

    def __lt__(self, other: Any) -> bool:
        if not isinstance(other, QTableWidgetItem):
            return super().__lt__(other)

        v1 = self.get_sort_value()
        if isinstance(other, NumericTableWidgetItem):
            v2 = other.get_sort_value()
        else:
            txt2 = other.text().strip()
            if not txt2 or txt2 in ("-", "—", "N/A", "nan", "None", "null"):
                v2 = float("-inf")
            else:
                try:
                    v2 = float(txt2.rstrip("%").replace(",", ""))
                except ValueError:
                    parts = re.split(r"(\d+)", txt2)
                    v2 = [int(p) if p.isdigit() else p.lower() for p in parts if p]

        # Both numeric
        if isinstance(v1, (int, float)) and isinstance(v2, (int, float)):
            return v1 < v2

        # Both natural chunk lists
        if isinstance(v1, list) and isinstance(v2, list):
            for p1, p2 in zip(v1, v2):
                if p1 == p2:
                    continue
                if isinstance(p1, type(p2)):
                    return p1 < p2
                return str(p1) < str(p2)
            return len(v1) < len(v2)

        # Mixed comparison fallback
        return str(v1) < str(v2)


class PerimeterBorderDelegate(QStyledItemDelegate):
    """Delegate that draws bottom border on last row only and respects item background."""

    # Custom data role for bold text
    BoldRole = Qt.ItemDataRole.UserRole + 100

    def __init__(self, parent=None):
        super().__init__(parent)
        self._border_color = QColor("#1e2329")

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().initStyleOption(option, index)
        # The tables take click focus only for Ctrl+C: no focus rectangle and no
        # ::item:focus styling on the current cell.
        option.state &= ~QStyle.StateFlag.State_HasFocus

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex):
        # Get the item's background color if set
        table = self.parent()
        if isinstance(table, QTableWidget):
            item = table.item(index.row(), index.column())
            if item:
                bg = item.data(Qt.ItemDataRole.BackgroundRole)
                if bg and isinstance(bg, QColor) and bg.isValid():
                    painter.fillRect(option.rect, bg)

                # Check if text should be bold
                is_bold = item.data(self.BoldRole)
                if is_bold:
                    font = option.font
                    font.setBold(True)
                    option.font = font

        # Draw normal cell content
        super().paint(painter, option, index)

        # Get table dimensions for border drawing
        if not isinstance(table, QTableWidget):
            return

        row = index.row()
        row_count = table.rowCount()
        rect = option.rect

        # Bottom border - 1px for last row only
        if row == row_count - 1:
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            width = rect.width()
            painter.fillRect(
                rect.left(),
                rect.bottom(),
                min(width + 1, self.parent().viewport().width() - rect.left()),
                1,
                self._border_color,
            )
            painter.restore()


class ClickableTableWidget(QTableWidget):
    """QTableWidget that emits row click signals for Story column and supports header-click sorting."""

    rowClicked = pyqtSignal(int)  # Emitted when Story column (col 0) is clicked

    def __init__(self, parent=None, enable_header_sorting: bool = True):
        super().__init__(parent)
        self._border_color = QColor("#1e2329")
        # Set delegate for perimeter borders (right and bottom)
        self._perimeter_delegate = PerimeterBorderDelegate(self)
        self.setItemDelegate(self._perimeter_delegate)

        self._header_sorting_enabled = enable_header_sorting
        self._current_sort_section = -1
        self._current_sort_order = Qt.SortOrder.AscendingOrder

        header = self.horizontalHeader()
        header.setSectionsClickable(True)
        header.sectionClicked.connect(self._on_header_section_clicked)

        self.clipboard = TableClipboard(self)

    def _on_header_section_clicked(self, logical_index: int) -> None:
        """Handle header click to sort table columns."""
        if not self._header_sorting_enabled:
            return
        if self.rowCount() == 0 or logical_index >= self.columnCount():
            return

        if self._current_sort_section == logical_index:
            self._current_sort_order = (
                Qt.SortOrder.DescendingOrder
                if self._current_sort_order == Qt.SortOrder.AscendingOrder
                else Qt.SortOrder.AscendingOrder
            )
        else:
            self._current_sort_section = logical_index
            # Check if column is numeric to default to descending
            item = self.item(0, logical_index)
            is_numeric = False
            if item is not None:
                sort_v = getattr(item, "_sort_value", None)
                if isinstance(sort_v, (int, float)):
                    is_numeric = True
                elif hasattr(item, "get_sort_value"):
                    is_numeric = isinstance(item.get_sort_value(), (int, float))
            self._current_sort_order = (
                Qt.SortOrder.DescendingOrder if is_numeric else Qt.SortOrder.AscendingOrder
            )

        self.sortItems(logical_index, self._current_sort_order)
        header = self.horizontalHeader()
        header.setSortIndicatorShown(True)
        header.setSortIndicator(logical_index, self._current_sort_order)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            item = self.itemAt(event.pos())
            if item:
                # Only emit row click for Story column (col 0)
                if item.column() == 0:
                    self.rowClicked.emit(item.row())
        super().mousePressEvent(event)

    def paintEvent(self, event: QPaintEvent):
        # Draw normal table content
        super().paintEvent(event)

        # Draw left and right borders on viewport
        if self.rowCount() > 0 and self.columnCount() > 0:
            painter = QPainter(self.viewport())
            painter.setPen(Qt.PenStyle.NoPen)

            # Calculate content dimensions
            content_height = sum(self.rowHeight(i) for i in range(self.rowCount()))
            content_width = sum(self.columnWidth(i) for i in range(self.columnCount()))
            visible_width = min(content_width, self.viewport().width())

            # Draw 1px left border
            painter.fillRect(0, 0, 1, content_height, self._border_color)

            # Draw 1px right border (cap at viewport width to avoid overflow)
            painter.fillRect(visible_width - 1, 0, 1, content_height, self._border_color)

            painter.end()


class SelectableHeaderView(QHeaderView):
    """Custom horizontal header that supports hover + selection styling and sort indicators."""

    section_hovered = pyqtSignal(str)
    section_hover_left = pyqtSignal()

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self._selected_sections: set[str] = set()
        self._hovered_section = -1
        self.setMouseTracking(True)

    def set_selected_sections(self, sections: set[str]) -> None:
        self._selected_sections = sections
        self.viewport().update()

    def mouseMoveEvent(self, event):
        logical_index = self.logicalIndexAt(event.pos())

        if logical_index != self._hovered_section:
            self._hovered_section = logical_index
            table = self.parent()
            if isinstance(table, QTableWidget) and 0 <= logical_index < table.columnCount():
                item = table.horizontalHeaderItem(logical_index)
                if item:
                    col_name = item.text()
                    non_selectable = getattr(
                        table, "_non_selectable_columns", {"Story", "Avg", "Max", "Min"}
                    )
                    if col_name not in non_selectable:
                        self.section_hovered.emit(col_name)
            self.viewport().update()

        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hovered_section = -1
        self.section_hover_left.emit()
        self.viewport().update()
        super().leaveEvent(event)

    def paintEvent(self, event: QPaintEvent):
        # Paint all sections normally
        super().paintEvent(event)

        # Draw right border on the header's right edge (cap at viewport width to avoid overflow)
        table = self.parent()
        if isinstance(table, QTableWidget) and table.columnCount() > 0:
            painter = QPainter(self.viewport())
            painter.setPen(Qt.PenStyle.NoPen)

            # Calculate total width and cap to viewport to avoid painting beyond visible area
            total_width = sum(self.sectionSize(i) for i in range(table.columnCount()))
            visible_width = min(total_width, self.viewport().width())

            # Draw 1px right border at edge
            border_color = QColor("#1e2329")
            painter.fillRect(visible_width - 1, 0, 1, self.height(), border_color)
            painter.end()

    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int):
        painter.save()

        table = self.parent()
        if isinstance(table, QTableWidget) and logicalIndex < table.columnCount():
            item = table.horizontalHeaderItem(logicalIndex)
            col_name = item.text() if isinstance(item, QTableWidgetItem) else ""

            is_selected = col_name in self._selected_sections
            is_hovered = logicalIndex == self._hovered_section
            is_first = logicalIndex == 0
            is_last = logicalIndex == table.columnCount() - 1

            # Fill background
            if is_selected:
                painter.fillRect(rect, QColor("#2c5f6b"))
            elif is_hovered:
                painter.fillRect(rect, QColor("#1f2937"))
            else:
                painter.fillRect(rect, QColor("#161b22"))

            border_color = QColor("#1e2329")

            # Top border - 1px for perimeter
            painter.fillRect(rect.left(), rect.top(), rect.width() + 1, 1, border_color)

            # Bottom border (1px) - separates header from data
            painter.fillRect(rect.left(), rect.bottom(), rect.width() + 1, 1, border_color)

            # Left border - 1px for first column (perimeter)
            if is_first:
                painter.fillRect(rect.left(), rect.top(), 1, rect.height() + 1, border_color)

            # Right border - 1px for internal column separators only (cap at viewport width)
            if not is_last:
                border_x = min(rect.right(), self.viewport().width() - 1)
                painter.fillRect(border_x, rect.top(), 1, rect.height() + 1, border_color)

            # Draw text
            font = painter.font()
            if is_selected or is_hovered:
                font.setBold(True)
            painter.setFont(font)

            if is_selected:
                text_color = QColor("#ffffff")
            elif is_hovered:
                text_color = QColor("#67e8f9")
            else:
                text_color = QColor("#4a7d89")
            painter.setPen(text_color)

            has_sort_indicator = (
                self.isSortIndicatorShown() and self.sortIndicatorSection() == logicalIndex
            )

            if has_sort_indicator:
                # Reserve space on right for sort arrow
                arrow_margin = 14
                text_rect = QRect(
                    rect.left(), rect.top(), max(0, rect.width() - arrow_margin), rect.height()
                )
                painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, col_name)

                # Draw crisp sort arrow triangle
                arrow_w = 3.5
                arrow_h = 3.0
                ax = rect.right() - 8
                ay = rect.center().y()
                order = self.sortIndicatorOrder()

                painter.setBrush(QBrush(text_color))
                painter.setPen(Qt.PenStyle.NoPen)
                if order == Qt.SortOrder.AscendingOrder:
                    # Upward triangle
                    points = [
                        QPointF(ax - arrow_w, ay + arrow_h),
                        QPointF(ax + arrow_w, ay + arrow_h),
                        QPointF(ax, ay - arrow_h),
                    ]
                else:
                    # Downward triangle
                    points = [
                        QPointF(ax - arrow_w, ay - arrow_h),
                        QPointF(ax + arrow_w, ay - arrow_h),
                        QPointF(ax, ay + arrow_h),
                    ]
                painter.drawPolygon(QPolygonF(points))
            else:
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, col_name)

        painter.restore()

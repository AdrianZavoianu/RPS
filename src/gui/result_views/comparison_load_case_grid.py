"""Small-multiples grid comparing result sets one load case at a time.

The averaged comparison collapses every ground motion into a single line per
result set. This view keeps them apart: one compact story profile per load
case, all on one page, so individual ground motions can be read against each
other instead of only their mean.
"""

from __future__ import annotations

import pyqtgraph as pg
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gui.components.plot_builder import PlotBuilder
from gui.design_tokens import FormStyles, PALETTE
from services.result_service import LoadCaseComparisonDataset

# Result set colours, shared with the averaged comparison plot so a result set
# keeps the same colour in both modes.
RESULT_SET_COLORS = (
    "#3b82f6",  # Blue
    "#ef4444",  # Red
    "#10b981",  # Green
    "#f59e0b",  # Orange
    "#8b5cf6",  # Purple
    "#ec4899",  # Pink
)

_PANEL_MIN_WIDTH = 240
_PANEL_MIN_HEIGHT = 300
_SCROLLBAR_ALLOWANCE = 28

# Panel width divided by height. The averaged comparison plot fills a tall
# content pane next to the table and ends up square-to-portrait (~0.7-1.0);
# panels keep the same proportions so a story profile reads the same in both
# modes. Taller panels make the page scroll, which is expected here.
_PANEL_ASPECT = 0.85


def result_set_color(index: int) -> str:
    return RESULT_SET_COLORS[index % len(RESULT_SET_COLORS)]


class ComparisonLoadCaseGrid(QWidget):
    """Grid of per-load-case comparison plots."""

    MAX_COLUMNS = 4

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._panels: list[pg.PlotWidget] = []
        self._dataset: LoadCaseComparisonDataset | None = None
        self._columns = 0
        self._setup_ui()

    # ------------------------------------------------------------------ #
    # UI
    # ------------------------------------------------------------------ #

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Legend + status line
        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(4, 0, 4, 0)
        header_layout.setSpacing(12)
        self._legend_layout = header_layout
        header_layout.addStretch()
        layout.addWidget(header)

        self._message = QLabel("")
        self._message.setWordWrap(True)
        self._message.setStyleSheet(
            f"color: {PALETTE['text_muted']}; font-size: 12px; padding: 0px 4px;"
        )
        self._message.hide()
        layout.addWidget(self._message)

        # Scrollable panel grid
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        # Shared scroll-area chrome plus an explicit handle: against the dark
        # panels the default groove reads as the handle, making a page that is
        # at the top look half-scrolled.
        self._scroll.setStyleSheet(FormStyles.scroll_area() + f"""
            QScrollBar:vertical {{
                background-color: {PALETTE['bg_secondary']};
                width: 12px;
                border: none;
                margin: 0px;
            }}
            QScrollBar::handle:vertical {{
                background-color: {PALETTE['border_default']};
                border-radius: 6px;
                min-height: 30px;
            }}
            QScrollBar::handle:vertical:hover {{
                background-color: {PALETTE['accent_primary']};
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            """)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._grid_host = QWidget()
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(4, 4, 4, 4)
        self._grid.setSpacing(8)
        self._scroll.setWidget(self._grid_host)

        layout.addWidget(self._scroll, 1)

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def set_dataset(self, dataset: LoadCaseComparisonDataset | None) -> None:
        """Render one panel per load case."""
        self.clear()
        # A fresh result type starts at the top, not wherever the last one was left
        self._scroll.verticalScrollBar().setValue(0)

        if dataset is None or not dataset.panels or not dataset.stories:
            self._show_message(
                "No load cases are shared by the selected result sets."
                if dataset is not None
                else "No comparison data available."
            )
            return

        self._dataset = dataset

        for index, name in enumerate(dataset.result_set_names):
            self._add_legend_entry(result_set_color(index), name)

        value_range = self._value_range(dataset)
        self._panels = [
            self._build_panel(dataset=dataset, panel=panel, value_range=value_range)
            for panel in dataset.panels
        ]
        self._arrange(self._desired_columns())

        if dataset.warnings:
            self._show_message(" · ".join(dataset.warnings))

    def clear(self) -> None:
        """Remove every panel and legend entry."""
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._panels.clear()
        self._dataset = None
        self._columns = 0

        # Everything except the trailing stretch
        while self._legend_layout.count() > 1:
            item = self._legend_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        self._message.clear()
        self._message.hide()

    def panel_count(self) -> int:
        return len(self._panels)

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #

    def resizeEvent(self, event) -> None:
        """Re-flow the panels so every column stays inside the viewport."""
        super().resizeEvent(event)
        if not self._panels:
            return
        columns = self._desired_columns()
        if columns != self._columns:
            self._arrange(columns)
        else:
            self._apply_panel_height(columns)

    def _desired_columns(self) -> int:
        """Columns that fit the width, so nothing is clipped off the page.

        Measured from the widget itself rather than the scroll viewport, whose
        width only catches up after the layout has settled.
        """
        available = self.width() - _SCROLLBAR_ALLOWANCE
        spacing = self._grid.spacing()
        fitting = (available + spacing) // (_PANEL_MIN_WIDTH + spacing)
        return max(1, min(self.MAX_COLUMNS, int(fitting)))

    def _arrange(self, columns: int) -> None:
        """Place the built panels into a grid of the given width."""
        if not self._dataset:
            return

        while self._grid.count():
            self._grid.takeAt(0)

        for position, plot in enumerate(self._panels):
            row, column = divmod(position, columns)
            self._grid.addWidget(plot, row, column)
            # Story names are spelled out once per row; panels share the same
            # vertical scale, so the ticks stay meaningful without them.
            self._set_story_labels(plot, show=(column == 0))

        for column in range(self.MAX_COLUMNS):
            self._grid.setColumnStretch(column, 1 if column < columns else 0)

        self._columns = columns
        self._apply_panel_height(columns)

    def _apply_panel_height(self, columns: int) -> None:
        """Height each panel from its width, keeping the averaged plot's shape."""
        height = self._panel_height(columns)
        for plot in self._panels:
            plot.setFixedHeight(height)

    def _panel_width(self, columns: int) -> float:
        """Width one panel gets once margins, spacing and the scrollbar are taken."""
        margins = self._grid.contentsMargins()
        spacing = self._grid.spacing()
        available = self.width() - _SCROLLBAR_ALLOWANCE - margins.left() - margins.right()
        return max(_PANEL_MIN_WIDTH, (available - spacing * (columns - 1)) / max(1, columns))

    def _panel_height(self, columns: int) -> int:
        return int(max(_PANEL_MIN_HEIGHT, self._panel_width(columns) / _PANEL_ASPECT))

    def _set_story_labels(self, plot: pg.PlotWidget, show: bool) -> None:
        axis = plot.getAxis("left")
        if show:
            axis.setTicks([[(i, name) for i, name in enumerate(self._dataset.stories)]])
            plot.setLabel("left", "Building Height", **{"font-size": "9pt"})
        else:
            axis.setTicks([[]])
            plot.setLabel("left", "")

    def _show_message(self, text: str) -> None:
        self._message.setText(text)
        self._message.show()

    def _add_legend_entry(self, color: str, name: str) -> None:
        entry = QWidget()
        entry_layout = QHBoxLayout(entry)
        entry_layout.setContentsMargins(0, 0, 0, 0)
        entry_layout.setSpacing(6)

        swatch = QLabel()
        swatch.setFixedSize(12, 12)
        swatch.setStyleSheet(f"background-color: {color}; border-radius: 2px;")

        label = QLabel(name)
        label.setStyleSheet(f"color: {PALETTE['text_primary']}; font-size: 12px;")

        entry_layout.addWidget(swatch)
        entry_layout.addWidget(label)
        self._legend_layout.insertWidget(self._legend_layout.count() - 1, entry)

    @staticmethod
    def _value_range(dataset: LoadCaseComparisonDataset) -> tuple:
        """Common x-range so panels can be compared at a glance."""
        values = [
            value
            for panel in dataset.panels
            for series in panel.values.values()
            for value in series
            if value is not None
        ]
        if not values:
            return (0.0, 1.0)
        low, high = min(values), max(values)
        return (low, high) if high > low else (low, low + 1.0)

    def _build_panel(
        self,
        dataset: LoadCaseComparisonDataset,
        panel,
        value_range: tuple,
    ) -> pg.PlotWidget:
        from gui.components.plot_factory import create_plot_widget

        plot = create_plot_widget()
        plot.setMinimumWidth(_PANEL_MIN_WIDTH)

        story_positions = list(range(len(dataset.stories)))

        for index, name in enumerate(dataset.result_set_names):
            series = panel.values.get(name) or []
            x_values = [0.0 if value is None else value for value in series]
            plot.plot(
                x_values,
                story_positions,
                pen=pg.mkPen(result_set_color(index), width=2),
            )

        builder = PlotBuilder(plot, dataset.config)
        builder.setup_axes(dataset.stories)
        # Panel titles stay small - PlotBuilder.set_title sizes for full-page plots
        plot.setTitle(f"<b>{panel.load_case}</b>", color=PALETTE["text_secondary"], size="10pt")
        builder.set_story_range(len(dataset.stories), padding=0.02)
        builder.set_value_range(
            value_range[0], value_range[1], left_padding=0.03, right_padding=0.05
        )
        builder.set_dynamic_tick_spacing("bottom", value_range[0], value_range[1], num_intervals=4)

        return plot

"""Plot construction helpers for max/min results."""

from __future__ import annotations

import math

import pandas as pd
import pyqtgraph as pg
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from config.visual_config import (
    AVERAGE_SERIES_COLOR,
    ZERO_LINE_COLOR,
    STORY_PADDING_MAXMIN,
    series_color,
)
from gui.components.legend import InteractiveLegendItem, create_static_legend_item
from gui.components.plot_builder import PlotBuilder

from .maxmin_data_processor import MaxMinDataProcessor


class MaxMinPlotBuilder:
    """Builds plots and legends for max/min results."""

    def __init__(self, data_processor: MaxMinDataProcessor) -> None:
        self._data = data_processor

    def plot_maxmin_data(
        self,
        plot_widget,
        legend_layout,
        df: pd.DataFrame,
        max_cols: list[str],
        min_cols: list[str],
        story_names: list[str],
        direction: str,
        base_result_type: str,
        config,
        plot_items: dict,
        on_toggle,
        on_hover,
        on_leave,
    ) -> None:
        """Plot Max/Min drift data - horizontal orientation (drift on X, story on Y)."""
        plot_widget.clear()

        # Clear external legend
        self.clear_legend(legend_layout)
        plot_items.clear()

        if not story_names:
            return

        # Displacement profiles are anchored at the base (0 displacement at
        # ground). Only synthesize that "Base" row when the data doesn't already
        # contain one - some projects export a real "Base" story, and adding the
        # anchor on top of it produced a duplicate "Base" entry.
        has_existing_base = any(str(name).strip().lower() == "base" for name in story_names)
        include_base_anchor = base_result_type == "Displacements" and not has_existing_base
        num_stories = len(story_names)
        story_indices = list(range(num_stories))
        if include_base_anchor:
            story_labels = ["Base"] + list(story_names)
            base_index = 0
            story_indices = [idx + 1 for idx in range(len(story_names))]
        else:
            story_labels = list(story_names)
            base_index = None
            story_indices = list(range(len(story_names)))

        # Collect all drift values for range calculation
        all_values = []

        # Detect whether Min columns already include sign (element-level forces/axials)
        signed_min_values = self._data.has_signed_min_values(df, min_cols)

        y_positions = list(story_indices)
        if include_base_anchor:
            # Anchor all series at the base so plotted lines originate at (0, 0)
            y_positions = [base_index] + y_positions

        def plot_series(values: list, color, style: Qt.PenStyle):
            if include_base_anchor:
                values = [0.0] + values
            all_values.extend(values)
            return plot_widget.plot(
                values,
                y_positions,
                pen=pg.mkPen(color=color, width=2, style=style),
                antialias=True,
            )

        # One colour per load case: Max solid, Min dashed. A side the dataset lacks
        # is simply not drawn.
        pairs = self._data.pair_load_cases(max_cols, min_cols, direction)
        for idx, (load_case, max_col, min_col) in enumerate(pairs):
            color = series_color(idx)

            max_item = None
            if max_col is not None:
                max_values = df[max_col].values.tolist()
                max_item = plot_series(max_values, color, Qt.PenStyle.SolidLine)

            min_item = None
            if min_col is not None:
                if signed_min_values:
                    min_values = df[min_col].values.tolist()
                else:
                    # Magnitude-only datasets need to be mirrored to the negative side
                    min_values = (-df[min_col].values).tolist()
                min_item = plot_series(min_values, color, Qt.PenStyle.DashLine)

            # Store plot items for highlighting
            plot_items[load_case] = {
                "max_item": max_item,
                "min_item": min_item,
                "color": color,
                "width": 2,
            }

            # Add to legend ONCE - just the load case name (no "Max" or "Min")
            self.add_legend_item(legend_layout, color, load_case, on_toggle, on_hover, on_leave)

        # Plot average envelopes (drawn last so they sit on top)
        max_avg_series = self._data.compute_average_series(df, max_cols)
        if max_avg_series is not None:
            avg_values = max_avg_series.tolist()
            if include_base_anchor:
                avg_values = [0.0] + avg_values

            plot_widget.plot(
                avg_values,
                y_positions,
                pen=pg.mkPen(AVERAGE_SERIES_COLOR, width=5, style=Qt.PenStyle.SolidLine),
                antialias=True,
            )
            all_values.extend(avg_values)
            self.add_static_legend_item(
                legend_layout, AVERAGE_SERIES_COLOR, "Avg Max", Qt.PenStyle.SolidLine
            )

        min_avg_series = self._data.compute_average_series(
            df, min_cols, absolute=not signed_min_values
        )
        if min_avg_series is not None:
            raw_avg_values = min_avg_series.tolist()
            avg_values = raw_avg_values if signed_min_values else [-val for val in raw_avg_values]
            if include_base_anchor:
                avg_values = [0.0] + avg_values

            plot_widget.plot(
                avg_values,
                y_positions,
                pen=pg.mkPen(AVERAGE_SERIES_COLOR, width=5, style=Qt.PenStyle.DashLine),
                antialias=True,
            )
            all_values.extend(avg_values)
            self.add_static_legend_item(
                legend_layout, AVERAGE_SERIES_COLOR, "Avg Min", Qt.PenStyle.DashLine
            )

        # Add zero drift line for symmetry (vertical line at x=0)
        plot_widget.addLine(x=0, pen=pg.mkPen(ZERO_LINE_COLOR, width=1, style=Qt.PenStyle.DotLine))

        # Use PlotBuilder for axis configuration (matching normal drift page)
        builder = PlotBuilder(plot_widget, config)

        # Configure axes with story labels (include base if needed)
        builder.setup_axes(story_labels)

        # Set y-axis range with tight padding
        builder.set_story_range(len(story_labels), padding=STORY_PADDING_MAXMIN)

        # Calculate x-axis range from all values; missing values (NaN) are gaps, not data
        all_values = [v for v in all_values if math.isfinite(v) and v != 0.0]
        if all_values:
            min_val = min(all_values)
            max_val = max(all_values)
            builder.set_value_range(min_val, max_val, left_padding=0.03, right_padding=0.05)

        # Set title
        builder.set_title(f"Max/Min {base_result_type} - {direction}")

        # Set dynamic tick spacing (6 intervals based on data range)
        if all_values:
            builder.set_dynamic_tick_spacing("bottom", min_val, max_val, num_intervals=6)

        # Lock the view ranges to prevent auto-scaling during pen updates
        view_box = plot_widget.getPlotItem().getViewBox()
        view_box.enableAutoRange(enable=False)

    @staticmethod
    def add_legend_item(
        legend_layout, color: str, label: str, on_toggle, on_hover, on_leave
    ) -> None:
        """Add an interactive legend item to the external legend."""
        item_widget = InteractiveLegendItem(
            label=label,
            color=color,
            on_toggle=on_toggle,
            on_hover=on_hover,
            on_leave=on_leave,
        )
        legend_layout.addWidget(item_widget)

    @staticmethod
    def add_static_legend_item(
        legend_layout, color: str, label: str, pen_style: Qt.PenStyle
    ) -> None:
        """Add a non-interactive legend item (for aggregate lines like averages)."""
        legend_layout.addWidget(create_static_legend_item(color, label, pen_style))

    @staticmethod
    def clear_legend(legend_layout) -> None:
        """Clear all items from the external legend."""
        while legend_layout.count():
            item = legend_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    @staticmethod
    def _set_case_pens(case_data: dict, color) -> None:
        """Apply ``color`` to a load case's Max (solid) and Min (dashed) lines, where drawn."""
        width = case_data["width"]
        if case_data["max_item"] is not None:
            case_data["max_item"].setPen(pg.mkPen(color, width=width))
        if case_data["min_item"] is not None:
            case_data["min_item"].setPen(pg.mkPen(color, width=width, style=Qt.PenStyle.DashLine))

    @staticmethod
    def _faded(color, alpha: int) -> QColor:
        qcolor = QColor(color)
        qcolor.setAlpha(alpha)
        return qcolor

    @classmethod
    def highlight_load_cases(cls, plot_items: dict, selected_cases: list[str]) -> None:
        """Highlight selected load cases, dim others."""
        selected_set = set(selected_cases)
        for case_name, case_data in plot_items.items():
            color = case_data["color"]
            if selected_set and case_name not in selected_set:
                color = cls._faded(color, 40)
            cls._set_case_pens(case_data, color)

    def hover_load_case(self, plot_items: dict, current_selection: set, load_case: str) -> None:
        """Temporarily highlight a load case on hover."""
        if load_case not in plot_items:
            return

        for case_name, case_data in plot_items.items():
            color = case_data["color"]
            if case_name != load_case:
                color = self._faded(color, 60 if case_name in current_selection else 25)
            self._set_case_pens(case_data, color)

    def clear_hover(self, plot_items: dict, current_selection: set) -> None:
        """Clear hover effect and restore to selected state."""
        self.highlight_load_cases(plot_items, list(current_selection))

    def toggle_load_case_selection(
        self,
        plot_items: dict,
        current_selection: set,
        load_case: str,
        legend_layout,
    ) -> None:
        """Toggle selection of a load case."""
        if load_case in current_selection:
            current_selection.remove(load_case)
        else:
            current_selection.add(load_case)

        self.highlight_load_cases(plot_items, list(current_selection))

        for i in range(legend_layout.count()):
            item = legend_layout.itemAt(i).widget()
            if isinstance(item, InteractiveLegendItem):
                item.set_selected(item.label in current_selection)

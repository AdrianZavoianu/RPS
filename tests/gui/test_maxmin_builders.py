"""Max/Min plot and table builders on real Qt widgets.

GUI modules are imported inside the tests, after qt_app exists.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from config.result_config import get_config

CASES = ["DES_TH01", "MCE_TH01", "MCE_X_01", "DES_X", "Max_EQ"]


def _frame(columns: dict) -> pd.DataFrame:
    return pd.DataFrame({"Story": ["L1", "L2"], **columns})


def _directional(cases, direction="X"):
    columns = {}
    for i, case in enumerate(cases):
        columns[f"Max_{case}_{direction}"] = [1.0 + i, 2.0 + i]
        columns[f"Min_{case}_{direction}"] = [0.5 + i, 0.7 + i]
    return columns


def _plot(df, direction="X", base="Drifts"):
    import pyqtgraph as pg
    from PyQt6.QtWidgets import QVBoxLayout, QWidget

    from gui.maxmin_data_processor import MaxMinDataProcessor
    from gui.maxmin_plot_builder import MaxMinPlotBuilder

    processor = MaxMinDataProcessor()
    plot_widget = pg.PlotWidget()
    legend_host = QWidget()
    legend_layout = QVBoxLayout(legend_host)
    plot_items: dict = {}
    max_cols, min_cols = processor.split_direction_columns(df, direction)
    MaxMinPlotBuilder(processor).plot_maxmin_data(
        plot_widget,
        legend_layout,
        df,
        max_cols,
        min_cols,
        df["Story"].tolist(),
        direction,
        base,
        get_config(processor.get_config_key(base, direction)),
        plot_items,
        on_toggle=lambda case: None,
        on_hover=lambda case: None,
        on_leave=lambda: None,
    )
    legend = [legend_layout.itemAt(i).widget() for i in range(legend_layout.count())]
    return plot_widget, plot_items, legend, (legend_host, legend_layout)


def _average_curves(plot_widget):
    """The two average envelopes are the only width-5 curves."""
    return [
        item for item in plot_widget.getPlotItem().listDataItems() if item.opts["pen"].width() == 5
    ]


class TestPlot:
    def test_every_load_case_is_plotted_under_its_full_name(self, qt_app):
        from gui.components.legend import InteractiveLegendItem

        plot_widget, plot_items, legend, _keep = _plot(_frame(_directional(CASES)))

        assert sorted(plot_items) == sorted(CASES)
        labels = [w.label for w in legend if isinstance(w, InteractiveLegendItem)]
        assert sorted(labels) == sorted(CASES)
        for case, data in plot_items.items():
            assert data["max_item"] is not None and data["min_item"] is not None

    def test_a_load_case_with_one_side_plots_that_side(self, qt_app):
        df = _frame({"Max_A_X": [1.0, 2.0], "Min_B_X": [0.5, 0.7]})

        plot_widget, plot_items, _legend, _keep = _plot(df)

        assert plot_items["A"]["min_item"] is None
        assert plot_items["A"]["max_item"].getData()[0].tolist() == [1.0, 2.0]
        assert plot_items["B"]["max_item"] is None
        assert plot_items["B"]["min_item"].getData()[0].tolist() == [-0.5, -0.7]

    def test_highlight_and_hover_handle_a_missing_side(self, qt_app):
        from gui.maxmin_data_processor import MaxMinDataProcessor
        from gui.maxmin_plot_builder import MaxMinPlotBuilder

        df = _frame({"Max_A_X": [1.0, 2.0], "Min_B_X": [0.5, 0.7]})
        _plot_widget, plot_items, _legend, _keep = _plot(df)
        builder = MaxMinPlotBuilder(MaxMinDataProcessor())

        builder.highlight_load_cases(plot_items, ["A"])
        builder.hover_load_case(plot_items, {"A"}, "B")
        builder.clear_hover(plot_items, set())

        assert plot_items["B"]["min_item"].opts["pen"].color().alpha() == 255

    def test_a_story_without_values_has_no_average_point(self, qt_app):
        df = _frame({"Max_A_X": [1.0, None], "Min_A_X": [0.5, None]})

        plot_widget, _items, _legend, _keep = _plot(df)

        averages = [curve.xData.tolist() for curve in _average_curves(plot_widget)]
        assert len(averages) == 2
        assert sorted(avg[0] for avg in averages) == [-0.5, 1.0]
        # The story without values stays a gap, not a point at 0.
        assert all(math.isnan(avg[1]) for avg in averages)
        x_range = plot_widget.getPlotItem().getViewBox().viewRange()[0]
        assert all(math.isfinite(v) for v in x_range)


def _table(df, cols, direction, base):
    from PyQt6.QtWidgets import QTableWidget

    from gui.maxmin_data_processor import MaxMinDataProcessor
    from gui.maxmin_table_builder import MaxMinTableBuilder

    table = QTableWidget()
    MaxMinTableBuilder(MaxMinDataProcessor()).populate_single_table(
        table, df, cols, df["Story"].tolist(), direction, base, "blue_orange", is_max=True
    )
    return table


def _headers(table):
    return [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]


class TestTable:
    def test_headers_carry_the_full_load_case_names(self, qt_app):
        df = _frame(_directional(CASES))
        max_cols = [f"Max_{case}_X" for case in CASES]

        table = _table(df, max_cols, "X", "Drifts")

        assert _headers(table) == ["Story", *CASES, "Avg"]

    @pytest.mark.parametrize(
        "base, direction",
        [
            ("ColumnAxials", ""),
            ("BraceAxials", ""),
            ("Drifts", "X"),
            ("Forces", "Y"),
            ("WallShears", "V2"),
            ("QuadRotations", ""),
        ],
    )
    def test_decimals_follow_the_result_configuration(self, qt_app, base, direction):
        from gui.maxmin_data_processor import MaxMinDataProcessor

        suffix = f"_{direction}" if direction else ""
        col = f"Max_LC{suffix}"
        df = _frame({col: [1234.56789, 2.5]})
        decimals = get_config(MaxMinDataProcessor.get_config_key(base, direction)).decimal_places

        table = _table(df, [col], direction, base)

        assert table.item(0, 1).text() == f"{1234.56789:.{decimals}f}"
        assert table.item(0, 2).text() == f"{1234.56789:.{decimals}f}"

    def test_a_missing_value_is_shown_as_absent(self, qt_app):
        df = _frame({"Max_A_X": [1.0, None], "Max_B_X": [2.0, None]})

        table = _table(df, ["Max_A_X", "Max_B_X"], "X", "Forces")

        assert [table.item(1, c).text() for c in (1, 2, 3)] == ["-", "-", "-"]
        assert table.item(0, 3).text() == "2"

"""Reusable GUI components for RPS."""

from .export_selectors import ResultSetSelector, ResultTypeSelector
from .legend import InteractiveLegendItem
from .results_table_header import ClickableTableWidget, SelectableHeaderView, NumericTableWidgetItem
from .plot_factory import (
    create_plot_widget,
    configure_building_profile,
    configure_scatter_plot,
    configure_time_series,
    create_building_profile_plot,
    PLOT_COLORS,
)

__all__ = [
    "ResultSetSelector",
    "ResultTypeSelector",
    "InteractiveLegendItem",
    "ClickableTableWidget",
    "SelectableHeaderView",
    "NumericTableWidgetItem",
    # Plot factory
    "create_plot_widget",
    "configure_building_profile",
    "configure_scatter_plot",
    "configure_time_series",
    "create_building_profile_plot",
    "PLOT_COLORS",
]

"""Soil Pressure Plot widget - scatter plot and histogram showing pressure distribution across load cases."""

import numpy as np
import pandas as pd
import pyqtgraph as pg
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget, QTabWidget

from gui.components.point_inspector import (
    JOINT_IDENTITY_FIELDS,
    PointInspector,
    build_row_payloads,
    create_plot_toggle,
)


class SoilPressurePlotWidget(QWidget):
    """Widget for displaying soil pressures as scatter plot and histogram (load cases on X-axis, pressures on Y-axis)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value_label = "Soil Pressure (kN/m²)"
        self.setup_ui()
        self.current_data = None

    def setup_ui(self):
        """Setup the UI with tabs for scatter plot and histogram."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Toolbar row - point inspection toggle
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(4, 2, 4, 0)
        toolbar.addStretch()
        self._inspect_cb = create_plot_toggle(
            "Inspect",
            "Hover a data point to show its value and host joint. "
            "Click to pin info; click again to deactivate.",
            checked=True,
        )
        self._inspect_cb.toggled.connect(self._on_inspect_toggled)
        toolbar.addWidget(self._inspect_cb)
        layout.addLayout(toolbar)

        # Create tab widget
        from gui.design_tokens import FormStyles

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(FormStyles.tab_widget_minimal())

        # Create scatter plot widget using factory
        from gui.components.plot_factory import create_plot_widget, configure_scatter_plot

        self.plot_widget = create_plot_widget(show_border=False, grid_alpha=0.35)
        configure_scatter_plot(
            self.plot_widget, x_label="Load Case", y_label="Soil Pressure (kN/m²)"
        )

        # Create histogram widget using factory
        self.histogram_widget = create_plot_widget(
            plot_type="histogram", show_border=False, grid_alpha=0.35
        )
        configure_scatter_plot(
            self.histogram_widget, x_label="Soil Pressure (kN/m²)", y_label="Count"
        )

        self._inspector = PointInspector(self.plot_widget)
        self._inspector.set_enabled(True)

        # Add tabs
        self.tabs.addTab(self.plot_widget, "Scatter")
        self.tabs.addTab(self.histogram_widget, "Histogram")

        layout.addWidget(self.tabs)

    def _on_inspect_toggled(self, checked: bool):
        """Enable or disable the per-point hover readout."""
        self._inspector.set_enabled(checked)

    def load_dataset(
        self,
        df: pd.DataFrame,
        load_cases: list,
        result_type: str = "SoilPressures",
        value_label: str = None,
    ):
        """Load and display foundation joint data as scatter plot and histogram.

        Args:
            df: DataFrame with columns: Shell Object, Unique Name, and load case columns
            load_cases: List of load case column names
            result_type: 'SoilPressures' or 'VerticalDisplacements' to drive axis labels
            value_label: Explicit axis label for the measured value; overrides result_type
                when provided (e.g. 'Reaction FZ - Compression (kN)')
        """
        if df is None or df.empty or not load_cases:
            self.clear_data()
            return

        # Update axis labels based on the dataset being rendered
        if value_label:
            label = value_label
        elif result_type == "VerticalDisplacements":
            label = "Vertical Displacement (mm)"
        elif result_type.startswith("JointDisplacements"):
            label = "Joint Displacement (mm)"
            if result_type.endswith("_X"):
                label = "Joint Displacement UX (mm)"
            elif result_type.endswith("_Y"):
                label = "Joint Displacement UY (mm)"
        elif result_type.startswith("JointAccelerations"):
            label = "Joint Acceleration (g)"
            if result_type.endswith("_X"):
                label = "Joint Acceleration UX (g)"
            elif result_type.endswith("_Y"):
                label = "Joint Acceleration UY (g)"
        elif result_type.startswith("JointDrifts") or result_type == "JointDrifts":
            label = "Joint Drift [%]"
            if result_type.endswith("_X"):
                label = "Joint Drift X [%]"
            elif result_type.endswith("_Y"):
                label = "Joint Drift Y [%]"
        else:
            label = "Soil Pressure (kN/m²)"

        self._value_label = label
        self.plot_widget.setLabel("bottom", "Load Case")
        self.plot_widget.setLabel("left", label)
        self.histogram_widget.setLabel("bottom", label)
        self.histogram_widget.setLabel("left", "Count")

        self.current_data = df

        # Collect all pressure values for each load case (use absolute values).
        # The row index is kept so each plotted point can be traced back to its
        # host joint for the Inspect readout.
        load_case_data = []
        for i, load_case in enumerate(load_cases):
            if load_case in df.columns:
                values = df[load_case].dropna().abs()  # Use absolute values
                if len(values) > 0:
                    load_case_data.append(
                        {
                            "load_case": load_case,
                            "index": i,
                            "values": values.values,
                            "payloads": self._build_payloads(df, values, load_case),
                        }
                    )

        if not load_case_data:
            self.clear_data()
            return

        # Plot the scatter points
        self._plot_scatter(load_case_data)

        # Plot the histogram
        self._plot_histogram(load_case_data)

    def _build_payloads(self, df: pd.DataFrame, values: pd.Series, load_case: str) -> list:
        """Readout payloads for the plotted values, aligned with ``values``."""
        return build_row_payloads(
            df.loc[values.index].assign(_inspect_value=values.values),
            value_column="_inspect_value",
            value_label=self._value_label,
            identity_fields=JOINT_IDENTITY_FIELDS,
            extra={"Load case": load_case},
        )

    def _plot_scatter(self, load_case_data: list):
        """Plot scatter points with load cases on X-axis and individual pressure values on Y-axis.

        Args:
            load_case_data: List of dicts with keys: load_case, index, values, payloads
        """
        self.plot_widget.clear()
        self._inspector.begin_plot()

        if not load_case_data:
            return

        # Extract load case names for axis labels
        load_case_names = [item["load_case"] for item in load_case_data]

        # Track global min/max for Y-axis range
        all_values = []

        # Plot scatter points for each load case
        for item in load_case_data:
            x_index = item["index"]
            values = item["values"]
            all_values.extend(values)

            # Add small random jitter to X positions to avoid overlapping points
            # Jitter range: ±0.15 around the center position
            x_positions = np.ones(len(values)) * x_index + np.random.uniform(
                -0.15, 0.15, len(values)
            )

            # Create scatter plot
            scatter = pg.ScatterPlotItem(
                x=x_positions,
                y=values,
                size=6,
                pen=pg.mkPen(None),
                brush=pg.mkBrush(251, 146, 60, 180),  # #fb923c (orange) with alpha
                symbol="o",
            )
            self.plot_widget.addItem(scatter)
            self._inspector.add_points(scatter, item.get("payloads", []))

        # Set X-axis labels
        axis = self.plot_widget.getAxis("bottom")
        ticks = [(i, name) for i, name in enumerate(load_case_names)]
        axis.setTicks([ticks])

        # Set Y-axis range based on data
        if all_values:
            y_min = 0  # Start at 0 for pressure
            y_max = max(all_values) * 1.1  # Add 10% padding at top
            self.plot_widget.setYRange(y_min, y_max, padding=0)

    def _plot_histogram(self, load_case_data: list):
        """Plot histogram of all soil pressure values.

        Args:
            load_case_data: List of dicts with keys: load_case, index, values
        """
        self.histogram_widget.clear()

        # Collect all pressure values from all load cases
        all_pressures = []
        for item in load_case_data:
            all_pressures.extend(item["values"])

        if not all_pressures:
            return

        # Calculate histogram with automatic binning
        # Use 50 bins for good resolution
        counts, bin_edges = np.histogram(all_pressures, bins=50)

        # Create bar graph
        bin_width = bin_edges[1] - bin_edges[0]
        x_positions = bin_edges[:-1]  # Use left edge of each bin

        # Create bar chart
        bar_item = pg.BarGraphItem(
            x=x_positions,
            height=counts,
            width=bin_width,
            brush=pg.mkBrush(251, 146, 60, 180),  # Orange with alpha
            pen=pg.mkPen("#fb923c", width=1),
        )
        self.histogram_widget.addItem(bar_item)

        # Set Y-axis to start at 0
        max_count = max(counts) if len(counts) > 0 else 1
        self.histogram_widget.setYRange(0, max_count * 1.1, padding=0)

        # Set X-axis range with padding
        min_x = min(all_pressures)
        max_x = max(all_pressures)
        padding_x = (max_x - min_x) * 0.05
        self.histogram_widget.setXRange(min_x - padding_x, max_x + padding_x, padding=0)

    def clear_data(self):
        """Clear the plots."""
        self.plot_widget.clear()
        self.histogram_widget.clear()
        self._inspector.begin_plot()
        self.current_data = None

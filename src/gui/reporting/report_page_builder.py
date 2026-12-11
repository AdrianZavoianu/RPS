"""Page layout and section rendering orchestration for report previews."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QColor, QFont

from config.result_config import get_config

from .constants import PRINT_COLORS, ROTATION_KINDS
from .paint_primitives import draw_load_case_key, load_case_key_height
from .report_header_footer import ReportHeaderFooter
from .report_layout import (
    A4_HEIGHT_PX,
    A4_WIDTH_PX,
    FOOTER_HEIGHT,
    HEADER_HEIGHT,
    PAGE_MARGIN,
    SECTION_GAP,
)
from .report_plot_renderer import ReportPlotRenderer
from .report_section_loader import STORY_JOINT_TYPES
from .report_table_renderer import TABLE_NOTE_H, ReportTableRenderer, global_table_layout

# Load-case key under a pushover section title
KEY_FONT_PT = 6
KEY_LINE_H = 10
KEY_GAP = 4
# Height a pushover curves section asks for: its plot is the whole section
CURVES_PLOT_H = 300


class ReportPageBuilder:
    """Handles page layout, section positioning, and delegating rendering."""

    def __init__(
        self,
        header_footer: ReportHeaderFooter,
        table_renderer: ReportTableRenderer,
        plot_renderer: ReportPlotRenderer,
    ) -> None:
        self._header_footer = header_footer
        self._table_renderer = table_renderer
        self._plot_renderer = plot_renderer

    @staticmethod
    def estimate_section_height(section, available_width: int = 485) -> int:
        """Estimate height for a section."""
        height = 20  # Title
        key_h = load_case_key_height(
            QFont("Segoe UI", KEY_FONT_PT), available_width, KEY_LINE_H, section.load_case_key
        )
        if key_h:
            height += key_h + KEY_GAP

        if section.category == "Curves":
            return height + CURVES_PLOT_H

        # Check for element results (beam/column rotations)
        if (
            section.category == "Element"
            and hasattr(section, "element_data")
            and section.element_data is not None
        ):
            # Table: top 10 rows
            rows = min(len(section.element_data.get("top_10", [])), 10)
            height += 16 + rows * 14 + 8  # header + rows + gap
            # Plot
            height += 150
            return height

        # Check for joint results (soil pressures)
        if (
            section.category == "Joint"
            and hasattr(section, "joint_data")
            and section.joint_data is not None
        ):
            # Table: top 10 rows
            rows = min(len(section.joint_data.get("top_10", [])), 10)
            height += 16 + rows * 14 + 8  # header + rows + gap
            # Plot
            height += 150
            return height

        # Standard global results
        # Table
        if hasattr(section, "dataset") and section.dataset is not None:
            df = section.dataset.data
            if df is not None and not df.empty:
                is_pushover = section.analysis_context == "Pushover"
                layout = global_table_layout(df, is_pushover)
                height += 18 + len(layout.rows) * 14 + 4
                if layout.note:
                    height += TABLE_NOTE_H

        # Plot - use remaining space, minimum 200px
        height += 200
        return height

    @staticmethod
    def get_content_height() -> int:
        """Available content height."""
        return A4_HEIGHT_PX - 2 * PAGE_MARGIN - HEADER_HEIGHT - FOOTER_HEIGHT - 10

    def draw_page(
        self, painter: QPainter, sections: list, project_name: str, page_number: int
    ) -> None:
        """Draw the full page with header, sections, and footer."""
        content_x = PAGE_MARGIN
        content_width = A4_WIDTH_PX - 2 * PAGE_MARGIN
        content_top = PAGE_MARGIN + HEADER_HEIGHT + 4
        content_bottom = A4_HEIGHT_PX - PAGE_MARGIN - FOOTER_HEIGHT

        # Header
        self._header_footer.draw_header(
            painter, content_x, PAGE_MARGIN, content_width, project_name
        )

        # Calculate available height for sections
        available_height = content_bottom - content_top
        num_sections = len(sections)

        if num_sections > 0:
            # Distribute space evenly among sections
            section_height = (available_height - (num_sections - 1) * SECTION_GAP) // num_sections
            y = content_top

            for section in sections:
                self._draw_section(painter, content_x, y, content_width, section_height, section)
                y += section_height + SECTION_GAP

        # Footer
        self._header_footer.draw_footer(
            painter,
            content_x,
            A4_HEIGHT_PX - PAGE_MARGIN - FOOTER_HEIGHT,
            content_width,
            page_number,
        )

    def _draw_section(
        self, painter: QPainter, x: int, y: int, width: int, total_height: int, section
    ) -> None:
        """Draw a section with table and plot filling the allocated height."""
        # Title
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        title_h = 18
        title_gap = 6  # Space below title
        painter.drawText(
            x,
            y,
            width,
            title_h,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            section.title,
        )

        current_y = y + title_h + title_gap
        # The SimpleNamespace sections of the drawer contract tests carry no key
        key_h = draw_load_case_key(
            painter,
            x,
            current_y,
            width,
            QFont("Segoe UI", KEY_FONT_PT),
            KEY_LINE_H,
            getattr(section, "load_case_key", {}),
        )
        if key_h:
            current_y += key_h + KEY_GAP
        body_h = total_height - (current_y - y)

        if section.category == "Curves":
            self._draw_pushover_curves_section(painter, x, current_y, width, body_h, section)
            return

        # Check if this is an element section
        if (
            section.category == "Element"
            and hasattr(section, "element_data")
            and section.element_data is not None
        ):
            if section.result_type in ("BeamRotations", "ColumnRotations"):
                kind = "beam" if section.result_type == "BeamRotations" else "column"
                self._draw_rotations_section(kind, painter, x, current_y, width, body_h, section)
            else:
                self._draw_generic_element_section(painter, x, current_y, width, body_h, section)
            return

        # Check if this is a joint section
        if (
            section.category == "Joint"
            and hasattr(section, "joint_data")
            and section.joint_data is not None
        ):
            if section.result_type == "SoilPressures_Min":
                self._draw_soil_pressures_section(painter, x, current_y, width, body_h, section)
            else:
                self._draw_generic_joint_section(painter, x, current_y, width, body_h, section)
            return

        # Standard global results section
        # Check if this is Pushover analysis
        is_pushover = getattr(section, "analysis_context", "NLTHA") == "Pushover"

        # Table
        table_h = 0
        if (
            hasattr(section, "dataset")
            and section.dataset is not None
            and section.dataset.data is not None
        ):
            df = section.dataset.data
            if not df.empty:
                table_h = self._table_renderer.draw_table(
                    painter, x, current_y, width, section.dataset, is_pushover
                )
                current_y += table_h + 4

        # Plot fills remaining space
        remaining = body_h - table_h - 8
        if remaining > 50:
            self._plot_renderer.draw_plot(
                painter, x, current_y, width, remaining, section, is_pushover
            )

    def _draw_rotations_section(
        self,
        kind: str,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        available_height: int,
        section,
    ) -> None:
        """Draw a beam or column rotations section: top 10 table and scatter plot of all data."""
        element_data = section.element_data
        top_10_df = element_data["top_10"]
        load_cases = element_data["load_cases"]
        stories = element_data.get("stories", [])
        plot_data_max = element_data.get("plot_data_max", [])
        plot_data_min = element_data.get("plot_data_min", [])

        # Table for top 10 elements (by absolute average)
        decimals = get_config(ROTATION_KINDS[kind].result_type).decimal_places
        table_h = self._table_renderer.draw_rotations_table(
            kind, painter, x, y, width, top_10_df, load_cases, decimals
        )
        current_y = y + table_h + 8

        # Plot for all data (scatter) - pass both Max and Min data separately
        remaining = available_height - table_h - 12
        if remaining > 60:
            self._plot_renderer.draw_rotations_plot(
                kind, painter, x, current_y, width, remaining, plot_data_max, plot_data_min, stories
            )

    def _draw_pushover_curves_section(
        self,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        available_height: int,
        section,
    ) -> None:
        """Draw the pushover curves of one direction; the PDF replays this drawer."""
        self._plot_renderer.draw_pushover_curves(
            painter,
            x,
            y,
            width,
            available_height,
            section.curve_data["load_cases"],
            section.curve_data["curves"],
        )

    def _draw_soil_pressures_section(
        self,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        available_height: int,
        section,
    ) -> None:
        """Draw soil pressures section with top 10 table and scatter plot."""
        joint_data = section.joint_data
        top_10_df = joint_data["top_10"]
        load_cases = joint_data["load_cases"]
        plot_data = joint_data.get("plot_data", [])

        # Table for top 10 elements (by absolute average)
        table_h = self._table_renderer.draw_soil_pressures_table(
            painter,
            x,
            y,
            width,
            top_10_df,
            load_cases,
            get_config("SoilPressures_Min").decimal_places,
        )
        current_y = y + table_h + 8

        # Plot for all data (scatter)
        remaining = available_height - table_h - 12
        if remaining > 60:
            self._plot_renderer.draw_soil_pressures_plot(
                painter, x, current_y, width, remaining, plot_data, load_cases
            )

    def _draw_generic_element_section(
        self,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        available_height: int,
        section,
    ) -> None:
        """Draw generic element section with top 10 table and scatter plot."""
        # Try to infer label and unit from result type
        rt = section.result_type
        if rt == "WallShears":
            x_label = "Wall Shear [kN]"
        elif rt == "QuadRotations":
            x_label = "Quad Rotation [%]"
        elif rt == "ColumnShears":
            x_label = "Column Shear [kN]"
        elif rt == "ColumnAxials":
            x_label = "Column Axial [kN]"
        elif rt == "BraceAxials":
            x_label = "Brace Axial [kN]"
        else:
            x_label = get_config(rt).y_label

        self._draw_story_scatter_section(
            painter,
            x,
            y,
            width,
            available_height,
            section.element_data,
            x_label,
            get_config(rt).decimal_places,
        )

    def _draw_story_scatter_section(
        self,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        available_height: int,
        data: dict,
        x_label: str,
        decimals: int,
    ) -> None:
        """Top 10 table and a scatter of every value by story (element and story-scoped joints)."""
        top_10_df = data["top_10"]
        load_cases = data["load_cases"]
        stories = data.get("stories", [])
        plot_data_max = data.get("plot_data_max", [])
        plot_data_min = data.get("plot_data_min", [])

        table_h = self._table_renderer.draw_generic_element_table(
            painter, x, y, width, top_10_df, load_cases, decimals
        )
        current_y = y + table_h + 8

        remaining = available_height - table_h - 12
        if remaining > 60:
            self._plot_renderer.draw_generic_element_plot(
                painter,
                x,
                current_y,
                width,
                remaining,
                plot_data_max,
                plot_data_min,
                stories,
                x_label,
            )

    def _draw_generic_joint_section(
        self,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        available_height: int,
        section,
    ) -> None:
        """Draw generic joint section with top 10 table and scatter plot.

        Story-scoped joint results are drawn like the generic element sections; the PDF replays
        this drawer for every joint section but soil pressures, so it dispatches both kinds.
        """
        joint_data = section.joint_data
        config = get_config(section.result_type)
        value_label = config.y_label
        if section.result_type in STORY_JOINT_TYPES:
            self._draw_story_scatter_section(
                painter,
                x,
                y,
                width,
                available_height,
                joint_data,
                value_label,
                config.decimal_places,
            )
            return

        top_10_df = joint_data["top_10"]
        load_cases = joint_data["load_cases"]
        plot_data = joint_data.get("plot_data", [])

        table_h = self._table_renderer.draw_generic_joint_table(
            painter, x, y, width, top_10_df, load_cases, config.decimal_places
        )
        current_y = y + table_h + 8

        remaining = available_height - table_h - 12
        if remaining > 60:
            self._plot_renderer.draw_generic_joint_plot(
                painter, x, current_y, width, remaining, plot_data, load_cases, value_label
            )

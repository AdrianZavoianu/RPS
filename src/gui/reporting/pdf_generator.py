"""PDF generator using PyQt6's QPrinter."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt, QRectF, QMarginsF
from PyQt6.QtGui import (
    QPainter,
    QColor,
    QFont,
    QPen,
    QPageSize,
    QPageLayout,
    QPicture,
)
from PyQt6.QtPrintSupport import QPrinter, QPrintDialog

from .constants import PRINT_COLORS, PLOT_COLORS, AVERAGE_COLOR, MAX_PLOT_LINES
from .paint_primitives import draw_load_case_key
from .pdf_section_drawers import PushoverSectionDrawer
from .report_header_footer import ReportHeaderFooter
from .report_layout import A4_WIDTH_PX, PAGE_MARGIN
from .report_page_builder import ReportPageBuilder
from .report_plot_renderer import ReportPlotRenderer
from .report_table_renderer import ReportTableRenderer, global_table_layout

logger = logging.getLogger(__name__)


# Page margins in mm
PAGE_MARGIN_MM = 15
HEADER_HEIGHT_MM = 9
FOOTER_HEIGHT_MM = 10


class PDFGenerator:
    """Generate PDF reports using QPrinter.

    Renders report sections with:
    - Page header (logo + project name)
    - Section titles
    - Data tables
    - Building profile plots
    - Page numbers
    """

    def __init__(self, project_name: str):
        self.project_name = project_name
        self._logo_pixmap = ReportHeaderFooter.print_logo()
        self._section_drawer = PushoverSectionDrawer(self._draw_placeholder)
        # Element and joint sections without a print drawer use the preview's drawer
        self._preview_builder = ReportPageBuilder(
            ReportHeaderFooter(), ReportTableRenderer(), ReportPlotRenderer()
        )

    def generate(self, sections: list, output_path: str) -> None:
        """Generate PDF file from sections."""
        printer = self._setup_printer(output_path)

        painter = QPainter()
        if not painter.begin(printer):
            raise RuntimeError("Failed to initialize PDF painter")

        try:
            self._render_pages(painter, printer, sections)
        finally:
            painter.end()

    def show_print_dialog(self, sections: list, parent: QWidget) -> bool:
        """Show print dialog and print sections; False when the user cancels."""
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        printer.setPageOrientation(QPageLayout.Orientation.Portrait)

        dialog = QPrintDialog(printer, parent)
        dialog.setWindowTitle("Print Report")

        if dialog.exec() != QPrintDialog.DialogCode.Accepted:
            return False

        painter = QPainter()
        if not painter.begin(printer):
            raise RuntimeError(f"The printer '{printer.printerName()}' could not be started")

        try:
            self._render_pages(painter, printer, sections)
        finally:
            painter.end()

        return True

    def _setup_printer(self, output_path: str) -> QPrinter:
        """Configure QPrinter for PDF output."""
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(output_path)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        printer.setPageOrientation(QPageLayout.Orientation.Portrait)
        printer.setResolution(300)

        # Left, Top, Right, Bottom margins - reduced top margin for tighter header
        margins = QMarginsF(PAGE_MARGIN_MM, 8, PAGE_MARGIN_MM, PAGE_MARGIN_MM)
        printer.setPageMargins(margins, QPageLayout.Unit.Millimeter)

        return printer

    def _render_pages(self, painter: QPainter, printer: QPrinter, sections: list) -> None:
        """Render all sections across pages - one section per page for clarity."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        page_rect = printer.pageRect(QPrinter.Unit.DevicePixel)
        page_width = int(page_rect.width())
        page_height = int(page_rect.height())

        dpi = printer.resolution()
        mm_to_px = dpi / 25.4

        header_height = int(HEADER_HEIGHT_MM * mm_to_px)
        footer_height = int(FOOTER_HEIGHT_MM * mm_to_px)

        content_top = header_height + int(1 * mm_to_px)
        content_height = page_height - content_top - footer_height - int(4 * mm_to_px)

        # One section per page for proper sizing
        for page_number, section in enumerate(sections, start=1):
            if page_number > 1:
                printer.newPage()

            self._draw_header(painter, 0, 0, page_width, header_height, mm_to_px)
            self._draw_section(
                painter, 0, content_top, page_width, content_height, section, mm_to_px
            )
            self._draw_footer(
                painter,
                0,
                page_height - footer_height,
                page_width,
                footer_height,
                page_number,
                mm_to_px,
            )

    def _draw_header(
        self, painter: QPainter, x: int, y: int, width: int, height: int, mm_to_px: float
    ) -> None:
        """Draw page header with logo and project name."""
        logo_h = int(8 * mm_to_px)

        if not self._logo_pixmap.isNull():
            scaled_logo = self._logo_pixmap.scaledToHeight(
                logo_h, Qt.TransformationMode.SmoothTransformation
            )
            painter.drawPixmap(x, y, scaled_logo)
            logo_w = scaled_logo.width()
        else:
            logo_w = 0

        painter.setPen(QColor(PRINT_COLORS["text"]))
        font = QFont("Segoe UI", 12)
        painter.setFont(font)

        text_rect = QRectF(
            x + logo_w + int(3 * mm_to_px), y, width - logo_w - int(3 * mm_to_px), logo_h
        )
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            self.project_name,
        )

        painter.setPen(QPen(QColor(PRINT_COLORS["grid"]), 1))
        painter.drawLine(x, y + height, x + width, y + height)

    def _draw_section(
        self,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        total_height: int,
        section,
        mm_to_px: float,
    ) -> None:
        """Draw a report section with table and plot."""
        # Title
        painter.setPen(QColor(PRINT_COLORS["text"]))
        title_font = QFont("Segoe UI", 11, QFont.Weight.DemiBold)
        painter.setFont(title_font)

        title_h = int(5 * mm_to_px)
        title_gap = int(2 * mm_to_px)
        painter.drawText(
            x,
            y,
            width,
            title_h,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            section.title,
        )

        current_y = y + title_h + title_gap
        key_h = draw_load_case_key(
            painter,
            x,
            current_y,
            width,
            QFont("Segoe UI", 8),
            int(3.5 * mm_to_px),
            section.load_case_key,
        )
        if key_h:
            current_y += key_h + int(2 * mm_to_px)
        body_h = total_height - (current_y - y)

        # Check if this is Pushover analysis
        is_pushover = getattr(section, "analysis_context", "NLTHA") == "Pushover"

        if section.category == "Curves":
            self._draw_preview_section(
                painter,
                x,
                current_y,
                width,
                body_h,
                self._preview_builder._draw_pushover_curves_section,
                section,
            )
            return

        # Check if this is an element section (BeamRotations or ColumnRotations)
        if (
            section.category == "Element"
            and hasattr(section, "element_data")
            and section.element_data is not None
        ):
            if section.result_type in ("BeamRotations", "ColumnRotations"):
                self._section_drawer._draw_rotations_section(
                    "beam" if section.result_type == "BeamRotations" else "column",
                    painter,
                    x,
                    current_y,
                    width,
                    body_h,
                    section,
                    mm_to_px,
                )
            else:
                self._draw_preview_section(
                    painter,
                    x,
                    current_y,
                    width,
                    body_h,
                    self._preview_builder._draw_generic_element_section,
                    section,
                )
            return

        # Check if this is a joint section (SoilPressures)
        if (
            section.category == "Joint"
            and hasattr(section, "joint_data")
            and section.joint_data is not None
        ):
            if section.result_type == "SoilPressures_Min":
                self._section_drawer._draw_soil_pressures_section(
                    painter,
                    x,
                    current_y,
                    width,
                    body_h,
                    section,
                    mm_to_px,
                )
            else:
                self._draw_preview_section(
                    painter,
                    x,
                    current_y,
                    width,
                    body_h,
                    self._preview_builder._draw_generic_joint_section,
                    section,
                )
            return

        # Standard global results section
        # Table
        table_h = 0
        if (
            hasattr(section, "dataset")
            and section.dataset is not None
            and section.dataset.data is not None
        ):
            df = section.dataset.data
            if not df.empty:
                table_h = self._draw_table(
                    painter, x, current_y, width, section.dataset, mm_to_px, is_pushover
                )
                current_y += table_h + int(2 * mm_to_px)

        # Plot fills remaining space
        remaining = body_h - table_h - int(4 * mm_to_px)
        if remaining > int(20 * mm_to_px):
            self._draw_plot(painter, x, current_y, width, remaining, section, mm_to_px, is_pushover)

    @staticmethod
    def _draw_preview_section(
        painter: QPainter, x: int, y: int, width: int, height: int, draw, section
    ) -> None:
        """Draw a section with a preview drawer, scaled from preview to printer geometry.

        The drawer paints into a QPicture at the preview's width; replaying the picture on the
        printer keeps it vector and keeps the text in proportion. drawPicture already scales by
        the printer-to-picture resolution ratio, so that ratio is taken out of the scale.
        """
        preview_width = A4_WIDTH_PX - 2 * PAGE_MARGIN
        scale = width / preview_width
        picture = QPicture()
        recorder = QPainter(picture)
        recorder.setRenderHint(QPainter.RenderHint.Antialiasing)
        recorder.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        try:
            draw(recorder, 0, 0, preview_width, int(height / scale), section)
        finally:
            recorder.end()
        resolution_ratio = painter.device().logicalDpiX() / picture.logicalDpiX()
        painter.save()
        painter.translate(x, y)
        painter.scale(scale / resolution_ratio, scale / resolution_ratio)
        painter.drawPicture(0, 0, picture)
        painter.restore()

    def _draw_table(
        self,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        dataset,
        mm_to_px: float,
        is_pushover: bool = False,
    ) -> int:
        """Draw data table. Returns height used."""
        df = dataset.data
        decimals = dataset.config.decimal_places

        row_h = int(4 * mm_to_px)
        header_h = int(5 * mm_to_px)
        layout = global_table_layout(df, is_pushover)
        max_rows = len(layout.rows)
        data_cols = layout.load_cases + layout.summary

        if not data_cols:
            return 0

        story_w = int(12 * mm_to_px)
        col_w = (width - story_w) // len(data_cols)

        # Header
        painter.fillRect(x, y, width, header_h, QColor(PRINT_COLORS["header_bg"]))
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))

        painter.drawText(x, y, story_w, header_h, Qt.AlignmentFlag.AlignCenter, "Story")
        for i, col in enumerate(data_cols):
            cx = x + story_w + i * col_w
            label = str(col)[:6]
            painter.drawText(cx, y, col_w, header_h, Qt.AlignmentFlag.AlignCenter, label)

        # Rows
        painter.setFont(QFont("Segoe UI", 8))
        for row_i, df_row in enumerate(layout.rows):
            ry = y + header_h + row_i * row_h

            if row_i % 2 == 1:
                painter.fillRect(x, ry, width, row_h, QColor(PRINT_COLORS["row_alt"]))

            story = (
                str(df["Story"].iloc[df_row])[:8]
                if "Story" in df.columns
                else str(df.index[df_row])[:8]
            )
            painter.setPen(QColor(PRINT_COLORS["text"]))
            painter.drawText(x, ry, story_w, row_h, Qt.AlignmentFlag.AlignCenter, story)

            for col_i, col in enumerate(data_cols):
                cx = x + story_w + col_i * col_w
                val = df[col].iloc[df_row]
                if pd.isna(val):
                    txt = "-"
                elif isinstance(val, (int, float)):
                    txt = f"{val:.{decimals}f}"
                else:
                    txt = str(val)[:6]
                painter.drawText(cx, ry, col_w, row_h, Qt.AlignmentFlag.AlignCenter, txt)

        # Border and grid
        total_h = header_h + max_rows * row_h
        painter.setPen(QPen(QColor(PRINT_COLORS["border"]), 1))
        painter.drawRect(x, y, width, total_h)
        painter.drawLine(x + story_w, y, x + story_w, y + total_h)
        for i in range(1, len(data_cols)):
            lx = x + story_w + i * col_w
            painter.drawLine(lx, y, lx, y + total_h)
        for i in range(max_rows + 1):
            ly = y + header_h + i * row_h
            painter.drawLine(x, ly, x + width, ly)

        if layout.note:
            note_h = int(4 * mm_to_px)
            painter.setPen(QColor(PRINT_COLORS["text_muted"]))
            painter.setFont(QFont("Segoe UI", 7))
            painter.drawText(
                x,
                y + total_h + int(0.5 * mm_to_px),
                width,
                note_h - int(0.5 * mm_to_px),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                layout.note,
            )
            total_h += note_h

        return total_h

    def _draw_plot(
        self,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        height: int,
        section,
        mm_to_px: float,
        is_pushover: bool = False,
    ) -> None:
        """Draw building profile plot."""
        if not hasattr(section, "dataset") or section.dataset is None:
            self._draw_placeholder(painter, x, y, width, height, section.title)
            return

        df = section.dataset.data
        if df is None or df.empty:
            self._draw_placeholder(painter, x, y, width, height, section.title)
            return

        # Margins
        left_m = int(15 * mm_to_px)
        right_m = int(3 * mm_to_px)
        top_m = int(3 * mm_to_px)
        bottom_m = int(12 * mm_to_px)

        plot_x = x + left_m
        plot_y = y + top_m
        plot_w = width - left_m - right_m
        plot_h = height - top_m - bottom_m

        if plot_w < int(20 * mm_to_px) or plot_h < int(15 * mm_to_px):
            return

        # Plot background
        painter.fillRect(plot_x, plot_y, plot_w, plot_h, QColor(PRINT_COLORS["plot_bg"]))
        painter.setPen(QPen(QColor(PRINT_COLORS["border"]), 1))
        painter.drawRect(plot_x, plot_y, plot_w, plot_h)

        # Data
        stories = df["Story"].tolist() if "Story" in df.columns else df.index.tolist()
        load_cols = [
            c
            for c in df.columns
            if c not in {"Story", "Avg", "Max", "Min", "Average", "Maximum", "Minimum"}
        ]

        if not load_cols or not stories:
            self._draw_placeholder(painter, x, y, width, height, section.title)
            return

        numeric_df = df[load_cols].apply(pd.to_numeric, errors="coerce")
        values = numeric_df.values.flatten()
        values = values[~np.isnan(values)]

        if len(values) == 0:
            self._draw_placeholder(painter, x, y, width, height, section.title)
            return

        # Ranges with nice tick values
        v_min, v_max = float(np.min(values)), float(np.max(values))
        n_stories = len(stories)

        tick_values, x_min, x_max = self._nice_ticks(v_min, v_max)

        def to_px_x(v):
            if x_max == x_min:
                return plot_x + plot_w / 2
            return plot_x + (v - x_min) / (x_max - x_min) * plot_w

        def to_px_y(i):
            return plot_y + plot_h - (i + 0.5) / n_stories * plot_h

        # Grid
        painter.setPen(QPen(QColor(PRINT_COLORS["grid"]), 1, Qt.PenStyle.DotLine))
        for i in range(n_stories):
            py = int(to_px_y(i))
            painter.drawLine(plot_x, py, plot_x + plot_w, py)
        for v in tick_values:
            px = int(to_px_x(v))
            if plot_x <= px <= plot_x + plot_w:
                painter.drawLine(px, plot_y, px, plot_y + plot_h)

        # Lines
        drawn_cols = load_cols[:MAX_PLOT_LINES]
        line_width = max(1, int(0.4 * mm_to_px))
        for idx, col in enumerate(drawn_cols):
            vals = numeric_df[col].fillna(0).tolist()
            color = QColor(PLOT_COLORS[idx % len(PLOT_COLORS)])
            painter.setPen(QPen(color, line_width))
            for i in range(len(vals) - 1):
                painter.drawLine(
                    int(to_px_x(vals[i])),
                    int(to_px_y(i)),
                    int(to_px_x(vals[i + 1])),
                    int(to_px_y(i + 1)),
                )

        # Draw average line only for NLTHA (not Pushover)
        if not is_pushover:
            avg = numeric_df.mean(axis=1, skipna=True).fillna(0).tolist()
            avg_width = max(3, int(1.0 * mm_to_px))  # Thicker for prominence
            painter.setPen(QPen(QColor(AVERAGE_COLOR), avg_width, Qt.PenStyle.DashLine))
            for i in range(len(avg) - 1):
                painter.drawLine(
                    int(to_px_x(avg[i])),
                    int(to_px_y(i)),
                    int(to_px_x(avg[i + 1])),
                    int(to_px_y(i + 1)),
                )

        # Legend setup
        legend_items = [
            (col[:6], PLOT_COLORS[i % len(PLOT_COLORS)]) for i, col in enumerate(drawn_cols)
        ]
        # Add Avg to legend only for NLTHA (not Pushover)
        if not is_pushover:
            legend_items.append(("Avg", AVERAGE_COLOR))

        item_w = int(12 * mm_to_px)
        max_cols = min(len(legend_items), plot_w // item_w)
        item_h = int(3 * mm_to_px)
        total_legend_w = max_cols * item_w
        legend_start_x = plot_x + (plot_w - total_legend_w) // 2

        # Axes
        painter.setPen(QPen(QColor(PRINT_COLORS["text"]), 1))
        painter.drawLine(plot_x, plot_y, plot_x, plot_y + plot_h)
        painter.drawLine(plot_x, plot_y + plot_h, plot_x + plot_w, plot_y + plot_h)

        # Y labels (stories)
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.setFont(QFont("Segoe UI", 8))
        for i, s in enumerate(stories):
            py = int(to_px_y(i))
            painter.drawText(
                x + int(3 * mm_to_px),
                py - int(1.5 * mm_to_px),
                left_m - int(5 * mm_to_px),
                int(3 * mm_to_px),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                str(s)[:8],
            )

        # Y axis label
        painter.save()
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.translate(x + int(1 * mm_to_px), plot_y + plot_h // 2)
        painter.rotate(-90)
        painter.drawText(
            int(-8 * mm_to_px),
            0,
            int(16 * mm_to_px),
            int(3 * mm_to_px),
            Qt.AlignmentFlag.AlignCenter,
            "Story",
        )
        painter.restore()

        # X tick labels
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.setFont(QFont("Segoe UI", 8))
        for v in tick_values:
            px = int(to_px_x(v))
            if plot_x <= px <= plot_x + plot_w:
                if v == int(v):
                    label = f"{int(v)}"
                else:
                    label = f"{v:.2f}"
                painter.drawText(
                    px - int(6 * mm_to_px),
                    plot_y + plot_h + int(0.5 * mm_to_px),
                    int(12 * mm_to_px),
                    int(3 * mm_to_px),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    label,
                )

        # X axis label (use y_label from config which has units)
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        x_label = getattr(section.dataset.config, "y_label", None)
        if not x_label:
            unit = getattr(section.dataset.config, "unit", "")
            x_label = f"{section.result_type} ({unit})" if unit else section.result_type
        painter.drawText(
            plot_x,
            plot_y + plot_h + int(3.5 * mm_to_px),
            plot_w,
            int(3 * mm_to_px),
            Qt.AlignmentFlag.AlignCenter,
            x_label,
        )

        if len(load_cols) > len(drawn_cols):
            painter.setPen(QColor(PRINT_COLORS["text_muted"]))
            painter.setFont(QFont("Segoe UI", 7))
            painter.drawText(  # in the top margin, clear of the lines
                plot_x,
                y,
                plot_w,
                top_m,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{len(drawn_cols)} of {len(load_cols)} load cases plotted",
            )

        # Legend - below axis name
        legend_y_final = plot_y + plot_h + int(7 * mm_to_px)
        painter.setFont(QFont("Segoe UI", 8))
        for i, (label, color) in enumerate(legend_items):
            row = i // max_cols
            col = i % max_cols
            lx = legend_start_x + col * item_w
            ly = legend_y_final + row * item_h

            painter.setPen(QPen(QColor(color), 2))
            painter.drawLine(
                lx, ly + int(1 * mm_to_px), lx + int(3 * mm_to_px), ly + int(1 * mm_to_px)
            )

            painter.setPen(QColor(PRINT_COLORS["text"]))
            painter.drawText(
                lx + int(4 * mm_to_px),
                ly,
                item_w - int(4 * mm_to_px),
                item_h,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                label,
            )

    def _nice_ticks(self, vmin: float, vmax: float, n_ticks: int = 5):
        """Generate nicely rounded tick values."""
        from .paint_primitives import nice_ticks_range

        return nice_ticks_range(vmin, vmax, n_ticks)

    def _draw_placeholder(
        self, painter: QPainter, x: int, y: int, w: int, h: int, title: str
    ) -> None:
        """Draw placeholder for missing data."""
        painter.fillRect(x, y, w, h, QColor("#f8fafc"))
        painter.setPen(QPen(QColor(PRINT_COLORS["border"]), 1))
        painter.drawRect(x, y, w, h)
        painter.setPen(QColor(PRINT_COLORS["text_muted"]))
        painter.setFont(QFont("Segoe UI", 8))
        painter.drawText(x, y, w, h, Qt.AlignmentFlag.AlignCenter, f"No data\n{title}")

    def _draw_footer(
        self,
        painter: QPainter,
        x: int,
        y: int,
        width: int,
        height: int,
        page_number: int,
        mm_to_px: float,
    ) -> None:
        """Draw page footer with page number aligned right."""
        painter.setPen(QColor(PRINT_COLORS["text_muted"]))
        font = QFont("Segoe UI", 9)
        painter.setFont(font)
        painter.drawText(
            x,
            y,
            width,
            height,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"Page {page_number}",
        )

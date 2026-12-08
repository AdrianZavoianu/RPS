"""Header and footer rendering for report preview pages."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QPainter, QColor, QFont, QPixmap, QPen

from gui.icon_utils import colored_logo_image

from .constants import PRINT_COLORS

PRINT_LOGO_COLOR = "#1f5c6a"
from .report_layout import HEADER_HEIGHT, FOOTER_HEIGHT


class ReportHeaderFooter:
    """Renders the header and footer for report pages."""

    def __init__(self, logo: QPixmap | None = None) -> None:
        self._logo = logo if logo is not None else QPixmap()

    @staticmethod
    def print_logo() -> QPixmap:
        """The logo in the print colour (dark teal on the white page)."""
        return QPixmap.fromImage(colored_logo_image(PRINT_LOGO_COLOR))

    def draw_header(self, painter: QPainter, x: int, y: int, width: int, project_name: str) -> None:
        """Draw compact header with logo and project name."""
        # Logo - 22px height, positioned at top
        logo_h = 22
        if not self._logo.isNull():
            scaled = self._logo.scaledToHeight(logo_h, Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(x, y, scaled)
            logo_w = scaled.width()
        else:
            logo_w = 0

        # Project name - aligned with logo
        painter.setPen(QColor(PRINT_COLORS["text"]))
        painter.setFont(QFont("Segoe UI", 9))
        text_rect = QRectF(x + logo_w + 10, y, width - logo_w - 10, logo_h)
        painter.drawText(
            text_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, project_name
        )

        # Separator - small gap below logo
        painter.setPen(QPen(QColor(PRINT_COLORS["grid"]), 1))
        painter.drawLine(x, y + HEADER_HEIGHT, x + width, y + HEADER_HEIGHT)

    def draw_footer(self, painter: QPainter, x: int, y: int, width: int, page_number: int) -> None:
        """Draw the footer with page number."""
        painter.setPen(QColor(PRINT_COLORS["text_muted"]))
        painter.setFont(QFont("Segoe UI", 7))
        painter.drawText(
            x,
            y,
            width,
            FOOTER_HEIGHT,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"Page {page_number}",
        )

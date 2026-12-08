"""Existing RPS brand assets. Semantic interface icons live in gui.icons."""

from functools import lru_cache
import logging
import math
from pathlib import Path
import sys

import numpy as np

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication

from .icons.registry import IconError, resource_directory

ICONS_DIR = resource_directory() / "icons"
logger = logging.getLogger(__name__)


def get_app_icon() -> QIcon:
    """Use the bundled multi-size icon built from the existing RPS brand mask."""
    icon = QIcon(str(ICONS_DIR / "RPS.ico"))
    if icon.isNull():
        message = f"Cannot load application brand icon: {ICONS_DIR / 'RPS.ico'}"
        if not getattr(sys, "frozen", False):
            raise IconError(message)
        logger.error("%s; using the existing PNG brand mask", message)
        icon = QIcon(get_colored_icon_pixmap("RPS_icon", "#5a9daa", 64))
    return icon


@lru_cache(maxsize=None)
def colored_logo_image(color: str) -> QImage:
    """The RPS logo mask in one colour, computed once per colour.

    Every pixel with alpha > 0 takes the colour's RGB and keeps its alpha; fully transparent
    pixels are left as they are. Callers must not modify the returned (shared) image.
    """
    target = QColor(color)
    if not target.isValid():
        raise ValueError(f"Invalid brand color: {color}")
    path = ICONS_DIR / "RPS_Logo.png"
    image = QImage(str(path))
    if image.isNull():
        message = f"Cannot load brand logo: {path}"
        if not getattr(sys, "frozen", False):
            raise IconError(message)
        logger.error(message)
        return QImage()
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    width, height, stride = image.width(), image.height(), image.bytesPerLine()
    bits = image.constBits()
    bits.setsize(image.sizeInBytes())
    rows = np.frombuffer(bytes(bits), dtype=np.uint8).reshape(height, stride).copy()
    # ARGB32 pixels are native-endian 0xAARRGGBB words, so a uint32 view is byte-order safe
    pixels = rows[:, : width * 4].view(np.uint32)
    rgb = np.uint32(target.rgb() & 0x00FFFFFF)
    visible = (pixels >> 24) > 0
    pixels[visible] = (pixels[visible] & np.uint32(0xFF000000)) | rgb
    return QImage(rows.tobytes(), width, height, stride, QImage.Format.Format_ARGB32).copy()


def set_app_icons(app: QApplication) -> None:
    """Set the application, window and taskbar brand through Qt."""
    app.setWindowIcon(get_app_icon())


def get_colored_icon_pixmap(
    icon_name: str, color: str, size: int = 24, *, dpr: float = 1.0
) -> QPixmap:
    """Tint an existing brand mask's alpha channel at the requested display scale."""
    if Path(icon_name).name != icon_name or size <= 0 or not math.isfinite(dpr) or dpr <= 0:
        raise ValueError("Invalid brand asset name, size or DPR")
    target = QColor(color)
    if not target.isValid():
        raise ValueError(f"Invalid brand color: {color}")
    path = ICONS_DIR / f"{icon_name}.png"
    source = QImage(str(path))
    pixels = math.ceil(size * dpr)
    result = QImage(pixels, pixels, QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(Qt.GlobalColor.transparent)
    if source.isNull():
        message = f"Cannot load brand mask: {path}"
        if not getattr(sys, "frozen", False):
            raise IconError(message)
        logger.error(message)
    else:
        scaled = source.scaled(
            pixels,
            pixels,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter = QPainter(result)
        painter.drawImage((pixels - scaled.width()) // 2, (pixels - scaled.height()) // 2, scaled)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(result.rect(), target)
        painter.end()
    result.setDevicePixelRatio(dpr)
    return QPixmap.fromImage(result)

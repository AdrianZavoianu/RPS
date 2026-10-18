"""GUI-thread, state-aware rendering of semantic icons at the requested DPR."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import logging
import math
import sys

from PyQt6.QtCore import QByteArray, QEvent, QObject, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QIconEngine, QImage, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication

from gui.design_tokens import PALETTE
from .registry import (
    DIAGNOSTIC_SVG,
    IconAsset,
    IconError,
    IconRegistry,
    IconVariant,
    default_registry,
)
from .svg import tint_svg

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IconColors:
    """Explicit foregrounds for surfaces whose states differ from the defaults."""

    normal: str
    active: str
    selected: str
    disabled: str
    checked: str

    def __post_init__(self):
        for value in (self.normal, self.active, self.selected, self.disabled, self.checked):
            color = QColor(value)
            if not color.isValid() or color.alpha() != 255:
                raise ValueError(f"Invalid opaque icon foreground: {value}")

    @classmethod
    def secondary(cls) -> IconColors:
        return cls(
            PALETTE["text_secondary"],
            PALETTE["text_primary"],
            PALETTE["accent_secondary"],
            PALETTE["text_muted"],
            PALETTE["accent_secondary"],
        )

    @classmethod
    def tabs(cls) -> IconColors:
        """Match the teal selected foreground of RPS result tabs."""
        return cls(
            PALETTE["text_muted"],
            PALETTE["text_primary"],
            PALETTE["accent_primary"],
            PALETTE["text_muted"],
            PALETTE["accent_primary"],
        )

    @classmethod
    def on_accent(cls) -> IconColors:
        """Contrast on filled action buttons, with an explicit disabled state."""
        return cls("#ffffff", "#ffffff", "#ffffff", PALETTE["text_muted"], "#ffffff")

    def foreground(self, mode: QIcon.Mode, state: QIcon.State) -> str:
        if mode == QIcon.Mode.Disabled:
            value = self.disabled
        elif mode == QIcon.Mode.Selected:
            value = self.selected
        elif state == QIcon.State.On:
            value = self.checked
        elif mode == QIcon.Mode.Active:
            value = self.active
        else:
            value = self.normal
        return QColor(value).name()


def _require_gui_thread() -> QApplication:
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        raise RuntimeError("Create QApplication before requesting icons")
    # Query the existing Qt thread without adopting a foreign Python worker.
    if not app.thread().isCurrentThread():
        raise RuntimeError("Create and render icons only on the QApplication thread")
    return app


def _render(svg: bytes, width: int, height: int, dpr: float, color: str) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(tint_svg(svg, color)))
    if not renderer.isValid():
        raise IconError("Qt rejected the icon SVG")
    image = QImage(
        math.ceil(width * dpr), math.ceil(height * dpr), QImage.Format.Format_ARGB32_Premultiplied
    )
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Use the exact scaled logical rectangle; ceiling only allocates the buffer.
        side = min(width, height) * dpr
        renderer.render(
            painter, QRectF((width * dpr - side) / 2, (height * dpr - side) / 2, side, side)
        )
    finally:
        painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


@lru_cache(maxsize=256)
def _raster(
    semantic_id: str,
    revision: str,
    variant: IconVariant,
    width: int,
    height: int,
    dpr: float,
    foreground: str,
) -> QPixmap:
    return _render(variant.svg, width, height, dpr, foreground)


def clear_icon_cache() -> None:
    """Clear raster state after palette/display changes; existing QIcons stay valid."""
    _require_gui_thread()
    _raster.cache_clear()


class _CacheInvalidator(QObject):
    def eventFilter(self, watched, event):
        if event.type() in {
            QEvent.Type.ApplicationPaletteChange,
            QEvent.Type.PaletteChange,
            QEvent.Type.DevicePixelRatioChange,
        }:
            _raster.cache_clear()
        return False


def _install_invalidator(app: QApplication) -> None:
    if not hasattr(app, "_rps_icon_cache_invalidator"):
        invalidator = _CacheInvalidator(app)
        app.installEventFilter(invalidator)
        app._rps_icon_cache_invalidator = invalidator


@lru_cache(maxsize=256)
def _check_artwork(variant: IconVariant) -> None:
    # QIcon.isNull() alone does not establish renderability or visible geometry.
    image = _render(variant.svg, 24, 24, 1.0, "#ffffff").toImage()
    if not any(image.pixelColor(x, y).alpha() for y in range(24) for x in range(24)):
        raise IconError("Icon SVG renders no visible pixels")


class SemanticIconEngine(QIconEngine):
    def __init__(self, asset: IconAsset, colors: IconColors | None = None):
        super().__init__()
        self.asset = asset
        self.colors = colors

    def clone(self) -> SemanticIconEngine:
        return SemanticIconEngine(self.asset, self.colors)

    def key(self) -> str:
        return "RPS.SemanticIcon"

    def iconName(self) -> str:
        return self.asset.semantic_id

    def isNull(self) -> bool:
        return False

    def actualSize(self, size, mode, state):
        return QSize(size)

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size, mode, state, scale):
        _require_gui_thread()
        if size.isEmpty():
            return QPixmap()
        if not math.isfinite(scale) or scale <= 0:
            raise ValueError("Icon DPR must be positive and finite")
        variant = self.asset.variant_for(min(size.width(), size.height()))
        color = (self.colors or IconColors.secondary()).foreground(mode, state)
        return QPixmap(
            _raster(
                self.asset.semantic_id,
                self.asset.revision,
                variant,
                size.width(),
                size.height(),
                scale,
                color,
            )
        )

    def paint(self, painter, rect, mode, state):
        if rect.isEmpty():
            return
        dpr = painter.device().devicePixelRatioF()
        pixmap = self.scaledPixmap(rect.size(), mode, state, dpr)
        painter.drawPixmap(QRectF(rect), pixmap, QRectF(pixmap.rect()))


def get_icon(
    semantic_id: str,
    *,
    colors: IconColors | None = None,
    registry: IconRegistry | None = None,
    strict: bool | None = None,
) -> QIcon:
    """Resolve a semantic ID, failing loudly in development and tests.

    Frozen builds log asset failures and show a visible crossed-box diagnostic.
    Artwork is validated before Qt enters virtual paint callbacks. No generated
    candidate becomes available until it is added to the reviewed manifest.
    """
    app = _require_gui_thread()
    _install_invalidator(app)
    if strict is None:
        strict = not getattr(sys, "frozen", False)
    try:
        asset = (registry or default_registry()).get(semantic_id)
        for variant in asset.variants:
            _check_artwork(variant)
    except IconError:
        if strict:
            raise
        logger.exception("Cannot render semantic icon %s; showing diagnostic glyph", semantic_id)
        asset = IconAsset(
            "state.asset-error",
            "1",
            "Internal missing-asset diagnostic",
            (IconVariant(24, DIAGNOSTIC_SVG, "diagnostic-v1"),),
        )
    return QIcon(SemanticIconEngine(asset, colors))

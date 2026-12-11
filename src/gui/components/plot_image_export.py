"""Copy or save a result plot as an image, from a context menu on every factory plot.

The image is a render of the plot's *export root*: the nearest ancestor widget marked with
``EXPORT_ROOT_PROPERTY`` (a view sets it on the container that holds the plot and its
external legend), or the plot widget itself when no ancestor is marked.

Rendering, choosing a path (the only step that opens a dialog) and writing the file are
separate functions so they can be tested offscreen.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

import pyqtgraph as pg
from PyQt6.QtCore import QEvent, QObject, QPoint
from PyQt6.QtGui import QColor, QContextMenuEvent, QImage
from PyQt6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QWidget

from gui.design_tokens import PALETTE

# Dynamic property a view sets (to True) on the widget that holds a plot and its legend.
EXPORT_ROOT_PROPERTY = "plotExportRoot"

# Minimum render scale. 2x keeps lines and text sharp when a figure pasted into a document
# is scaled to the page width or printed; a higher screen device pixel ratio wins.
MIN_EXPORT_SCALE = 2.0

# Qt's logical resolution on Windows: one device-independent pixel is 1/96 inch.
_LOGICAL_DPI = 96.0
_METERS_PER_INCH = 0.0254

COPY_ACTION_TEXT = "Copy image"
SAVE_ACTION_TEXT = "Save image as..."

_FALLBACK_FILE_NAME = "Plot"
_UNIT_PATTERN = re.compile(r"\[[^\]]*\]|\([^)]*\)")
_INVALID_FILE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def export_root(plot_widget: QWidget) -> QWidget:
    """Return the nearest ancestor marked as the plot's export root, else the plot itself."""
    widget = plot_widget.parentWidget()
    while widget is not None:
        if widget.property(EXPORT_ROOT_PROPERTY):
            return widget
        widget = widget.parentWidget()
    return plot_widget


def render_plot_image(plot_widget: QWidget) -> QImage:
    """Render the plot's export root, as displayed, into an opaque high-resolution image.

    The image is rendered at ``max(MIN_EXPORT_SCALE, device pixel ratio)`` and carries a
    matching resolution, so a document places it at the on-screen size.
    """
    root = export_root(plot_widget)
    size = root.size()
    if size.isEmpty():
        raise ValueError("The plot has no visible area to render.")

    scale = max(MIN_EXPORT_SCALE, root.devicePixelRatioF())
    image = QImage(
        round(size.width() * scale),
        round(size.height() * scale),
        QImage.Format.Format_RGB32,
    )
    image.setDevicePixelRatio(scale)
    dots_per_meter = round(_LOGICAL_DPI * scale / _METERS_PER_INCH)
    image.setDotsPerMeterX(dots_per_meter)
    image.setDotsPerMeterY(dots_per_meter)
    # Gaps between the plot and an external legend are transparent widgets; paint them
    # with the content background so the legend text stays legible in the image.
    image.fill(QColor(PALETTE["bg_primary"]))
    # QWidget.render explicitly: GraphicsView (the fallback root) overrides render() with
    # QGraphicsView's scene-to-painter signature.
    QWidget.render(root, image)
    return image


def default_file_name(plot_widget: pg.PlotWidget) -> str:
    """Suggest '<left label> vs <bottom label>.png' from the plot's axis labels, units dropped."""
    plot_item = plot_widget.getPlotItem()
    labels = [_clean_label(plot_item.getAxis(name).labelText or "") for name in ("left", "bottom")]
    stem = " vs ".join(label for label in labels if label) or _FALLBACK_FILE_NAME
    return f"{stem}.png"


def _clean_label(label: str) -> str:
    text = _UNIT_PATTERN.sub(" ", label)
    text = _INVALID_FILE_CHARS.sub(" ", text)
    return " ".join(text.split())


def choose_image_path(parent: QWidget, suggested_name: str) -> Optional[Path]:
    """Ask for a PNG path; None when the user cancels."""
    file_path, _ = QFileDialog.getSaveFileName(
        parent, "Save Plot Image", suggested_name, "PNG Image (*.png)"
    )
    if not file_path:
        return None
    path = Path(file_path)
    if path.suffix.lower() != ".png":
        path = path.with_name(path.name + ".png")
    return path


def write_png(image: QImage, path: Path) -> None:
    """Write ``image`` as PNG to ``path``; raise OSError when it cannot be written."""
    if not image.save(str(path), "PNG"):
        raise OSError(f"Could not write the image to {path}.")


def copy_image_to_clipboard(image: QImage) -> None:
    QApplication.clipboard().setImage(image)


class PlotImageMenu(QObject):
    """Context menu with image copy/save actions for one plot widget.

    Installed as an event filter on the plot and its viewport: the viewport receives the
    mouse-triggered context menu event, the plot the keyboard-triggered one.
    """

    def __init__(self, plot_widget: pg.PlotWidget):
        super().__init__(plot_widget)
        self._plot = plot_widget
        plot_widget.installEventFilter(self)
        plot_widget.viewport().installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ContextMenu and isinstance(event, QContextMenuEvent):
            self._exec_menu(self.build_menu(), event.globalPos())
            event.accept()
            return True
        return False

    def build_menu(self) -> QMenu:
        # Parented to the plot so the application stylesheet's QMenu rules apply, as for
        # the tree browser's context menu.
        menu = QMenu(self._plot)
        menu.addAction(COPY_ACTION_TEXT).triggered.connect(self.copy_image)
        menu.addAction(SAVE_ACTION_TEXT).triggered.connect(self.save_image)
        return menu

    def _exec_menu(self, menu: QMenu, global_pos: QPoint) -> None:
        menu.exec(global_pos)
        menu.deleteLater()

    def copy_image(self) -> None:
        try:
            image = render_plot_image(self._plot)
        except ValueError as exc:
            self._report_failure("Copy Image Failed", str(exc))
            return
        copy_image_to_clipboard(image)

    def save_image(self) -> None:
        # Render first, so the dialog closing cannot change what is captured.
        try:
            image = render_plot_image(self._plot)
        except ValueError as exc:
            self._report_failure("Save Image Failed", str(exc))
            return
        path = choose_image_path(self._plot, default_file_name(self._plot))
        if path is None:
            return
        try:
            write_png(image, path)
        except OSError as exc:
            self._report_failure("Save Image Failed", str(exc))

    def _report_failure(self, title: str, message: str) -> None:
        QMessageBox.critical(self._plot, title, message)


def install_plot_image_menu(plot_widget: pg.PlotWidget) -> PlotImageMenu:
    """Give ``plot_widget`` the image copy/save context menu."""
    return PlotImageMenu(plot_widget)

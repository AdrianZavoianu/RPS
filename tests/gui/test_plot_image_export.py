"""Tests for the plot image copy/save context menu (gui.components.plot_image_export)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtGui import QColor, QContextMenuEvent, QImage, QMouseEvent
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox, QVBoxLayout, QWidget

from gui.components import plot_image_export as pie
from gui.components.plot_factory import create_plot_widget
from gui.design_tokens import PALETTE
from gui.maxmin_drifts_widget import MaxMinDriftsWidget
from gui.result_views.comparison_view import ComparisonPlotWidget
from gui.results_plot_widget import ResultsPlotWidget


def _scale(root: QWidget) -> float:
    return max(pie.MIN_EXPORT_SCALE, root.devicePixelRatioF())


def _assert_rendered_size(image: QImage, root: QWidget) -> None:
    scale = _scale(root)
    assert not image.isNull()
    assert image.width() == round(root.width() * scale)
    assert image.height() == round(root.height() * scale)


def _has_foreground(image: QImage, widget: QWidget, root: QWidget) -> bool:
    """True when the area of ``widget`` inside the image holds non-background pixels."""
    scale = _scale(root)
    origin = widget.mapTo(root, QPoint(0, 0))
    background = QColor(PALETTE["bg_primary"]).rgb()
    x0, y0 = round(origin.x() * scale), round(origin.y() * scale)
    x1 = round((origin.x() + widget.width()) * scale)
    y1 = round((origin.y() + widget.height()) * scale)
    for y in range(y0, min(y1, image.height()), 2):
        for x in range(x0, min(x1, image.width()), 2):
            if image.pixel(x, y) != background:
                return True
    return False


def _menu_of(plot) -> pie.PlotImageMenu:
    menu = plot.findChild(pie.PlotImageMenu)
    assert menu is not None
    return menu


@pytest.fixture
def standalone_plot(qt_app):
    plot = create_plot_widget()
    plot.setLabel("bottom", "Drift [%]")
    plot.setLabel("left", "Building Height")
    plot.plot([0.0, 1.0, 2.0], [0.0, 1.0, 2.0], pen="#ff0000")
    plot.resize(320, 240)
    plot.show()
    qt_app.processEvents()
    yield plot
    plot.close()


@pytest.fixture
def no_dialogs(monkeypatch):
    """Fail the test if any message box would open; record the reports instead."""
    reports = []

    def _critical(parent, title, message, *args, **kwargs):
        reports.append((title, message))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "critical", _critical)
    return reports


# ----------------------------------------------------------------------
# Factory and menu
# ----------------------------------------------------------------------


def test_factory_plot_gets_image_menu_and_keeps_pyqtgraph_menu_off(standalone_plot):
    menu = _menu_of(standalone_plot).build_menu()
    assert [a.text() for a in menu.actions()] == [pie.COPY_ACTION_TEXT, pie.SAVE_ACTION_TEXT]
    assert standalone_plot.getPlotItem().getViewBox().menuEnabled() is False


@pytest.mark.parametrize(
    "target, reason",
    [
        ("viewport", QContextMenuEvent.Reason.Mouse),
        ("plot", QContextMenuEvent.Reason.Keyboard),
    ],
)
def test_context_menu_event_opens_image_menu(standalone_plot, monkeypatch, target, reason):
    shown = []
    monkeypatch.setattr(
        pie.PlotImageMenu,
        "_exec_menu",
        lambda self, menu, pos: shown.append([a.text() for a in menu.actions()]),
    )
    receiver = standalone_plot.viewport() if target == "viewport" else standalone_plot
    event = QContextMenuEvent(reason, QPoint(10, 10), receiver.mapToGlobal(QPoint(10, 10)))
    QApplication.sendEvent(receiver, event)

    assert shown == [[pie.COPY_ACTION_TEXT, pie.SAVE_ACTION_TEXT]]
    assert event.isAccepted()


def test_menu_leaves_mouse_clicks_to_the_plot(standalone_plot):
    """Only context menu events are consumed; clicks still reach PyQtGraph's scene."""
    clicks = []
    standalone_plot.scene().sigMouseClicked.connect(lambda ev: clicks.append(ev.button()))
    viewport = standalone_plot.viewport()
    pos = viewport.rect().center().toPointF()
    for event_type in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        event = QMouseEvent(
            event_type,
            pos,
            viewport.mapToGlobal(pos),
            Qt.MouseButton.LeftButton,
            (
                Qt.MouseButton.LeftButton
                if event_type == QEvent.Type.MouseButtonPress
                else Qt.MouseButton.NoButton
            ),
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(viewport, event)

    assert clicks == [Qt.MouseButton.LeftButton]


# ----------------------------------------------------------------------
# Rendering and export roots
# ----------------------------------------------------------------------


def test_unmarked_plot_renders_itself_at_export_scale(standalone_plot):
    assert pie.export_root(standalone_plot) is standalone_plot

    image = pie.render_plot_image(standalone_plot)

    _assert_rendered_size(image, standalone_plot)
    assert image.devicePixelRatio() == _scale(standalone_plot)
    # Resolution matches the scale, so a document places the image at its on-screen size.
    assert image.dotsPerMeterX() == round(96.0 * _scale(standalone_plot) / 0.0254)
    assert _has_foreground(image, standalone_plot, standalone_plot)


def test_nearest_marked_ancestor_is_the_export_root(qt_app):
    outer = QWidget()
    outer.setProperty(pie.EXPORT_ROOT_PROPERTY, True)
    inner = QWidget(outer)
    inner.setProperty(pie.EXPORT_ROOT_PROPERTY, True)
    QVBoxLayout(inner)
    plot = create_plot_widget()
    inner.layout().addWidget(plot)

    assert pie.export_root(plot) is inner


def test_render_of_empty_plot_raises(qt_app):
    plot = create_plot_widget()
    plot.resize(0, 0)
    with pytest.raises(ValueError, match="no visible area"):
        pie.render_plot_image(plot)


def test_results_plot_export_includes_external_legend(qt_app, sample_result_dataset):
    widget = ResultsPlotWidget()
    widget.resize(600, 420)
    widget.show()
    widget.load_dataset(sample_result_dataset)
    qt_app.processEvents()
    container = widget.main_plot
    plot = container._plot_widget

    root = pie.export_root(plot)
    image = pie.render_plot_image(plot)

    assert root is container
    _assert_rendered_size(image, container)
    legend_rows = [w for w in container._legend_rows if w.isVisible()]
    assert legend_rows, "the dataset should produce legend rows"
    assert all(container.isAncestorOf(row) for row in legend_rows)
    assert _has_foreground(image, legend_rows[0], container)
    widget.close()


def test_maxmin_exports_each_direction_with_its_legend(qt_app, sample_maxmin_dataset):
    widget = MaxMinDriftsWidget()
    widget.resize(900, 480)
    widget.show()
    widget.load_dataset(sample_maxmin_dataset)
    qt_app.processEvents()

    for plot, legend_layout in (
        (widget.x_plot, widget.x_legend_layout),
        (widget.y_plot, widget.y_legend_layout),
    ):
        # The plot's direct parent is the direction container that holds plot and legend.
        container = plot.parentWidget()
        assert pie.export_root(plot) is container
        legend_frame = legend_layout.parentWidget()
        assert container.isAncestorOf(legend_frame)
        image = pie.render_plot_image(plot)
        _assert_rendered_size(image, container)
        assert _has_foreground(image, legend_frame, container)
    widget.close()


def test_comparison_plot_export_includes_legend(qt_app):
    widget = ComparisonPlotWidget()
    widget.resize(600, 400)
    widget.show()
    container = widget.plot_container
    widget._add_legend_item(container, "#ff0000", "DES")
    qt_app.processEvents()
    plot = container._plot_widget

    assert pie.export_root(plot) is container
    image = pie.render_plot_image(plot)
    _assert_rendered_size(image, container)
    assert _has_foreground(image, container._legend, container)
    widget.close()


# ----------------------------------------------------------------------
# Copy and save actions
# ----------------------------------------------------------------------


def test_copy_action_puts_rendered_image_on_clipboard(standalone_plot, no_dialogs):
    clipboard = QApplication.clipboard()
    clipboard.clear()

    _menu_of(standalone_plot).build_menu().actions()[0].trigger()

    copied = clipboard.image()
    assert not copied.isNull()
    assert copied.width() == round(standalone_plot.width() * _scale(standalone_plot))
    assert copied.height() == round(standalone_plot.height() * _scale(standalone_plot))
    assert no_dialogs == []


def test_save_action_writes_png_that_loads_back(standalone_plot, monkeypatch, tmp_path, no_dialogs):
    target = tmp_path / "figure.png"
    suggested = []

    def _choose(parent, name):
        suggested.append(name)
        return target

    monkeypatch.setattr(pie, "choose_image_path", _choose)

    _menu_of(standalone_plot).build_menu().actions()[1].trigger()

    assert suggested == ["Building Height vs Drift.png"]
    loaded = QImage(str(target))
    assert not loaded.isNull()
    assert loaded.width() == round(standalone_plot.width() * _scale(standalone_plot))
    assert loaded.height() == round(standalone_plot.height() * _scale(standalone_plot))
    assert no_dialogs == []


def test_save_action_cancelled_writes_nothing(standalone_plot, monkeypatch, tmp_path, no_dialogs):
    monkeypatch.setattr(pie, "choose_image_path", lambda parent, name: None)

    _menu_of(standalone_plot).save_image()

    assert list(tmp_path.iterdir()) == []
    assert no_dialogs == []


def test_write_png_to_unwritable_path_raises(standalone_plot, tmp_path):
    image = pie.render_plot_image(standalone_plot)
    target = tmp_path / "missing-folder" / "figure.png"

    with pytest.raises(OSError, match="Could not write the image"):
        pie.write_png(image, target)
    assert not target.exists()


def test_failed_save_is_reported_to_the_user(standalone_plot, monkeypatch, tmp_path, no_dialogs):
    target = tmp_path / "missing-folder" / "figure.png"
    monkeypatch.setattr(pie, "choose_image_path", lambda parent, name: target)

    _menu_of(standalone_plot).save_image()

    assert len(no_dialogs) == 1
    title, message = no_dialogs[0]
    assert title == "Save Image Failed"
    assert str(target) in message
    assert not target.exists()


def test_failed_copy_is_reported_to_the_user(qt_app, no_dialogs):
    plot = create_plot_widget()
    plot.resize(0, 0)

    _menu_of(plot).copy_image()

    assert no_dialogs == [("Copy Image Failed", "The plot has no visible area to render.")]


# ----------------------------------------------------------------------
# File name and path choice
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "left, bottom, expected",
    [
        ("Building Height", "Drift X [%] (x0.001)", "Building Height vs Drift X.png"),
        ("Soil Pressure (kN/m²)", "Load Case", "Soil Pressure vs Load Case.png"),
        ("", "Wall Shear [kN]", "Wall Shear.png"),
        ("", "", "Plot.png"),
        ("Ratio a/b: c", "", "Ratio a b c.png"),
    ],
)
def test_default_file_name_from_axis_labels(qt_app, left, bottom, expected):
    plot = create_plot_widget()
    plot.setLabel("left", left)
    plot.setLabel("bottom", bottom)

    assert pie.default_file_name(plot) == expected


@pytest.mark.parametrize(
    "returned, expected",
    [
        ("C:/out/fig", Path("C:/out/fig.png")),
        ("C:/out/fig.PNG", Path("C:/out/fig.PNG")),
        ("", None),
    ],
)
def test_choose_image_path_enforces_png_suffix(qt_app, monkeypatch, returned, expected):
    calls = []

    def _dialog(parent, caption, directory, file_filter):
        calls.append((caption, directory, file_filter))
        return returned, file_filter

    monkeypatch.setattr(QFileDialog, "getSaveFileName", _dialog)

    assert pie.choose_image_path(None, "Plot.png") == expected
    assert calls == [("Save Plot Image", "Plot.png", "PNG Image (*.png)")]

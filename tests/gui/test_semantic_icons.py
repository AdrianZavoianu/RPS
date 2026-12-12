"""Icon rendering regressions using real Qt, independent of project databases."""

from concurrent.futures import ThreadPoolExecutor
import json
import math
import shutil
import sys
from xml.etree import ElementTree as ET

import pytest
from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtWidgets import QPushButton, QTreeWidget, QTreeWidgetItem

from config.result_config import RESULT_CONFIGS
from gui.design_tokens import PALETTE
from gui.icons.qt_adapter import IconColors, _raster, clear_icon_cache, get_icon
from gui.icons.registry import IconError, IconRegistry, resource_directory
from gui.icons.result_bindings import RESULT_ICONS, icon_id_for_result
from gui.icons.svg import tint_svg, validate_svg

MIXED_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"
fill="none" stroke="currentColor" stroke-width="2">
<rect x="3" y="3" width="7" height="18" fill="currentColor" stroke="none"/>
<circle cx="17" cy="12" r="4" fill="none"/></svg>"""


def painted_colors(image):
    return {
        image.pixelColor(x, y).name()
        for y in range(image.height())
        for x in range(image.width())
        if image.pixelColor(x, y).alpha() > 200
    }


def assert_foreground(image, expected):
    colors = painted_colors(image)
    assert expected in colors
    target = QColor(expected).getRgb()[:3]
    # Premultiplied ARGB unpremultiplication rounds antialiased edge channels by
    # one level. Keep checking those pixels, as well as an exact interior color.
    for color in colors:
        assert all(abs(a - b) <= 1 for a, b in zip(QColor(color).getRgb()[:3], target))


@pytest.fixture
def asset_root(tmp_path):
    root = tmp_path / "resources"
    (root / "icons").mkdir(parents=True)
    (root / "icons" / "test.svg").write_bytes(MIXED_SVG)
    document = {
        "schema": "rps.icons.v1",
        "icons": [
            {
                "id": "test.mixed",
                "paint": "currentColor",
                "status": "approved",
                "revision": "test-1",
                "provenance": "Isolated regression fixture",
                "variants": {"24": "icons/test.svg"},
            }
        ],
    }
    (root / "icons" / "manifest.json").write_text(json.dumps(document), encoding="utf-8")
    return root


@pytest.fixture
def owned_widgets(qt_app):
    """Destroy these fixtures on Qt's thread before Python collects plot cycles."""
    widgets = []
    yield widgets
    for widget in reversed(widgets):
        widget.close()
        widget.deleteLater()
    qt_app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_tint_preserves_none_and_tints_strokes_and_fills():
    root = ET.fromstring(tint_svg(MIXED_SVG, "#123456"))
    assert root.get("stroke") == "#123456"
    assert root.get("fill") == "none"
    assert root[0].get("fill") == "#123456"
    assert root[0].get("stroke") == "none"
    assert root[1].get("fill") == "none"


@pytest.mark.parametrize(
    "invalid",
    [
        b"<svg",
        MIXED_SVG.replace(b"currentColor", b"red"),
        MIXED_SVG.replace(b"<rect", b'<rect style="fill:red"'),
        MIXED_SVG.replace(b"<rect", b'<rect onclick="evil()"'),
        MIXED_SVG.replace(b"</svg>", b'<image href="outside.png"/></svg>'),
        b'<!DOCTYPE svg [<!ENTITY a "x">]>' + MIXED_SVG,
        MIXED_SVG.replace(b"0 0 24 24", b"0 0 48 48"),
    ],
)
def test_svg_policy_rejects_unsupported_content(invalid):
    with pytest.raises(ValueError):
        validate_svg(invalid)


@pytest.mark.parametrize("size", [16, 18, 20, 24])
@pytest.mark.parametrize("dpr", [1, 1.25, 1.5, 2])
def test_real_qicon_renders_at_requested_dpr(qt_app, asset_root, size, dpr):
    colors = IconColors(*(["#123456"] * 5))
    icon = get_icon("test.mixed", registry=IconRegistry(asset_root), colors=colors)
    pixmap = icon.pixmap(QSize(size, size), dpr)
    assert not pixmap.isNull()
    assert pixmap.width() == math.ceil(size * dpr)
    assert pixmap.height() == math.ceil(size * dpr)
    # Qt may adjust metadata for fractional rounding. Its logical extent must remain correct.
    assert abs(pixmap.deviceIndependentSize().width() - size) < 1
    image = pixmap.toImage()
    assert_foreground(image, "#123456")
    assert image.pixelColor(0, 0).alpha() == 0


@pytest.mark.parametrize(
    "mode,state,expected",
    [
        (QIcon.Mode.Normal, QIcon.State.Off, "#123456"),
        (QIcon.Mode.Active, QIcon.State.Off, "#234567"),
        (QIcon.Mode.Selected, QIcon.State.Off, "#345678"),
        (QIcon.Mode.Disabled, QIcon.State.Off, "#456789"),
        (QIcon.Mode.Normal, QIcon.State.On, "#56789a"),
        (QIcon.Mode.Active, QIcon.State.On, "#56789a"),
        (QIcon.Mode.Selected, QIcon.State.On, "#345678"),
        (QIcon.Mode.Disabled, QIcon.State.On, "#456789"),
    ],
)
def test_modes_and_checked_state(qt_app, asset_root, mode, state, expected):
    colors = IconColors("#123456", "#234567", "#345678", "#456789", "#56789a")
    icon = get_icon("test.mixed", registry=IconRegistry(asset_root), colors=colors)
    assert_foreground(icon.pixmap(QSize(24, 24), 1.0, mode, state).toImage(), expected)


def test_missing_unknown_and_blank_assets_fail(qt_app, asset_root):
    registry = IconRegistry(asset_root)
    with pytest.raises(IconError, match="Unknown"):
        get_icon("missing", registry=registry)
    path = asset_root / "icons" / "test.svg"
    path.write_bytes(MIXED_SVG.replace(b'r="4"', b'r="0"').replace(b'width="7"', b'width="0"'))
    with pytest.raises(IconError, match="visible pixels"):
        get_icon("test.mixed", registry=IconRegistry(asset_root))
    path.unlink()
    with pytest.raises(IconError, match="Cannot load"):
        IconRegistry(asset_root)


def test_production_fallback_is_visible_and_diagnostic(qt_app, caplog):
    icon = get_icon("missing", strict=False)
    assert painted_colors(icon.pixmap(24, 24).toImage())
    assert "missing" in caplog.text and "diagnostic" in caplog.text


def test_registry_rejects_escape_and_duplicate_ids(asset_root):
    path = asset_root / "icons" / "manifest.json"
    document = json.loads(path.read_text())
    document["icons"].append(document["icons"][0].copy())
    path.write_text(json.dumps(document))
    with pytest.raises(IconError, match="Duplicate"):
        IconRegistry(asset_root)
    document["icons"].pop()
    document["icons"][0]["variants"] = {"24": "../outside.svg"}
    path.write_text(json.dumps(document))
    with pytest.raises(IconError, match="escapes"):
        IconRegistry(asset_root)


def test_frozen_resource_resolution(qt_app, tmp_path, monkeypatch):
    shutil.copytree(resource_directory(), tmp_path / "resources")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    registry = IconRegistry()
    for icon_id in registry:
        assert painted_colors(get_icon(icon_id, registry=registry).pixmap(24, 24).toImage())


def test_cache_is_bounded_and_palette_change_refreshes_existing_icon(qt_app, monkeypatch):
    clear_icon_cache()
    icon = get_icon("core.plot")
    first = icon.pixmap(24, 24).toImage()
    icon.pixmap(24, 24)
    assert _raster.cache_info().hits >= 1
    assert _raster.cache_info().maxsize == 256
    monkeypatch.setitem(PALETTE, "text_secondary", "#ab1234")
    qt_app.sendEvent(qt_app, QEvent(QEvent.Type.ApplicationPaletteChange))
    second = icon.pixmap(24, 24).toImage()
    assert_foreground(second, "#ab1234")
    assert painted_colors(first) != painted_colors(second)


def test_worker_thread_cannot_create_qpixmap(qt_app):
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(RuntimeError, match="QApplication thread"):
            pool.submit(get_icon, "core.plot").result()


def test_result_bindings_cover_current_keys_without_changing_semantics():
    assert set(RESULT_ICONS) == set(RESULT_CONFIGS)
    assert icon_id_for_result("NewDrifts_X") is None
    assert icon_id_for_result("JointReactions_Max") == icon_id_for_result("JointReactions_Min")
    families = [
        "Drifts",
        "Displacements",
        "JointDrifts",
        "JointDisplacements",
        "WallShearHinges",
        "WallShears",
        "BraceAxialHinges",
        "BraceAxials",
        "BeamRotations",
        "SoilPressures_Min",
        "JointReactions_Max",
    ]
    assert len({RESULT_ICONS[key] for key in families}) == len(families)


def test_native_checkbox_and_user_role_remain_separate(qt_app, owned_widgets):
    tree = QTreeWidget()
    owned_widgets.append(tree)
    parent = QTreeWidgetItem(tree, ["Report sections"])
    parent.setFlags(
        parent.flags() | Qt.ItemFlag.ItemIsAutoTristate | Qt.ItemFlag.ItemIsUserCheckable
    )
    children = [QTreeWidgetItem(parent, [name]) for name in ("Compression (Max)", "Tension (Min)")]
    for child in children:
        child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        child.setCheckState(0, Qt.CheckState.Unchecked)
        child.setIcon(0, get_icon("core.plot"))
    payload = {"type": "result", "result_set_id": -1, "direction": "X"}
    children[0].setData(0, Qt.ItemDataRole.UserRole, payload)
    children[0].setCheckState(0, Qt.CheckState.Checked)
    assert parent.checkState(0) == Qt.CheckState.PartiallyChecked
    assert children[0].data(0, Qt.ItemDataRole.UserRole) == payload
    tree.show()
    parent.setExpanded(True)
    qt_app.processEvents()
    assert not tree.grab().isNull()
    tree.close()


def test_checkable_button_renders_with_shared_engine(qt_app, owned_widgets):
    button = QPushButton("Plot")
    owned_widgets.append(button)
    button.setIcon(get_icon("core.plot"))
    button.setCheckable(True)
    button.setChecked(True)
    button.show()
    qt_app.processEvents()
    assert not button.grab().isNull()
    button.close()


def test_project_delete_icon_keeps_callback_identity(qt_app, owned_widgets):
    from gui.project_grid_widget import ProjectGridWidget

    opened, deleted = [], []
    grid = ProjectGridWidget(opened.append, deleted.append, opened.append, opened.append)
    owned_widgets.append(grid)
    grid.set_projects([{"name": "◆ Engineer's project", "created_at": None}])
    button = grid.findChild(QPushButton, "cardDeleteAction")
    assert button.accessibleName() == "Delete project"
    assert button.icon().name() == "core.delete"
    button.click()
    assert deleted == ["◆ Engineer's project"]
    assert opened == []
    grid.close()


def test_result_tabs_keep_labels_data_and_small_icon_slots(
    qt_app, owned_widgets, sample_maxmin_dataset
):
    from pandas.testing import assert_frame_equal
    from gui.maxmin_drifts_widget import MaxMinDriftsWidget

    before = sample_maxmin_dataset.data.copy(deep=True)
    widget = MaxMinDriftsWidget()
    owned_widgets.append(widget)
    widget.load_dataset(sample_maxmin_dataset)
    assert widget.tabs.iconSize() == QSize(16, 16)
    assert [widget.tabs.tabText(i) for i in range(2)] == ["Plots", "Tables"]
    assert [widget.tabs.tabIcon(i).name() for i in range(2)] == ["core.plot", "core.table"]
    widget.tabs.setCurrentIndex(1)
    assert widget.tabs.currentWidget() is widget.tables_tab
    assert_frame_equal(sample_maxmin_dataset.data, before)
    widget.close()


def test_rectangular_requests_preserve_square_geometry(qt_app):
    icon = get_icon("core.table")
    image = icon.pixmap(QSize(48, 24), 1.0).toImage()
    assert all(image.pixelColor(x, y).alpha() == 0 for x in range(10) for y in range(24))
    assert painted_colors(image)

"""Semantic icons on real desktop controls, independent of engineering databases."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtWidgets import QMenu, QPushButton, QTreeWidget, QTreeWidgetItem

from gui.icons.qss import qss_icon_url
from gui.icons.registry import IconError, default_registry
from gui.icons.result_bindings import RESULT_ICONS
from gui.icons.tree_binding import apply_tree_icons, icon_id_for_tree_data


@pytest.fixture
def widgets(qt_app):
    owned = []
    yield owned
    for widget in reversed(owned):
        widget.close()
        widget.deleteLater()
    qt_app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def walk(parent):
    for i in range(parent.childCount()):
        child = parent.child(i)
        yield child
        yield from walk(child)


def test_every_configured_result_resolves_to_reviewed_artwork():
    registry = default_registry()
    for semantic_id in RESULT_ICONS.values():
        assert registry.get(semantic_id).variants
    assert icon_id_for_tree_data({"result_type": "FutureQuantity", "category": "Global"}) is None
    for result_type, semantic_id in (
        ("Story Drifts", "result.story-drift"),
        ("Story Forces", "result.story-shear"),
        ("Floor Displacements", "result.floor-displacement"),
    ):
        for node_type in ("pushover_global_result_parent", "pushover_global_result"):
            assert (
                icon_id_for_tree_data({"type": node_type, "result_type": result_type})
                == semantic_id
            )


def test_binding_preserves_names_flags_payloads_and_inclusion(qt_app, widgets):
    tree = QTreeWidget()
    widgets.append(tree)
    for name in ("◆ Same › name", "◆ Same › name", "├ Engineer's result"):
        item = QTreeWidgetItem(tree, [name])
        item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {"type": "result", "result_type": "Drifts", "result_set_id": -1, "direction": "X"},
        )
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(0, Qt.CheckState.PartiallyChecked)

    def contract():
        return [
            (i.text(0), i.data(0, Qt.ItemDataRole.UserRole), i.flags(), i.checkState(0))
            for i in walk(tree.invisibleRootItem())
        ]

    before = contract()
    apply_tree_icons(tree)
    assert contract() == before
    assert {i.icon(0).name() for i in walk(tree.invisibleRootItem())} == {"result.story-drift"}


def test_actual_browser_keeps_result_names_and_reaction_extremes(qt_app, widgets):
    from gui.tree_browser import ResultsTreeBrowser

    browser = ResultsTreeBrowser(999)
    widgets.append(browser)
    name = "◆ Engineer › result"
    result_set = SimpleNamespace(id=71, name=name, analysis_type="NLTHA")
    browser.populate_tree(
        [result_set],
        [],
        available_result_types={71: {"Drifts", "JointReactions_Max", "JointReactions_Min"}},
    )
    nodes = list(walk(browser.tree.invisibleRootItem()))
    assert any(i.text(0) == name for i in nodes)
    assert any(i.icon(0).name() == "analysis.nltha" for i in nodes)
    assert any(i.icon(0).name() == "result.story-drift" for i in nodes)
    for label in ("Compression (Max)", "Tension (Min)"):
        assert any(
            label in i.text(0) and i.icon(0).name() == "result.joint-reaction" for i in nodes
        )


def test_report_mixed_states_and_export_metadata(qt_app, widgets, monkeypatch):
    from gui.reporting.report_checkbox_tree import ReportCheckboxTree

    tree = ReportCheckboxTree()
    widgets.append(tree)
    monkeypatch.setattr(tree, "_get_available_types", lambda *args: {"Drifts": {"X", "Y"}})
    monkeypatch.setattr(tree, "_get_available_element_types", lambda *args: ["BeamRotations"])
    monkeypatch.setattr(
        tree,
        "_get_available_joint_types",
        lambda *args: ["SoilPressures_Min", "VerticalDisplacements_Min"],
    )

    def no_database():
        raise AssertionError("The icon fixture must not open a database")

    tree.populate_from_result_set(71, no_database)
    parent = tree.topLevelItem(0)
    drift = parent.child(0)
    x, y = drift.child(0), drift.child(1)
    original = x.data(0, Qt.ItemDataRole.UserRole)
    x.setCheckState(0, Qt.CheckState.Checked)
    assert y.checkState(0) == Qt.CheckState.Unchecked
    assert drift.checkState(0) == parent.checkState(0) == Qt.CheckState.PartiallyChecked
    assert x.data(0, Qt.ItemDataRole.UserRole) == original
    assert drift.icon(0).name() == x.icon(0).name() == "result.story-drift"
    sections = tree.get_selected_sections(71)
    assert [(s.result_set_id, s.result_type, s.direction, s.title) for s in sections] == [
        (71, "Drifts", "X", "Story Drifts [%] - X Direction")
    ]
    tree.select_all()
    assert len(tree.get_selected_sections(71)) == 5
    assert all(i.checkState(0) == Qt.CheckState.Checked for i in walk(tree.invisibleRootItem()))
    tree.clear_selection()
    assert tree.get_selected_sections(71) == []


def test_playback_rate_controls_never_seek(qt_app, widgets):
    from gui.result_views.time_series_animated_view import TimeSeriesAnimatedView

    view = TimeSeriesAnimatedView()
    widgets.append(view)
    view.time_steps = [0.0, 0.02, 0.04, 0.06]
    view.time_slider.setMaximum(3)
    view.time_slider.setValue(2)
    position = view._current_position
    initial_index = view._speed_index
    view.play_btn.click()
    assert view.is_playing and view.timer.isActive()
    assert (view.play_btn.text(), view.play_btn.icon().name()) == ("Pause", "core.pause")
    for button, offset, icon in (
        (view.slower_btn, -1, "core.rate-slower"),
        (view.faster_btn, 0, "core.rate-faster"),
    ):
        button.click()
        assert view._speed_index == initial_index + offset
        assert view.playback_speed == view.SPEED_LEVELS[view._speed_index][1]
        assert view.timer.interval() == view.playback_speed
        assert view.current_step == 2 and view._current_position == position
        assert button.icon().name() == icon
    view.play_btn.click()
    assert not view.is_playing and not view.timer.isActive()
    assert (view.play_btn.text(), view.play_btn.icon().name()) == ("Play", "core.play")
    for _ in view.SPEED_LEVELS:
        view.slower_btn.click()
    assert view._speed_index == 0 and not view.slower_btn.isEnabled()
    for _ in view.SPEED_LEVELS:
        view.faster_btn.click()
    assert view._speed_index == len(view.SPEED_LEVELS) - 1 and not view.faster_btn.isEnabled()
    view.reset_btn.click()
    assert view.current_step == view._current_position == view.time_slider.value() == 0
    assert view.reset_btn.icon().name() == "core.reset-playback"


def test_qss_marks_share_validated_svg_and_are_not_fixed_bitmaps():
    path = Path(qss_icon_url("state.checkmark", "#123456"))
    assert path.suffix == ".svg"
    assert path.read_bytes().count(b"#123456") > 0
    assert path == Path(qss_icon_url("state.checkmark", "#123456"))
    assert path != Path(qss_icon_url("state.checkmark", "#654321"))
    assert b'fill="none"' in path.read_bytes()
    with pytest.raises(IconError):
        qss_icon_url("missing", "#123456")


def test_frozen_native_mark_failure_is_visible_and_logged(monkeypatch, caplog):
    from gui.icons import qss

    monkeypatch.setattr(qss.sys, "frozen", True, raising=False)
    path = Path(qss_icon_url("missing", "#123456"))
    assert b"M8 8l8 8" in path.read_bytes()
    assert "missing" in caplog.text and "diagnostic" in caplog.text


def test_brand_ico_resolutions_and_missing_mask_diagnostics(qt_app, tmp_path, monkeypatch, caplog):
    from gui import icon_utils

    assert sorted(size.width() for size in icon_utils.get_app_icon().availableSizes()) == [
        16,
        24,
        32,
        48,
        64,
        128,
        256,
    ]
    mask = icon_utils.get_colored_icon_pixmap("RPS_icon", "#123456", 24, dpr=2)
    assert mask.width() == 48 and mask.devicePixelRatio() == 2
    monkeypatch.setattr(icon_utils, "ICONS_DIR", tmp_path)
    with pytest.raises(IconError, match="brand mask"):
        icon_utils.get_colored_icon_pixmap("missing", "#123456")
    monkeypatch.setattr(icon_utils.sys, "frozen", True, raising=False)
    missing = icon_utils.get_colored_icon_pixmap("missing", "#123456").toImage()
    assert all(missing.pixelColor(x, y).alpha() == 0 for y in range(24) for x in range(24))
    assert "Cannot load brand mask" in caplog.text


def test_context_menu_preserves_symbol_prefixed_result_set_names(qt_app, widgets, monkeypatch):
    from gui.tree_browser import ResultsTreeBrowser

    browser = ResultsTreeBrowser(999)
    widgets.append(browser)
    name = "▸ Engineer's result "
    result_set = SimpleNamespace(id=71, name=name, analysis_type="NLTHA")
    browser.populate_tree([result_set], [], available_result_types={71: {"Drifts"}})
    node = next(i for i in walk(browser.tree.invisibleRootItem()) if i.text(0) == name)
    monkeypatch.setattr(browser.tree, "itemAt", lambda point: node)

    def choose_rename(menu, position):
        next(action for action in menu.actions() if action.text().startswith("Rename")).trigger()

    monkeypatch.setattr(QMenu, "exec", choose_rename)
    emitted = []
    browser.result_set_rename_requested.connect(lambda *args: emitted.append(args))
    browser._show_context_menu(QPoint(0, 0))
    assert emitted == [(71, name)]


def test_load_case_checkbox_keeps_selection_and_accessible_name(qt_app, widgets):
    from gui.dialogs.load_case.load_case_selection_dialog import LoadCaseItem

    item = LoadCaseItem("TH ◆ X", ["fixture.xlsx"])
    widgets.append(item)
    emitted = []
    item.toggled.connect(lambda *args: emitted.append(args))
    item.checkbox.click()
    assert not item.is_checked()
    item.set_checked(True)
    assert item.is_checked()
    assert emitted == [("TH ◆ X", False), ("TH ◆ X", True)]
    assert item.checkbox.text() == ""
    assert item.checkbox.accessibleName() == "Include TH ◆ X"


def test_noninteractive_icon_slot_renders_and_has_no_checkbox_behavior(qt_app, widgets):
    from gui.icons.qt_adapter import get_icon
    from gui.icons.widget import IconWidget

    icon = IconWidget(get_icon("state.warning"), accessible_name="Warning")
    widgets.append(icon)
    icon.show()
    qt_app.processEvents()
    assert not icon.grab().isNull()
    assert icon.accessibleName() == "Warning"
    assert icon.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_header_context_toggle_and_settings_remain_independent(qt_app, widgets):
    from gui.project_detail.header import ProjectHeader

    switched, settings = [], []

    def switch(context):
        switched.append(context)
        header.set_context(context)

    def noop():
        pass

    header = ProjectHeader(
        "Fixture project",
        on_switch_context=switch,
        on_load_nltha=noop,
        on_create_comparison=noop,
        on_export_nltha=noop,
        on_load_pushover_curves=noop,
        on_load_pushover_results=noop,
        on_export_pushover=noop,
        on_export_project=noop,
        on_settings=lambda: settings.append(True),
    )
    widgets.append(header)
    assert header.height() == 36
    header.nltha_tab.click()
    assert all(not button.isHidden() for button in header.nltha_buttons)
    header.nltha_tab.click()
    assert all(button.isHidden() for button in header.nltha_buttons)
    assert header.nltha_tab.isChecked() and switched == []
    header.pushover_tab.click()
    assert switched == ["Pushover"] and header.pushover_tab.isChecked()
    assert all(button.isHidden() for button in header.nltha_buttons)
    button = next(b for b in header.findChildren(QPushButton) if b.accessibleName() == "Settings")
    assert button.icon().name() == "core.settings"
    button.click()
    assert settings == [True]

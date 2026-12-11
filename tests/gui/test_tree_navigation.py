"""Keyboard navigation and the filter box of the results tree.

Every route to a view (click, Enter, arrow keys, programmatic selection) must load it exactly
once. Single-shot timers are queued and run on a virtual clock and the debounce timer is
fired directly, so no test waits on wall-clock time. GUI modules are imported inside
functions, after qt_app exists.
"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QLineEdit, QVBoxLayout

from tests.gui.test_tree_contract import scenarios


class _VirtualTimers:
    """Stands in for QTimer.singleShot: callbacks run in due-time order on demand."""

    def __init__(self):
        self.now = 0
        self._queue = []
        self._seq = 0

    def single_shot(self, msec, callback):
        self._seq += 1
        self._queue.append((self.now + msec, self._seq, callback))

    def run(self):
        while self._queue:
            self._queue.sort(key=lambda entry: entry[:2])
            due, _, callback = self._queue.pop(0)
            self.now = due
            callback()


@pytest.fixture
def timers(monkeypatch):
    virtual = _VirtualTimers()
    monkeypatch.setattr(QTimer, "singleShot", staticmethod(virtual.single_shot))
    return virtual


@pytest.fixture
def browser(qt_app, timers):
    from gui.tree_browser import ResultsTreeBrowser

    widget = ResultsTreeBrowser(project_id=1)
    widget.resize(320, 900)
    widget.show()
    QTest.qWaitForWindowExposed(widget)
    widget.emitted = []
    widget.selection_changed.connect(lambda *args: widget.emitted.append(args))
    yield widget
    widget.close()
    widget.deleteLater()


def _populate(browser, timers, scenario="dense_and_sparse_nltha"):
    kwargs = dict(scenarios())[scenario]
    browser.populate_tree(**kwargs)
    timers.run()


def _find(browser, *path):
    """Item at the text path from a top-level item, e.g. ("NLTHA", "DES", "Envelopes")."""
    item = next(
        browser.tree.topLevelItem(i)
        for i in range(browser.tree.topLevelItemCount())
        if browser.tree.topLevelItem(i).text(0) == path[0]
    )
    for text in path[1:]:
        item = next(
            item.child(i) for i in range(item.childCount()) if item.child(i).text(0) == text
        )
    return item


def _drift_x(browser, result_set="DES"):
    return _find(browser, "NLTHA", result_set, "Envelopes", "Global", "Drifts", "X Direction")


def _fire_keyboard_load(browser):
    timer = browser._keyboard_load_timer
    assert timer.isActive(), "no keyboard load is pending"
    timer.stop()
    timer.timeout.emit()


def _select_quietly(browser, item):
    """Make `item` current and loaded, then forget the emissions."""
    browser.tree.setCurrentItem(item)
    browser.on_item_clicked(item, 0)
    browser.emitted.clear()


def test_populating_loads_the_first_view_once(browser, timers):
    _populate(browser, timers)

    assert browser.emitted == [(1, "Envelopes", "Drifts", "X", 0)]
    assert browser.tree.currentItem() is _drift_x(browser)


def test_clicking_a_collapsed_result_set_loads_its_first_view_once(browser, timers):
    _populate(browser, timers)
    browser.emitted.clear()
    sle = _find(browser, "NLTHA", "SLE")
    assert not sle.isExpanded()

    browser.on_item_clicked(sle, 0)
    timers.run()

    assert browser.emitted == [(2, "Envelopes", "Drifts", "X", 0)]
    assert sle.isExpanded()
    assert not _find(browser, "NLTHA", "DES").isExpanded()


def test_a_mouse_click_loads_once_and_schedules_no_keyboard_load(browser, timers):
    _populate(browser, timers)
    browser.emitted.clear()
    target = _find(browser, "NLTHA", "DES", "Envelopes", "Global", "Drifts", "Y Direction")

    rect = browser.tree.visualItemRect(target)
    QTest.mouseClick(browser.tree.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    timers.run()

    assert browser.tree.currentItem() is target
    assert browser.emitted == [(1, "Envelopes", "Drifts", "Y", 0)]
    assert not browser._keyboard_load_timer.isActive()


def test_programmatic_selection_loads_once(browser, timers):
    _populate(browser, timers)
    browser.emitted.clear()

    browser.select_result_set(2)
    timers.run()

    assert browser.emitted == [(2, "Envelopes", "Drifts", "X", 0)]
    assert not browser._keyboard_load_timer.isActive()


def test_moving_the_current_item_in_code_schedules_no_load(browser, timers):
    _populate(browser, timers)
    browser.emitted.clear()

    browser.tree.setCurrentItem(
        _find(browser, "NLTHA", "DES", "Envelopes", "Global", "Drifts", "Y Direction")
    )

    assert not browser._keyboard_load_timer.isActive()
    assert browser.emitted == []


def test_an_arrow_key_loads_the_landed_item_after_the_debounce(browser, timers):
    _populate(browser, timers)
    _select_quietly(browser, _drift_x(browser))

    QTest.keyClick(browser.tree, Qt.Key.Key_Down)

    assert browser.tree.currentItem() is _find(
        browser, "NLTHA", "DES", "Envelopes", "Global", "Drifts", "Y Direction"
    )
    assert browser.emitted == []
    _fire_keyboard_load(browser)
    assert browser.emitted == [(1, "Envelopes", "Drifts", "Y", 0)]


def test_repeated_arrow_keys_load_only_the_final_item(browser, timers):
    _populate(browser, timers)
    _select_quietly(browser, _drift_x(browser))

    for _ in range(2):
        QTest.keyClick(browser.tree, Qt.Key.Key_Down)
    assert browser.emitted == []
    final = browser.tree.currentItem()

    _fire_keyboard_load(browser)
    assert len(browser.emitted) == 1
    assert browser.emitted[0][2] == final.data(0, Qt.ItemDataRole.UserRole)["result_type"]


def test_enter_loads_the_current_item_immediately(browser, timers):
    _populate(browser, timers)
    target = _find(browser, "NLTHA", "DES", "Envelopes", "Global", "Drifts", "Y Direction")
    browser.tree.setCurrentItem(target)
    browser.emitted.clear()

    QTest.keyClick(browser.tree, Qt.Key.Key_Return)

    assert browser.emitted == [(1, "Envelopes", "Drifts", "Y", 0)]
    assert not browser._keyboard_load_timer.isActive()


def test_enter_cancels_a_pending_arrow_load(browser, timers):
    _populate(browser, timers)
    _select_quietly(browser, _drift_x(browser))

    QTest.keyClick(browser.tree, Qt.Key.Key_Down)
    QTest.keyClick(browser.tree, Qt.Key.Key_Enter)

    assert browser.emitted == [(1, "Envelopes", "Drifts", "Y", 0)]
    assert not browser._keyboard_load_timer.isActive()


def test_a_click_cancels_a_pending_arrow_load(browser, timers):
    _populate(browser, timers)
    _select_quietly(browser, _drift_x(browser))
    QTest.keyClick(browser.tree, Qt.Key.Key_Down)
    target = _drift_x(browser)

    rect = browser.tree.visualItemRect(target)
    QTest.mouseClick(browser.tree.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())

    assert browser.emitted == [(1, "Envelopes", "Drifts", "X", 0)]
    assert not browser._keyboard_load_timer.isActive()


def test_activation_by_the_mouse_does_not_load_a_second_time(browser, timers):
    """Double-click (or single-click activation styles) activate after the click loaded."""
    _populate(browser, timers)
    browser.emitted.clear()

    browser.tree.itemActivated.emit(_drift_x(browser), 0)

    assert browser.emitted == []


def test_landing_on_a_collapsed_result_set_opens_it_like_a_click(browser, timers):
    _populate(browser, timers)
    des = _find(browser, "NLTHA", "DES")
    des.setExpanded(False)
    browser.tree.setCurrentItem(des)
    browser.emitted.clear()

    QTest.keyClick(browser.tree, Qt.Key.Key_Down)
    sle = _find(browser, "NLTHA", "SLE")
    assert browser.tree.currentItem() is sle
    _fire_keyboard_load(browser)
    timers.run()

    assert browser.emitted == [(2, "Envelopes", "Drifts", "X", 0)]
    assert sle.isExpanded()
    assert browser.tree.currentItem() is _drift_x(browser, "SLE")


def test_landing_on_an_open_result_set_does_not_pull_the_cursor_back_in(browser, timers):
    _populate(browser, timers)
    # The set's first child; Up moves onto the set's own row
    _select_quietly(browser, _find(browser, "NLTHA", "DES", "Summary"))

    QTest.keyClick(browser.tree, Qt.Key.Key_Up)
    des = _find(browser, "NLTHA", "DES")
    assert browser.tree.currentItem() is des
    _fire_keyboard_load(browser)
    timers.run()

    assert browser.emitted == []
    assert browser.tree.currentItem() is des


def test_landing_on_a_grouping_node_loads_nothing_as_a_click_does(browser, timers):
    _populate(browser, timers)
    group = _find(browser, "NLTHA", "DES", "Envelopes", "Global", "Drifts")
    browser.emitted.clear()
    browser.on_item_clicked(group, 0)
    assert browser.emitted == []
    _select_quietly(browser, _drift_x(browser))

    QTest.keyClick(browser.tree, Qt.Key.Key_Up)
    assert browser.tree.currentItem() is group
    _fire_keyboard_load(browser)

    assert browser.emitted == []


def test_left_and_right_collapse_and_expand_as_qt_does(browser, timers):
    _populate(browser, timers)
    group = _find(browser, "NLTHA", "DES", "Envelopes", "Global", "Drifts")
    _select_quietly(browser, group)
    assert group.isExpanded()

    QTest.keyClick(browser.tree, Qt.Key.Key_Left)
    assert not group.isExpanded()
    assert browser.tree.currentItem() is group
    QTest.keyClick(browser.tree, Qt.Key.Key_Right)
    assert group.isExpanded()
    assert browser.tree.currentItem() is group
    timers.run()

    assert browser.emitted == []
    assert not browser._keyboard_load_timer.isActive()


# ----------------------------------------------------------------------
# Filter box
# ----------------------------------------------------------------------


def _activate(widget):
    widget.activateWindow()
    assert QTest.qWaitForWindowActive(widget)
    QApplication.processEvents()
    assert QApplication.activeWindow() is widget.window()


def _type_filter(browser, text):
    browser.filter_edit.setText(text)


def test_the_filter_keeps_every_result_set_with_a_match_open(browser, timers):
    _populate(browser, timers)
    browser.emitted.clear()

    _type_filter(browser, "y direction")
    timers.run()

    des, sle = _find(browser, "NLTHA", "DES"), _find(browser, "NLTHA", "SLE")
    assert des.isExpanded() and sle.isExpanded()
    assert not _find(
        browser, "NLTHA", "DES", "Envelopes", "Global", "Drifts", "Y Direction"
    ).isHidden()
    assert _drift_x(browser).isHidden()
    assert browser.emitted == []

    # Opening a view while filtering must not collapse the other set's matches.
    browser.on_item_clicked(
        _find(browser, "NLTHA", "SLE", "Envelopes", "Global", "Drifts", "Y Direction"), 0
    )
    timers.run()
    assert des.isExpanded() and sle.isExpanded()


def test_no_matches_replaces_the_tree_with_a_message(browser, timers):
    _populate(browser, timers)

    _type_filter(browser, "zzz")

    assert browser.tree.isHidden()
    assert not browser.no_matches_label.isHidden()
    assert browser.no_matches_label.text() == 'No matches for "zzz"'

    _type_filter(browser, "")

    assert not browser.tree.isHidden()
    assert browser.no_matches_label.isHidden()


def test_clearing_the_filter_restores_expansion_and_keeps_the_selection(browser, timers):
    _populate(browser, timers)
    current = browser.tree.currentItem()
    sle = _find(browser, "NLTHA", "SLE")
    assert current is _drift_x(browser) and not sle.isExpanded()
    browser.emitted.clear()

    _type_filter(browser, "joint")
    assert sle.isExpanded()
    _type_filter(browser, "")
    timers.run()

    assert not sle.isExpanded()
    assert _find(browser, "NLTHA", "DES").isExpanded()
    assert browser.tree.currentItem() is current
    assert browser.emitted == []


def test_the_filter_survives_a_rebuild_and_the_first_load_respects_it(browser, timers):
    _populate(browser, timers)
    _type_filter(browser, "y direction")
    browser.emitted.clear()

    _populate(browser, timers)

    assert browser.filter_edit.text() == "y direction"
    assert _drift_x(browser).isHidden()
    y_drift = _find(browser, "NLTHA", "DES", "Envelopes", "Global", "Drifts", "Y Direction")
    assert not y_drift.isHidden()
    assert browser.tree.currentItem() is y_drift
    assert browser.emitted == [(1, "Envelopes", "Drifts", "Y", 0)]

    _type_filter(browser, "")
    assert not _find(browser, "NLTHA", "SLE").isExpanded()


def test_a_rebuild_with_no_matches_shows_the_message(browser, timers):
    _populate(browser, timers)
    _type_filter(browser, "Push_Mod")
    assert browser.tree.isHidden()

    _populate(browser, timers, "pushover")

    assert not browser.tree.isHidden()
    assert browser.no_matches_label.isHidden()


def test_ctrl_f_focuses_the_filter_and_selects_its_text(browser, timers):
    _populate(browser, timers)
    _activate(browser)
    browser.filter_edit.setText("drift")
    browser.tree.setFocus()

    QTest.keyClick(browser.tree, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)

    assert browser.filter_edit.hasFocus()
    assert browser.filter_edit.selectedText() == "drift"


def test_ctrl_f_in_a_dialog_does_not_reach_the_browser(browser, timers):
    assert browser._find_shortcut.context() == Qt.ShortcutContext.WindowShortcut
    dialog = QDialog(browser)
    field = QLineEdit(dialog)
    QVBoxLayout(dialog).addWidget(field)
    dialog.show()
    try:
        _activate(dialog)
        field.setFocus()

        QTest.keyClick(field, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)

        assert field.hasFocus()
        assert not browser.filter_edit.hasFocus()
    finally:
        dialog.close()


def test_escape_clears_the_filter_and_returns_to_the_tree(browser, timers):
    _populate(browser, timers)
    _activate(browser)
    browser.filter_edit.setFocus()
    QTest.keyClicks(browser.filter_edit, "drifts")
    assert _find(browser, "NLTHA", "DES", "Envelopes", "Global", "Story Forces").isHidden()
    browser.emitted.clear()

    QTest.keyClick(browser.filter_edit, Qt.Key.Key_Escape)

    assert browser.filter_edit.text() == ""
    assert not _find(browser, "NLTHA", "DES", "Envelopes", "Global", "Story Forces").isHidden()
    assert browser.tree.hasFocus()
    assert browser.tree.currentItem() is _drift_x(browser)
    assert not browser._keyboard_load_timer.isActive()
    assert browser.emitted == []


@pytest.mark.parametrize("key", [Qt.Key.Key_Down, Qt.Key.Key_Return])
def test_down_or_enter_in_the_filter_moves_to_the_tree(browser, timers, key):
    _populate(browser, timers)
    _activate(browser)
    browser.filter_edit.setFocus()
    QTest.keyClicks(browser.filter_edit, "drifts")
    browser.emitted.clear()

    QTest.keyClick(browser.filter_edit, key)

    assert browser.tree.hasFocus()
    assert browser.tree.currentItem() is _drift_x(browser)
    assert not browser._keyboard_load_timer.isActive()
    assert browser.emitted == []


def test_moving_to_the_tree_when_the_current_item_is_filtered_out_loads_the_first_match(
    browser, timers
):
    _populate(browser, timers)
    _activate(browser)
    browser.filter_edit.setFocus()
    QTest.keyClicks(browser.filter_edit, "story forces")
    assert _drift_x(browser).isHidden()
    browser.emitted.clear()

    QTest.keyClick(browser.filter_edit, Qt.Key.Key_Down)

    forces_x = _find(browser, "NLTHA", "DES", "Envelopes", "Global", "Story Forces", "X Direction")
    assert browser.tree.hasFocus()
    assert browser.tree.currentItem() is forces_x
    assert browser.emitted == []
    _fire_keyboard_load(browser)
    assert browser.emitted == [(1, "Envelopes", "Forces", "X", 0)]


def test_down_from_the_filter_with_no_matches_keeps_focus_in_the_filter(browser, timers):
    _populate(browser, timers)
    _activate(browser)
    browser.filter_edit.setFocus()
    QTest.keyClicks(browser.filter_edit, "zzz")

    QTest.keyClick(browser.filter_edit, Qt.Key.Key_Down)

    assert browser.filter_edit.hasFocus()

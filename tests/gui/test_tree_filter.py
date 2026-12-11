"""TreeFilter on a plain QTreeWidget: matching, visibility, expansion and restore."""

from __future__ import annotations

import pytest
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem


def _add(parent, text, expanded=False):
    item = QTreeWidgetItem(parent, [text])
    item.setExpanded(expanded)
    return item


@pytest.fixture
def tree(qt_app):
    """Walls (collapsed) > P1 > X/Y Direction, P2 > X Direction; Columns (open) > C1 (open) > Max/Min."""
    widget = QTreeWidget()
    walls = _add(widget, "Walls")
    p1 = _add(walls, "P1", expanded=True)
    _add(p1, "X Direction")
    _add(p1, "Y Direction")
    p2 = _add(walls, "P2")
    _add(p2, "X Direction")
    columns = _add(widget, "Columns", expanded=True)
    c1 = _add(columns, "C1", expanded=True)
    _add(c1, "Max")
    _add(c1, "Min")
    walls.setExpanded(False)
    yield widget
    widget.deleteLater()


def _item(tree, *path):
    item = next(
        tree.topLevelItem(i)
        for i in range(tree.topLevelItemCount())
        if tree.topLevelItem(i).text(0) == path[0]
    )
    for text in path[1:]:
        item = next(
            item.child(i) for i in range(item.childCount()) if item.child(i).text(0) == text
        )
    return item


def _hidden(tree):
    """Paths of hidden items."""
    found = []

    def walk(item, path):
        for i in range(item.childCount()):
            child = item.child(i)
            child_path = path + (child.text(0),)
            if child.isHidden():
                found.append(" / ".join(child_path))
            walk(child, child_path)

    walk(tree.invisibleRootItem(), ())
    return found


def _expansion(tree):
    state = {}

    def walk(item, path):
        for i in range(item.childCount()):
            child = item.child(i)
            child_path = " / ".join(path + (child.text(0),))
            state[child_path] = child.isExpanded()
            walk(child, path + (child.text(0),))

    walk(tree.invisibleRootItem(), ())
    return state


def test_an_own_match_keeps_its_whole_subtree_and_hides_unrelated_items(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    tree_filter = TreeFilter(tree)
    tree_filter.set_text("c1")

    assert tree_filter.active
    assert tree_filter.match_count == 1
    assert _hidden(tree) == [
        "Walls",
        "Walls / P1",
        "Walls / P1 / X Direction",
        "Walls / P1 / Y Direction",
        "Walls / P2",
        "Walls / P2 / X Direction",
    ]


def test_matching_is_a_case_insensitive_substring(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    tree_filter = TreeFilter(tree)
    tree_filter.set_text("  DIREC ")

    assert tree_filter.match_count == 3
    assert _hidden(tree) == ["Columns", "Columns / C1", "Columns / C1 / Max", "Columns / C1 / Min"]


def test_ancestors_of_a_match_stay_visible_and_are_expanded(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    tree_filter = TreeFilter(tree)
    tree_filter.set_text("y dir")

    assert tree_filter.match_count == 1
    assert "Walls" not in _hidden(tree)
    assert "Walls / P1" not in _hidden(tree)
    assert "Walls / P1 / X Direction" in _hidden(tree)
    assert "Walls / P2" in _hidden(tree)
    assert _item(tree, "Walls").isExpanded()
    assert _item(tree, "Walls", "P1").isExpanded()


def test_a_narrower_text_drops_the_expansions_of_a_broader_one(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    tree_filter = TreeFilter(tree)
    tree_filter.set_text("x dir")
    assert _item(tree, "Walls", "P2").isExpanded()

    tree_filter.set_text("p1")

    assert _item(tree, "Walls", "P2").isHidden()
    assert not _item(tree, "Walls", "P2").isExpanded()


def test_no_match_hides_everything_and_counts_zero(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    tree_filter = TreeFilter(tree)
    tree_filter.set_text("beam")

    assert tree_filter.active
    assert tree_filter.match_count == 0
    assert len(_hidden(tree)) == len(_expansion(tree))


def test_blank_text_is_no_filter(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    before = _expansion(tree)
    tree_filter = TreeFilter(tree)
    tree_filter.set_text("   ")

    assert not tree_filter.active
    assert _hidden(tree) == []
    assert _expansion(tree) == before


def test_clearing_restores_the_expansion_and_keeps_the_current_item(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    current = _item(tree, "Columns", "C1", "Max")
    tree.setCurrentItem(current)
    before = _expansion(tree)
    tree_filter = TreeFilter(tree)
    tree_filter.set_text("p")
    tree_filter.set_text("p1")
    assert _expansion(tree) != before

    tree_filter.set_text("")

    assert not tree_filter.active
    assert tree_filter.match_count == 0
    assert _hidden(tree) == []
    assert _expansion(tree) == before
    assert tree.currentItem() is current
    assert current.isSelected()


def test_clearing_reveals_a_current_item_picked_while_filtering(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    tree_filter = TreeFilter(tree)
    tree_filter.set_text("x dir")
    current = _item(tree, "Walls", "P2", "X Direction")
    tree.setCurrentItem(current)

    tree_filter.set_text("")

    assert tree.currentItem() is current
    assert _item(tree, "Walls").isExpanded()
    assert _item(tree, "Walls", "P2").isExpanded()
    assert _item(tree, "Columns").isExpanded()


def test_filter_expansion_emits_no_expansion_signals(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    signals = []
    tree.itemExpanded.connect(lambda item: signals.append(("expanded", item.text(0))))
    tree.itemCollapsed.connect(lambda item: signals.append(("collapsed", item.text(0))))
    tree_filter = TreeFilter(tree)

    tree_filter.set_text("y dir")
    tree_filter.set_text("")

    assert signals == []


def test_reapply_filters_a_repopulated_tree_and_clear_restores_its_own_expansion(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    tree_filter = TreeFilter(tree)
    tree_filter.set_text("p2")
    tree.clear()
    braces = _add(tree, "Braces", expanded=True)
    _add(braces, "P2 brace")
    _add(braces, "D1")
    rebuilt = _expansion(tree)

    tree_filter.reapply()

    assert tree_filter.match_count == 1
    assert _hidden(tree) == ["Braces / D1"]
    tree_filter.set_text("")
    assert _hidden(tree) == []
    assert _expansion(tree) == rebuilt


def test_reapply_without_an_active_filter_changes_nothing(tree):
    from gui.tree_browser.tree_filter import TreeFilter

    before = _expansion(tree)
    tree_filter = TreeFilter(tree)
    tree_filter.reapply()

    assert _hidden(tree) == []
    assert _expansion(tree) == before

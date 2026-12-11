"""Text filter for a QTreeWidget: case-insensitive substring match on column 0."""

from __future__ import annotations

from PyQt6.QtCore import QSignalBlocker
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem


class TreeFilter:
    """Hide the items of a tree whose text does not match a filter text.

    An item stays visible when its own text matches, when an ancestor's text matches (so a
    matching element keeps its whole subtree) or when a descendant's text matches (ancestors
    of a match are expanded so the match can be seen). Clearing the filter restores the
    expansion the tree had before filtering started and leaves the current item current.

    Expansion is changed with the tree's signals blocked: these expansions are the filter's,
    not the user's, and must not run expansion handlers (which select and load views).
    """

    def __init__(self, tree: QTreeWidget):
        self._tree = tree
        self._needle = ""
        # Pre-filter expansion, as (item, expanded) for every item; None while inactive.
        self._saved_expansion: list[tuple[QTreeWidgetItem, bool]] | None = None
        self._match_count = 0

    @property
    def active(self) -> bool:
        return bool(self._needle)

    @property
    def match_count(self) -> int:
        """Items whose own text matches; 0 while the filter is inactive."""
        return self._match_count

    def set_text(self, text: str) -> None:
        """Filter the tree by `text`; blank text clears the filter."""
        needle = text.strip().casefold()
        if needle == self._needle:
            return
        if not needle:
            self._clear()
            return
        if not self._needle:
            self._saved_expansion = self._snapshot()
        self._needle = needle
        self._apply()

    def reapply(self) -> None:
        """Apply the active filter to a repopulated tree.

        The rebuilt tree's own expansion becomes the state that clearing restores.
        """
        if not self._needle:
            return
        self._saved_expansion = self._snapshot()
        self._apply()

    def _snapshot(self) -> list[tuple[QTreeWidgetItem, bool]]:
        return [(item, item.isExpanded()) for item in _iter_items(self._tree.invisibleRootItem())]

    def _apply(self) -> None:
        with QSignalBlocker(self._tree):
            # Start from the pre-filter expansion so a narrower text does not keep the
            # expansions an earlier, broader text made.
            for item, expanded in self._saved_expansion:
                item.setExpanded(expanded)
            root = self._tree.invisibleRootItem()
            self._match_count = sum(
                self._visit(root.child(i), ancestor_matches=False)[1]
                for i in range(root.childCount())
            )

    def _visit(self, item: QTreeWidgetItem, ancestor_matches: bool) -> tuple[bool, int]:
        """Show or hide `item` and its subtree; return (subtree has a match, own-text matches)."""
        own_match = self._needle in item.text(0).casefold()
        descendant_match = False
        matches = int(own_match)
        for i in range(item.childCount()):
            child_has_match, child_matches = self._visit(
                item.child(i), ancestor_matches or own_match
            )
            descendant_match = descendant_match or child_has_match
            matches += child_matches
        item.setHidden(not (ancestor_matches or own_match or descendant_match))
        if descendant_match:
            item.setExpanded(True)
        return own_match or descendant_match, matches

    def _clear(self) -> None:
        saved = self._saved_expansion
        self._needle = ""
        self._saved_expansion = None
        self._match_count = 0
        with QSignalBlocker(self._tree):
            for item, expanded in saved:
                item.setHidden(False)
                item.setExpanded(expanded)
            current = self._tree.currentItem()
            if current is not None:
                ancestor = current.parent()
                while ancestor is not None:
                    ancestor.setExpanded(True)
                    ancestor = ancestor.parent()
        if current is not None:
            self._tree.scrollToItem(current)


def _iter_items(parent: QTreeWidgetItem):
    for i in range(parent.childCount()):
        child = parent.child(i)
        yield child
        yield from _iter_items(child)

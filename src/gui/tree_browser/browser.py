"""Results tree browser - hierarchical navigation for project results.

This is the main browser class that delegates to specialized builder modules
for constructing tree sections.
"""

import logging

from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal, QTimer, QSignalBlocker
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PyQt6.QtGui import QAction, QColor, QKeySequence, QLinearGradient, QPainter, QShortcut

from . import click_handlers
from . import comparison_builders
from . import nltha_builders
from . import pushover_builders
from .tree_filter import TreeFilter
from gui.design_tokens import FormStyles
from gui.icons.qt_adapter import IconColors, get_icon
from gui.icons.tree_binding import apply_tree_icons
from gui.styles import COLORS

logger = logging.getLogger(__name__)

_RESULT_SET_TYPES = ("result_set", "pushover_result_set")

# Arrow-key moves load the landed item after this pause, so holding a key does not load
# every view on the way.
KEYBOARD_LOAD_DELAY_MS = 200


class _KeyboardAwareTree(QTreeWidget):
    """Tree that tells keyboard-driven current-item changes from clicks and code.

    `currentItemChanged` and `itemActivated` are emitted synchronously from `keyPressEvent`,
    so `handling_key_press` is True exactly while a key causes them.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.handling_key_press = False

    def keyPressEvent(self, event):
        self.handling_key_press = True
        try:
            super().keyPressEvent(event)
        finally:
            self.handling_key_press = False


class ResultsTreeBrowser(QWidget):
    """Tree browser for navigating project results."""

    selection_changed = pyqtSignal(
        int, str, str, str, int
    )  # (result_set_id, category, result_type, direction, element_id)
    comparison_selected = pyqtSignal(int, str, str)  # (comparison_set_id, result_type, direction)
    comparison_element_selected = pyqtSignal(
        int, str, int, str
    )  # (comparison_set_id, result_type, element_id, direction)

    # Management signals
    result_set_rename_requested = pyqtSignal(int, str)  # (result_set_id, current_name)
    result_set_delete_requested = pyqtSignal(int, str)  # (result_set_id, name)
    comparison_set_edit_requested = pyqtSignal(int)  # (comparison_set_id)
    comparison_set_rename_requested = pyqtSignal(int, str)  # (comparison_set_id, current_name)
    comparison_set_delete_requested = pyqtSignal(int, str)  # (comparison_set_id, name)
    manage_results_requested = pyqtSignal(int)  # (initial_tab)

    def __init__(self, project_id: int, parent=None):
        super().__init__(parent)
        self.project_id = project_id
        self.elements = []  # Will be populated with project elements
        self.available_result_types = {}
        self.comparison_sets = []
        self.pushover_cases = {}
        self.time_series_load_cases = {}  # Dict[result_set_id, List[str]] of load case names
        self._populating = False
        self.setup_ui()

    def _has_data_for(self, result_set_id: int, result_type: str) -> bool:
        """Whether the result set has data for the type; without availability it has none.

        The tree shows only sections with data (owner decision, plan R13).
        """
        return result_type in self.available_result_types.get(result_set_id, set())

    def _has_time_series_data(self, result_set_id: int) -> bool:
        """Check if time series data exists for a result set."""
        if not self.available_result_types:
            return False  # No data loaded yet

        result_types_for_set = self.available_result_types.get(result_set_id, set())

        # Check for TimeSeriesGlobal marker in result types
        return "TimeSeriesGlobal" in result_types_for_set

    def setup_ui(self):
        """Setup the browser UI."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Browser header with title aligned with content title
        browser_header = QWidget()
        browser_header.setFixedHeight(32)
        browser_header_layout = QHBoxLayout(browser_header)
        browser_header_layout.setContentsMargins(4, 2, 4, 2)
        browser_header_layout.setSpacing(8)

        # Browser title - secondary in hierarchy, with left margin
        self.browser_title = QLabel("Results")
        self.browser_title.setStyleSheet("""
            font-size: 16px;
            font-weight: 600;
            color: #d1d5db;
            padding-left: 8px;
        """)
        browser_header_layout.addWidget(self.browser_title)
        browser_header_layout.addStretch()

        layout.addWidget(browser_header, stretch=0)

        # Filter row: Ctrl+F focuses it; Esc clears it and returns to the tree; Enter or
        # Down moves to the tree.
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter results (Ctrl+F)")
        self.filter_edit.setAccessibleName("Filter results")
        self.filter_edit.setToolTip("Show only items whose name contains this text (Esc clears)")
        self.filter_edit.setClearButtonEnabled(True)
        clear_action = self.filter_edit.findChild(QAction)
        clear_action.setIcon(get_icon("core.close", colors=IconColors.secondary()))
        self.filter_edit.setStyleSheet(FormStyles.line_edit())
        self.filter_edit.textChanged.connect(self._on_filter_text_changed)
        self.filter_edit.returnPressed.connect(self.focus_tree)
        self.filter_edit.installEventFilter(self)
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(4, 4, 4, 0)
        filter_row.addWidget(self.filter_edit)
        layout.addLayout(filter_row)

        self._find_shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self)
        # Window scope: active only while the project window is; dialogs keep Ctrl+F.
        self._find_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._find_shortcut.activated.connect(self.focus_filter)

        # Add spacing after header
        layout.addSpacing(4)

        # Wrap tree in container with fade indicators
        tree_container = QWidget()
        tree_container_layout = QVBoxLayout(tree_container)
        tree_container_layout.setContentsMargins(0, 0, 0, 0)
        tree_container_layout.setSpacing(0)

        # Tree widget
        self.tree = _KeyboardAwareTree()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)  # Separate disclosure and quantity icon slots
        self.tree.setIconSize(QSize(16, 16))
        self.tree.setAnimated(True)
        self.tree.setUniformRowHeights(False)
        self.tree.itemClicked.connect(self.on_item_clicked)
        self.tree.itemActivated.connect(self._on_item_activated)
        self.tree.currentItemChanged.connect(self._on_current_item_changed)
        self.tree.itemExpanded.connect(self._on_item_expanded)
        self._keyboard_load_timer = QTimer(self)
        self._keyboard_load_timer.setSingleShot(True)
        self._keyboard_load_timer.setInterval(KEYBOARD_LOAD_DELAY_MS)
        self._keyboard_load_timer.timeout.connect(self._load_keyboard_current_item)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)

        # Connect scroll events to update fade indicators
        self.tree.verticalScrollBar().valueChanged.connect(self._update_fade_indicators)
        self.tree.verticalScrollBar().rangeChanged.connect(self._update_fade_indicators)

        # Ultra-minimal scrollbar styling - only 2px, very transparent, auto-hide
        self.tree.setStyleSheet("""
            QTreeWidget {
                background-color: transparent;
                border: none;
                outline: none;
                padding: 0px;
                font-size: 14px;
            }
            QTreeWidget QScrollBar:vertical {
                background-color: transparent;
                width: 2px;
                border: none;
                margin: 0px;
            }
            QTreeWidget QScrollBar::handle:vertical {
                background-color: rgba(255, 255, 255, 0.03);
                border-radius: 1px;
                min-height: 20px;
            }
            QTreeWidget QScrollBar::handle:vertical:hover {
                background-color: rgba(255, 255, 255, 0.08);
            }
            QTreeWidget QScrollBar::add-line:vertical, QTreeWidget QScrollBar::sub-line:vertical {
                height: 0px;
            }
            QTreeWidget QScrollBar::add-page:vertical, QTreeWidget QScrollBar::sub-page:vertical {
                background: none;
            }
            QTreeWidget::item {
                padding: 4px 4px;
                border-radius: 2px;
                color: #9ca3af;
                margin: 1px 0px;
                border: none;
                background-color: transparent;
            }
            QTreeWidget::item:hover {
                background-color: rgba(255, 255, 255, 0.03);
                color: #d1d5db;
            }
            QTreeWidget::item:selected {
                background-color: rgba(74, 125, 137, 0.12);
                color: #67e8f9;
                font-weight: 400;
            }
            QTreeWidget::item:selected:hover {
                background-color: rgba(74, 125, 137, 0.18);
            }
            QTreeWidget::branch {
                background-color: transparent;
                border: none;
            }
        """)

        tree_container_layout.addWidget(self.tree)
        self._tree_filter = TreeFilter(self.tree)

        # Replaces the tree while the filter matches nothing (same style as the content
        # area's inline messages).
        self.no_matches_label = QLabel()
        self.no_matches_label.setStyleSheet(
            f"color: {COLORS['muted']}; font-size: 14px; padding: 12px 4px;"
        )
        self.no_matches_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.no_matches_label.setWordWrap(True)
        self.no_matches_label.hide()
        tree_container_layout.addWidget(self.no_matches_label, stretch=1)

        layout.addWidget(tree_container)

        # Fade indicators overlay widget (parented to tree_container to position correctly)
        self.fade_overlay = _FadeIndicatorOverlay(tree_container, self.tree)
        self.fade_overlay.raise_()  # Ensure overlay is on top

        # Update fade indicators after layout and when tree is populated
        QTimer.singleShot(100, self._update_fade_indicators)

    def _update_fade_indicators(self):
        """Update fade indicators based on scroll position."""
        if hasattr(self, "fade_overlay"):
            self.fade_overlay.update_indicators()

    def populate_tree(
        self,
        result_sets,
        stories,
        elements=None,
        available_result_types=None,
        comparison_sets=None,
        pushover_cases=None,
        time_series_load_cases=None,
    ):
        """Populate tree with project structure.

        Args:
            result_sets: ResultSetInfo DTOs (services.data_access)
            stories: StoryInfo DTOs
            elements: ElementInfo DTOs (optional)
            available_result_types: Dict mapping result_set_id to set of available result types (optional)
            comparison_sets: ComparisonSetInfo DTOs (optional)
            pushover_cases: Dict mapping result_set_id to list of PushoverCaseInfo DTOs (optional)
            time_series_load_cases: Dict mapping result_set_id to list of load case names (optional)
        """
        self._keyboard_load_timer.stop()
        self.tree.clear()
        self._explicit_selection = False

        # Update fade indicators after populating
        QTimer.singleShot(50, self._update_fade_indicators)
        self.elements = elements or []
        self.available_result_types = available_result_types or {}
        self.comparison_sets = comparison_sets or []
        self.pushover_cases = pushover_cases or {}
        self.time_series_load_cases = time_series_load_cases or {}

        if not result_sets and not self.comparison_sets:
            # Show empty state at top level
            placeholder = QTreeWidgetItem(self.tree)
            placeholder.setText(0, "No result sets")
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
        else:
            # Builders expand the first result set of each section; expansion handlers must
            # not select a view meanwhile, _auto_select_first_item makes the one initial load.
            self._populating = True
            try:
                # Separate result sets by analysis type
                nltha_sets = [
                    rs for rs in result_sets if getattr(rs, "analysis_type", "NLTHA") == "NLTHA"
                ]
                pushover_sets = [
                    rs for rs in result_sets if getattr(rs, "analysis_type", "NLTHA") == "Pushover"
                ]

                # NLTHA section (top-level, if any NLTHA result sets exist)
                if nltha_sets:
                    nltha_root = QTreeWidgetItem(self.tree)
                    nltha_root.setText(0, "NLTHA")
                    nltha_root.setData(
                        0,
                        Qt.ItemDataRole.UserRole,
                        {"type": "analysis_section", "analysis_type": "NLTHA"},
                    )
                    nltha_root.setExpanded(True)

                    # Only expand first result set, rest collapsed
                    for idx, result_set in enumerate(nltha_sets):
                        is_first = idx == 0
                        # Get the child count before adding to track which item we're adding
                        child_count_before = nltha_root.childCount()
                        nltha_builders.add_result_set(
                            self, nltha_root, result_set, expand_first_path=is_first
                        )
                        # Explicitly collapse non-first result sets
                        if not is_first:
                            result_set_item = nltha_root.child(child_count_before)
                            if result_set_item:
                                result_set_item.setExpanded(False)
                                # Also collapse all children of non-first result sets
                                for i in range(result_set_item.childCount()):
                                    result_set_item.child(i).setExpanded(False)

                    # Add comparison sets under NLTHA (collapsed by default)
                    for comparison_set in self.comparison_sets:
                        comparison_builders.add_comparison_set(
                            nltha_root,
                            comparison_set,
                            self.elements,
                            self.available_result_types,
                        )

                # Pushover section (top-level, if any pushover result sets exist)
                if pushover_sets:
                    pushover_root = QTreeWidgetItem(self.tree)
                    pushover_root.setText(0, "Pushover")
                    pushover_root.setData(
                        0,
                        Qt.ItemDataRole.UserRole,
                        {"type": "analysis_section", "analysis_type": "Pushover"},
                    )
                    # Only expand Pushover if there are no NLTHA sets (Pushover is first/only)
                    pushover_root.setExpanded(not bool(nltha_sets))

                    # Only expand first result set, rest collapsed
                    for idx, result_set in enumerate(pushover_sets):
                        is_first = idx == 0
                        # Get the child count before adding to track which item we're adding
                        child_count_before = pushover_root.childCount()
                        pushover_builders.add_pushover_result_set(
                            self, pushover_root, result_set, expand_first_path=is_first
                        )
                        # Explicitly collapse non-first result sets
                        if not is_first:
                            result_set_item = pushover_root.child(child_count_before)
                            if result_set_item:
                                result_set_item.setExpanded(False)
                                # Also collapse all children of non-first result sets
                                for i in range(result_set_item.childCount()):
                                    result_set_item.child(i).setExpanded(False)
            finally:
                self._populating = False

            apply_tree_icons(self.tree)

            # Auto-select first selectable item after tree is populated
            QTimer.singleShot(100, self._auto_select_first_item)

        # A re-import repopulates the tree; an active filter carries over to the new items.
        self._tree_filter.reapply()
        self._show_filter_state()

    def _auto_select_first_item(self):
        """Automatically expand to first category and select first selectable item."""
        if getattr(self, "_explicit_selection", False):
            return
        # Find first selectable leaf item (result_type with direction)
        first_item = self._find_first_selectable_item(self.tree.invisibleRootItem())

        if first_item:
            # Expand path to item
            parent = first_item.parent()
            while parent:
                parent.setExpanded(True)
                parent = parent.parent()

            # Select and trigger the item
            self.tree.setCurrentItem(first_item)
            self.tree.scrollToItem(first_item)
            self.on_item_clicked(first_item, 0)

    def _find_first_selectable_item(self, parent_item: QTreeWidgetItem) -> QTreeWidgetItem:
        """Recursively find first selectable item (result_type with direction or pushover items).

        Items the filter hides are skipped, with their subtrees.
        """
        for i in range(parent_item.childCount()):
            item = parent_item.child(i)
            if item.isHidden():
                continue
            data = item.data(0, Qt.ItemDataRole.UserRole)

            if data and isinstance(data, dict):
                item_type = data.get("type")
                # Look for selectable leaf nodes
                if item_type in (
                    "result_type",
                    "pushover_curve",
                    "pushover_global_result",
                    "pushover_wall_result",
                    "pushover_quad_rotation_result",
                    "pushover_column_result",
                ):
                    return item

            # Recursively search children
            found = self._find_first_selectable_item(item)
            if found:
                return found

        return None

    def on_item_clicked(self, item: QTreeWidgetItem, column: int):
        """Handle tree item click - delegates to click_handlers module."""
        # Every load route ends here; a pending arrow-key load would repeat this one.
        self._keyboard_load_timer.stop()
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and isinstance(data, dict):
            item_type = data.get("type")
            if item_type in ("result_set", "pushover_result_set"):
                self._collapse_other_result_sets(item)
                if not item.isExpanded():
                    item.setExpanded(True)
                QTimer.singleShot(0, lambda: self._auto_select_first_in_subtree(item))
                return

        result_set_item = self._find_result_set_ancestor(item)
        if result_set_item is not None:
            self._collapse_other_result_sets(result_set_item)
        click_handlers.on_item_clicked(self, item, column)

    def _on_item_activated(self, item: QTreeWidgetItem, column: int) -> None:
        """Enter/Return loads the current item as a click does.

        Mouse activation (double-click, or single-click activation styles) follows a click
        that already loaded the item, so only key-driven activation loads.
        """
        if self.tree.handling_key_press:
            self.on_item_clicked(item, column)

    def _on_current_item_changed(self, current, _previous) -> None:
        """Queue a load of the item a key moved to; clicks and code load it themselves."""
        if self.tree.handling_key_press and current is not None:
            self._keyboard_load_timer.start()

    def _load_keyboard_current_item(self) -> None:
        item = self.tree.currentItem()
        if item is None:
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(data, dict) and data.get("type") in _RESULT_SET_TYPES and item.isExpanded():
            # A click on an open set jumps to its first view; doing that when the user only
            # moves across the set's row would pull the cursor back into it on every pass.
            return
        self.on_item_clicked(item, 0)

    def _on_item_expanded(self, item: QTreeWidgetItem):
        """Handle item expansion - collapse sibling result sets and auto-select first item."""
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data or not isinstance(data, dict):
            return

        item_type = data.get("type")

        # Only auto-collapse for result set level items (NLTHA or Pushover)
        if item_type not in ("result_set", "pushover_result_set"):
            return

        self._collapse_other_result_sets(item)

        if self._populating:
            return
        # Auto-select first selectable item within this result set
        QTimer.singleShot(50, lambda: self._auto_select_first_in_subtree(item))

    def _auto_select_first_in_subtree(self, root_item: QTreeWidgetItem):
        """Find and select the first selectable item within a subtree."""
        # A queued expansion from initial population must not override an exact
        # launch selection (or a later owner selection in another subtree).
        try:
            if not root_item.isExpanded():
                return
            current_item = self.tree.currentItem()
            if getattr(self, "_explicit_selection", False):
                current = self._find_result_set_ancestor(current_item)
                if current is not root_item:
                    return
            # A view inside the set is already selected and loaded (e.g. the click that
            # expanded the set queued a selection of its own): selecting again reloads it.
            if current_item is not None and _is_descendant(current_item, root_item):
                return
        except RuntimeError:
            return  # The tree was rebuilt before this queued callback ran.
        first_item = self._find_first_selectable_item(root_item)

        if first_item:
            # Expand path to item
            parent = first_item.parent()
            while parent and parent != root_item:
                parent.setExpanded(True)
                parent = parent.parent()

            # Select and trigger the item
            self.tree.setCurrentItem(first_item)
            self.tree.scrollToItem(first_item)
            self.on_item_clicked(first_item, 0)

    def select_result_set(self, result_set_id: int) -> None:
        """Select an existing set by database identity, independent of tree order."""
        matches = [
            item
            for item in self._iter_tree_items(self.tree.invisibleRootItem())
            if (data := item.data(0, Qt.ItemDataRole.UserRole))
            and data.get("type") in ("result_set", "pushover_result_set")
            and data.get("id") == result_set_id
        ]
        if len(matches) != 1:
            raise ValueError(f"Expected one visible result set {result_set_id}")
        root = matches[0]
        self._explicit_selection = True
        with QSignalBlocker(self.tree):
            self._collapse_other_result_sets(root)
            item = root
            while item:
                item.setExpanded(True)
                item = item.parent()
            selected = self._find_first_selectable_item(root) or root
            ancestor = selected.parent()
            while ancestor:
                ancestor.setExpanded(True)
                ancestor = ancestor.parent()
            self.tree.setCurrentItem(selected)
        if selected is root:
            self.selection_changed.emit(result_set_id, "", "", "", 0)
        else:
            self.on_item_clicked(selected, 0)
        self.tree.scrollToItem(selected)

    def selected_result_set_id(self) -> int | None:
        item = self._find_result_set_ancestor(self.tree.currentItem())
        if item is None:
            return None
        return item.data(0, Qt.ItemDataRole.UserRole)["id"]

    def _find_result_set_ancestor(self, item: QTreeWidgetItem) -> QTreeWidgetItem | None:
        """Return the result set root item for a given tree item."""
        current = item
        while current is not None:
            data = current.data(0, Qt.ItemDataRole.UserRole)
            if data and isinstance(data, dict):
                item_type = data.get("type")
                if item_type in ("result_set", "pushover_result_set"):
                    return current
            current = current.parent()
        return None

    def _collapse_other_result_sets(self, active_item: QTreeWidgetItem) -> None:
        """Collapse all other result set roots (NLTHA and Pushover)."""
        if self._tree_filter.active:
            return  # The filter keeps every set with a match open, so all matches stay in view.
        for item in self._iter_tree_items(self.tree.invisibleRootItem()):
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if not data or not isinstance(data, dict):
                continue
            if (
                data.get("type") in ("result_set", "pushover_result_set")
                and item is not active_item
            ):
                item.setExpanded(False)

    # ------------------------------------------------------------------
    # Filter
    # ------------------------------------------------------------------

    def focus_filter(self) -> None:
        self.filter_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.filter_edit.selectAll()

    def focus_tree(self) -> None:
        """Move focus from the filter to the tree.

        When the filter hides the current item, the first visible view becomes current and
        loads as after an arrow-key move. With no matches there is no tree to move to.
        """
        if self.tree.isHidden():
            return
        current = self.tree.currentItem()
        if current is None or _is_hidden(current):
            first = self._find_first_selectable_item(self.tree.invisibleRootItem())
            if first is not None:
                self.tree.setCurrentItem(first)
                self.tree.scrollToItem(first)
                self._keyboard_load_timer.start()
        self.tree.setFocus(Qt.FocusReason.OtherFocusReason)

    def eventFilter(self, watched, event):
        if watched is self.filter_edit and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.filter_edit.clear()
                self.focus_tree()
                return True
            if event.key() == Qt.Key.Key_Down:
                self.focus_tree()
                return True
        return super().eventFilter(watched, event)

    def _on_filter_text_changed(self, text: str) -> None:
        self._tree_filter.set_text(text)
        self._show_filter_state()

    def _show_filter_state(self) -> None:
        no_matches = self._tree_filter.active and self._tree_filter.match_count == 0
        if no_matches:
            self.no_matches_label.setText(f'No matches for "{self.filter_edit.text().strip()}"')
        self.no_matches_label.setVisible(no_matches)
        self.tree.setVisible(not no_matches)
        self._update_fade_indicators()

    def _iter_tree_items(self, parent_item: QTreeWidgetItem):
        """Yield all descendant items of a tree node."""
        for i in range(parent_item.childCount()):
            child = parent_item.child(i)
            yield child
            yield from self._iter_tree_items(child)

    def _show_context_menu(self, position):
        """Show context menu for tree items (rename, edit, delete, manage)."""
        from PyQt6.QtWidgets import QMenu

        item = self.tree.itemAt(position)
        if not item:
            menu = QMenu(self)
            manage_action = menu.addAction("Manage Results & Comparisons...")
            manage_action.triggered.connect(lambda: self.manage_results_requested.emit(0))
            menu.exec(self.tree.viewport().mapToGlobal(position))
            return

        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data or not isinstance(data, dict):
            menu = QMenu(self)
            manage_action = menu.addAction("Manage Results & Comparisons...")
            manage_action.triggered.connect(lambda: self.manage_results_requested.emit(0))
            menu.exec(self.tree.viewport().mapToGlobal(position))
            return

        item_type = data.get("type")
        menu = QMenu(self)

        if item_type in ("result_set", "pushover_result_set"):
            rs_id = data.get("id")
            item_text = item.text(0)
            rename_action = menu.addAction(f"Rename '{item_text}'...")
            rename_action.triggered.connect(
                lambda: self.result_set_rename_requested.emit(rs_id, item_text)
            )
            delete_action = menu.addAction(f"Delete '{item_text}'...")
            delete_action.triggered.connect(
                lambda: self.result_set_delete_requested.emit(rs_id, item_text)
            )
            menu.addSeparator()
            manage_action = menu.addAction("Manage Results & Comparisons...")
            manage_action.triggered.connect(lambda: self.manage_results_requested.emit(0))
            menu.exec(self.tree.viewport().mapToGlobal(position))

        elif item_type == "comparison_set":
            cs_id = data.get("comparison_set_id")
            cs_name = data.get("comparison_set_name") or item.text(0)
            edit_action = menu.addAction(f"Edit Comparison Set '{cs_name}'...")
            edit_action.triggered.connect(lambda: self.comparison_set_edit_requested.emit(cs_id))
            rename_action = menu.addAction(f"Rename '{cs_name}'...")
            rename_action.triggered.connect(
                lambda: self.comparison_set_rename_requested.emit(cs_id, cs_name)
            )
            delete_action = menu.addAction(f"Delete '{cs_name}'...")
            delete_action.triggered.connect(
                lambda: self.comparison_set_delete_requested.emit(cs_id, cs_name)
            )
            menu.addSeparator()
            manage_action = menu.addAction("Manage Results & Comparisons...")
            manage_action.triggered.connect(lambda: self.manage_results_requested.emit(1))
            menu.exec(self.tree.viewport().mapToGlobal(position))

        elif item_type == "analysis_section":
            manage_action = menu.addAction("Manage Results & Comparisons...")
            manage_action.triggered.connect(lambda: self.manage_results_requested.emit(0))
            menu.exec(self.tree.viewport().mapToGlobal(position))

        else:
            rs_ancestor = self._find_result_set_ancestor(item)
            if rs_ancestor:
                rs_data = rs_ancestor.data(0, Qt.ItemDataRole.UserRole)
                if rs_data and isinstance(rs_data, dict):
                    rs_id = rs_data.get("id")
                    rs_text = rs_ancestor.text(0)
                    rename_action = menu.addAction(f"Rename Result Set '{rs_text}'...")
                    rename_action.triggered.connect(
                        lambda: self.result_set_rename_requested.emit(rs_id, rs_text)
                    )
                    delete_action = menu.addAction(f"Delete Result Set '{rs_text}'...")
                    delete_action.triggered.connect(
                        lambda: self.result_set_delete_requested.emit(rs_id, rs_text)
                    )
                    menu.addSeparator()
            manage_action = menu.addAction("Manage Results & Comparisons...")
            manage_action.triggered.connect(lambda: self.manage_results_requested.emit(0))
            menu.exec(self.tree.viewport().mapToGlobal(position))


def _is_hidden(item: QTreeWidgetItem) -> bool:
    """Whether the item or one of its ancestors is hidden (by the filter)."""
    while item is not None:
        if item.isHidden():
            return True
        item = item.parent()
    return False


def _is_descendant(item: QTreeWidgetItem, ancestor: QTreeWidgetItem) -> bool:
    parent = item.parent()
    while parent is not None:
        if parent is ancestor:
            return True
        parent = parent.parent()
    return False


class _FadeIndicatorOverlay(QWidget):
    """Overlay widget that shows fade gradients at top/bottom to indicate scrollability."""

    def __init__(self, container: QWidget, tree: QTreeWidget):
        super().__init__(container)
        self.tree = tree
        self.container = container
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._show_top_fade = False
        self._show_bottom_fade = False
        self.hide()  # Hidden by default

    def update_indicators(self):
        """Update fade indicators based on scroll position."""
        scrollbar = self.tree.verticalScrollBar()
        if not scrollbar:
            self._show_top_fade = False
            self._show_bottom_fade = False
            self.hide()
            return

        value = scrollbar.value()
        minimum = scrollbar.minimum()
        maximum = scrollbar.maximum()

        # Show top fade if not at top
        self._show_top_fade = value > minimum
        # Show bottom fade if not at bottom
        self._show_bottom_fade = value < maximum

        # Update geometry to match container
        if self.container:
            self.setGeometry(0, 0, self.container.width(), self.container.height())

        if self._show_top_fade or self._show_bottom_fade:
            self.show()
            self.update()
        else:
            self.hide()

    def paintEvent(self, event):
        """Paint fade gradients at top and/or bottom."""
        if not self._show_top_fade and not self._show_bottom_fade:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        height = self.height()
        fade_height = 16  # Height of fade gradient

        # Top fade
        if self._show_top_fade:
            gradient = QLinearGradient(0, 0, 0, fade_height)
            gradient.setColorAt(0, QColor(10, 12, 16, 200))  # Background color with opacity
            gradient.setColorAt(1, QColor(10, 12, 16, 0))
            painter.fillRect(0, 0, self.width(), fade_height, gradient)

        # Bottom fade
        if self._show_bottom_fade:
            gradient = QLinearGradient(0, height - fade_height, 0, height)
            gradient.setColorAt(0, QColor(10, 12, 16, 0))
            gradient.setColorAt(1, QColor(10, 12, 16, 200))  # Background color with opacity
            painter.fillRect(0, height - fade_height, self.width(), fade_height, gradient)

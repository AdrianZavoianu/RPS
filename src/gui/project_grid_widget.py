"""Reusable project grid widget with responsive card layout."""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gui.icons.qt_adapter import get_icon

SORT_CREATED = "created"
SORT_NAME = "name"
# (label, key) in the order the sort control lists them; the first is the default.
SORT_OPTIONS = (("Newest first", SORT_CREATED), ("Name", SORT_NAME))

# One height for every card kind: room for title, badge row, two text lines, footer, buttons
CARD_HEIGHT = 244

# Card kinds (a row's "kind"; rows without one are projects, or unreadable if they hold an error)
CARD_PROJECT = "project"  # registered and readable: Open and Delete
CARD_UNREADABLE = "unreadable"  # registered, database missing or unreadable: Remove registration
CARD_CANDIDATE = "candidate"  # unregistered folder: Register, or the reason it cannot be


class ProjectGridWidget(QWidget):
    """Displays project summary cards in a responsive grid.

    The grid shows the projects it was given, filtered by a text (case-insensitive
    substring of the name or description) and sorted by creation date (newest first) or
    name. Both happen on the held list; nothing is re-queried.

    Only readable registered projects offer Open and Delete. An unreadable one offers
    Remove registration (by name); an unregistered folder offers Register (by folder slug)
    or shows why it cannot be registered.
    """

    def __init__(
        self,
        on_open: Callable[[str], None],
        on_delete: Callable[[str], None],
        on_register: Callable[[str], None],
        on_remove_registration: Callable[[str], None],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._on_open = on_open
        self._on_delete = on_delete
        self._on_register = on_register
        self._on_remove_registration = on_remove_registration
        self._projects: List[Dict] = []
        self._visible: List[Dict] = []
        self._needle = ""
        self._filter_text = ""
        self._sort_key = SORT_CREATED
        self._current_columns: int = 0

        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 12, 0, 12)  # Top and bottom margins only
        self._grid.setHorizontalSpacing(20)
        self._grid.setVerticalSpacing(20)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.setLayout(self._grid)

    def set_projects(self, projects: List[Dict]) -> None:
        """Replace grid contents with provided projects."""
        self._projects = projects or []
        self._current_columns = 0
        self._render()

    def clear(self) -> None:
        """Clear all project cards."""
        self.set_projects([])

    def set_filter_text(self, text: str) -> None:
        """Show only projects whose name or description contains `text`; blank shows all."""
        needle = text.strip().casefold()
        if needle == self._needle:
            return
        self._needle = needle
        self._filter_text = text.strip()
        self._render()

    def set_sort_key(self, key: str) -> None:
        """Order the cards by `key`, one of the keys in `SORT_OPTIONS`."""
        if key not in {option_key for _, option_key in SORT_OPTIONS}:
            raise ValueError(f"Unknown project sort key: {key!r}")
        if key == self._sort_key:
            return
        self._sort_key = key
        self._render()

    def visible_project_names(self) -> List[str]:
        """Names of the cards on show, in display order."""
        return [project["name"] for project in self._visible]

    def focus_first_card(self) -> bool:
        """Focus the first action of the first card that has one; False when none does."""
        for index in range(len(self._visible)):
            columns = max(self._current_columns, 1)
            item = self._grid.itemAtPosition(index // columns, index % columns)
            button = item.widget().findChild(QPushButton) if item else None
            if button is not None:
                button.setFocus(Qt.FocusReason.OtherFocusReason)
                return True
        return False

    # ------------------------------------------------------------------
    # QWidget overrides
    # ------------------------------------------------------------------

    def resizeEvent(self, event):
        """Re-render cards when available width changes."""
        super().resizeEvent(event)
        if not self._visible:
            return

        new_columns = self._determine_columns(len(self._projects))
        if new_columns != self._current_columns:
            self._render()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _filtered_sorted(self) -> List[Dict]:
        projects = self._projects
        if self._needle:
            projects = [
                project
                for project in projects
                if self._needle in project["name"].casefold()
                or self._needle in (project.get("description") or "").casefold()
            ]
        if self._sort_key == SORT_NAME:
            return sorted(projects, key=lambda project: project["name"].casefold())
        # created_at is nullable in the catalog: undated projects go last, as the catalog
        # query (created_at desc in SQLite) already ordered them.
        dated = [project for project in projects if project.get("created_at") is not None]
        undated = [project for project in projects if project.get("created_at") is None]
        return sorted(dated, key=lambda project: project["created_at"], reverse=True) + undated

    def _render(self) -> None:
        self._clear_layout()
        for col in range(self._grid.columnCount()):
            self._grid.setColumnStretch(col, 0)
        self._visible = self._filtered_sorted()

        if not self._visible:
            if self._projects:
                text = f'No projects match "{self._filter_text}".'
            else:
                text = "No projects imported yet. Use the Home page to import results."
            placeholder = QLabel(text)
            placeholder.setObjectName("pageBodyText")
            placeholder.setWordWrap(True)
            self._grid.addWidget(placeholder, 0, 0)
            self._current_columns = 0
            return

        # Columns follow the whole list, so filtering leaves the card size unchanged.
        columns = self._determine_columns(len(self._projects))
        self._current_columns = columns

        for col in range(columns):
            self._grid.setColumnStretch(col, 1)

        for index, project in enumerate(self._visible):
            row_idx = index // columns
            col_idx = index % columns
            card = self._create_project_card(project)
            self._grid.addWidget(card, row_idx, col_idx)

    def _clear_layout(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.setParent(None)

    def _determine_columns(self, project_count: int) -> int:
        if project_count <= 0:
            return 1

        available_width = self._available_width()
        spacing = self._grid.horizontalSpacing() or 20
        min_card_width = 220
        max_columns = min(5, project_count)

        for columns in range(max_columns, 0, -1):
            required_width = columns * min_card_width + (columns - 1) * spacing
            if available_width >= required_width:
                return columns

        return 1

    def _available_width(self) -> int:
        """Best-effort width of the viewport hosting this grid."""
        viewport = self.parentWidget()
        if viewport and hasattr(viewport, "width"):
            available = viewport.width()
            scroll_area = viewport.parentWidget()
            if scroll_area and hasattr(scroll_area, "verticalScrollBar"):
                scrollbar = scroll_area.verticalScrollBar()
                if scrollbar:
                    available -= scrollbar.sizeHint().width()
        else:
            available = self.width()

        margins = self._grid.contentsMargins()
        available -= margins.left() + margins.right()
        return max(available, 0)

    @staticmethod
    def _card_kind(data: Dict) -> str:
        kind = data.get("kind")
        if kind is None:
            return CARD_UNREADABLE if data.get("error") else CARD_PROJECT
        if kind not in (CARD_PROJECT, CARD_UNREADABLE, CARD_CANDIDATE):
            raise ValueError(f"Unknown project card kind: {kind!r}")
        return kind

    def _create_project_card(self, data: Dict) -> QWidget:
        kind = self._card_kind(data)
        card = QFrame()
        card.setObjectName("projectCard")
        card.setProperty("cardKind", kind)
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card.setMinimumSize(220, CARD_HEIGHT)
        card.setFixedHeight(CARD_HEIGHT)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        title = QLabel(data["name"])
        title.setObjectName("cardTitle")
        layout.addWidget(title)

        if kind == CARD_CANDIDATE:
            badge_row = QHBoxLayout()
            badge = QLabel("Not registered")
            badge.setObjectName("cardBadge")
            badge_row.addWidget(badge)
            folder = QLabel(f"Folder {data['slug']}")
            folder.setObjectName("cardFooterLabel")
            badge_row.addWidget(folder)
            badge_row.addStretch()
            layout.addLayout(badge_row)

        body_text = data.get("description")
        if body_text:
            body = QLabel(body_text)
            body.setObjectName("cardBody")
            body.setWordWrap(True)
            layout.addWidget(body)

        stats_container = QFrame()
        stats_container.setObjectName("cardStatsContainer")
        stats_layout = QVBoxLayout(stats_container)
        stats_layout.setContentsMargins(0, 0, 0, 0)
        stats_layout.setSpacing(8)

        error = data.get("error")
        if error:
            error_label = QLabel(error)
            error_label.setObjectName("cardError")
            error_label.setWordWrap(True)
            error_label.setToolTip(error)
            stats_layout.addWidget(error_label)

        stats = (
            [("Load cases", data.get("load_cases", 0)), ("Stories", data.get("stories", 0))]
            if kind == CARD_PROJECT
            else []
        )
        for label, value in stats:
            row = QHBoxLayout()
            row.setSpacing(8)
            label_widget = QLabel(label)
            label_widget.setObjectName("cardStatLabel")
            value_widget = QLabel(str(value))
            value_widget.setObjectName("cardStatValue")
            row.addWidget(label_widget)
            row.addStretch()
            row.addWidget(value_widget)
            stats_layout.addLayout(row)

        layout.addWidget(stats_container)

        layout.addStretch()

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setObjectName("cardDivider")
        layout.addWidget(divider)

        footer = QHBoxLayout()
        footer.setSpacing(12)

        created_label = QLabel("Created")
        created_label.setObjectName("cardFooterLabel")
        footer.addWidget(created_label)

        created_value = QLabel(data.get("_formatted_created", ""))
        created_value.setObjectName("cardFooterValue")
        footer.addWidget(created_value)

        footer.addStretch()

        layout.addLayout(footer)

        buttons = self._card_actions(kind, data)
        if buttons is not None:
            layout.addLayout(buttons)

        return card

    def _card_actions(self, kind: str, data: Dict) -> Optional[QHBoxLayout]:
        """The card's buttons; None when it has none (a folder that cannot be registered)."""
        button_layout = QHBoxLayout()
        button_layout.setSpacing(8)
        name = data["name"]

        if kind == CARD_CANDIDATE:
            if data.get("error"):
                return None
            register_button = QPushButton("Register")
            register_button.setObjectName("cardPrimaryAction")
            register_button.setToolTip("Add this copied project folder to the project list")
            register_button.clicked.connect(lambda _, slug=data["slug"]: self._on_register(slug))
            button_layout.addWidget(register_button)
            button_layout.addStretch()
            return button_layout

        if kind == CARD_UNREADABLE:
            remove_button = QPushButton("Remove registration")
            remove_button.setObjectName("cardSecondaryAction")
            remove_button.setToolTip(
                "Remove this project from the list; its folder and files are not deleted"
            )
            remove_button.clicked.connect(lambda _, name=name: self._on_remove_registration(name))
            button_layout.addWidget(remove_button)
            button_layout.addStretch()
            return button_layout

        open_button = QPushButton("Open")
        open_button.setObjectName("cardPrimaryAction")
        open_button.clicked.connect(lambda _, name=name: self._on_open(name))
        button_layout.addWidget(open_button)

        button_layout.addStretch()

        delete_button = QPushButton()
        delete_button.setObjectName("cardDeleteAction")
        delete_button.setToolTip("Delete project")
        delete_button.setAccessibleName("Delete project")
        delete_button.setIcon(get_icon("core.delete"))
        delete_button.setIconSize(QSize(18, 18))
        delete_button.setFixedSize(32, 32)
        delete_button.clicked.connect(lambda _, name=name: self._on_delete(name))
        button_layout.addWidget(delete_button)
        return button_layout

"""Project grid cards, and filtering and sorting the cards on show.

A project whose database cannot be read shows the reason instead of zero counts (R5).
"""

from datetime import datetime

import pytest
from PyQt6.QtWidgets import QLabel

from gui.project_grid_widget import SORT_CREATED, SORT_NAME, ProjectGridWidget


def _card_texts(widget, name):
    return [label.text() for label in widget.findChildren(QLabel, name)]


def test_card_shows_counts(qt_app):
    grid = ProjectGridWidget(on_open=lambda _: None, on_delete=lambda _: None)
    grid.set_projects([{"name": "Tower", "load_cases": 3, "stories": 9, "error": None}])

    assert _card_texts(grid, "cardStatValue") == ["3", "9"]
    assert _card_texts(grid, "cardError") == []


def test_card_shows_the_error_instead_of_counts(qt_app):
    grid = ProjectGridWidget(on_open=lambda _: None, on_delete=lambda _: None)
    grid.set_projects([{"name": "Tower", "error": "Cannot read tower.db: file is not a database"}])

    assert _card_texts(grid, "cardStatValue") == []
    assert _card_texts(grid, "cardError") == ["Cannot read tower.db: file is not a database"]


# ---------------------------------------------------------------------------
# Filter and sort
# ---------------------------------------------------------------------------

PROJECTS = [
    {"name": "Tower A", "description": "Hamilton retrofit", "created_at": datetime(2026, 3, 1)},
    {"name": "Boulcott St", "description": None, "created_at": datetime(2026, 5, 1)},
    {"name": "podium", "description": "Tower podium levels", "created_at": datetime(2026, 1, 1)},
    {"name": "Legacy", "description": None, "created_at": None},
]


@pytest.fixture
def grid(qt_app):
    widget = ProjectGridWidget(on_open=lambda _: None, on_delete=lambda _: None)
    widget.resize(1200, 800)
    widget.set_projects(PROJECTS)
    yield widget
    widget.deleteLater()


def _rendered_titles(widget):
    """Card titles in grid reading order (row by row)."""
    layout = widget.layout()
    positions = []
    for index in range(layout.count()):
        row, column, _, _ = layout.getItemPosition(index)
        title = layout.itemAt(index).widget().findChild(QLabel, "cardTitle")
        if title is not None:
            positions.append(((row, column), title.text()))
    return [text for _, text in sorted(positions)]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("tower", ["Tower A", "podium"]),  # name of one, description of the other
        ("HAMILTON", ["Tower A"]),  # description only, case-insensitive
        ("  st ", ["Boulcott St"]),  # surrounding whitespace ignored
        ("", ["Boulcott St", "Tower A", "podium", "Legacy"]),
    ],
)
def test_filter_matches_name_or_description(grid, text, expected):
    grid.set_filter_text(text)

    assert grid.visible_project_names() == expected
    assert _rendered_titles(grid) == expected


def test_no_match_says_so_and_clearing_restores_the_cards(grid):
    grid.set_filter_text("  Zzz ")

    assert grid.visible_project_names() == []
    assert _card_texts(grid, "cardTitle") == []
    assert _card_texts(grid, "pageBodyText") == ['No projects match "Zzz".']
    assert grid.focus_first_card() is False

    grid.set_filter_text("")

    assert len(_card_texts(grid, "cardTitle")) == 4
    assert _card_texts(grid, "pageBodyText") == []


def test_no_projects_at_all_keeps_the_empty_message_while_filtering(qt_app):
    widget = ProjectGridWidget(on_open=lambda _: None, on_delete=lambda _: None)
    widget.set_projects([])
    widget.set_filter_text("tower")

    assert _card_texts(widget, "pageBodyText") == [
        "No projects imported yet. Use the Home page to import results."
    ]
    widget.deleteLater()


@pytest.mark.parametrize(
    "key, expected",
    [
        # Newest first; the undated project last, as the catalog query orders it
        (SORT_CREATED, ["Boulcott St", "Tower A", "podium", "Legacy"]),
        # Case-insensitive: "podium" sorts before "Tower A"
        (SORT_NAME, ["Boulcott St", "Legacy", "podium", "Tower A"]),
    ],
)
def test_sort_orders(grid, key, expected):
    if key == SORT_CREATED:
        grid.set_sort_key(SORT_NAME)  # make the switch back to Created observable
    grid.set_sort_key(key)

    assert grid.visible_project_names() == expected
    assert _rendered_titles(grid) == expected


def test_sort_applies_to_the_filtered_list_and_survives_new_projects(grid):
    grid.set_sort_key(SORT_NAME)
    grid.set_filter_text("tower")
    assert grid.visible_project_names() == ["podium", "Tower A"]

    grid.set_projects(PROJECTS + [{"name": "Annex tower", "description": None, "created_at": None}])

    assert grid.visible_project_names() == ["Annex tower", "podium", "Tower A"]


def test_unknown_sort_key_is_rejected(grid):
    with pytest.raises(ValueError, match="Unknown project sort key"):
        grid.set_sort_key("last_opened")


def test_filtering_keeps_the_column_layout_so_cards_do_not_grow(qt_app):
    from PyQt6.QtWidgets import QFrame, QScrollArea

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    widget = ProjectGridWidget(on_open=lambda _: None, on_delete=lambda _: None)
    scroll.setWidget(widget)
    scroll.resize(1400, 800)
    scroll.show()
    widget.set_projects([{"name": f"P{i}", "created_at": None} for i in range(6)])
    qt_app.processEvents()
    columns = widget._current_columns
    assert columns > 1

    widget.set_filter_text("P1")
    qt_app.processEvents()

    (card,) = widget.findChildren(QFrame, "projectCard")
    assert widget._current_columns == columns
    assert card.width() < widget.width() / 2
    scroll.close()
    scroll.deleteLater()

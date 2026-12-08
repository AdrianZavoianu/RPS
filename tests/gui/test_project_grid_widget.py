"""A project whose database cannot be read shows the reason instead of zero counts (R5)."""

from PyQt6.QtWidgets import QLabel

from gui.project_grid_widget import ProjectGridWidget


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

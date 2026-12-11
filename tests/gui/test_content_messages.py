"""Loaders show "no data" and load failures in the content area, not a hidden status bar (R5).

GUI modules are imported inside the tests, after qt_app exists.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest


@pytest.fixture
def area(qt_app):
    from gui.project_detail.content import build_content_area

    area = build_content_area()
    area.widget.resize(800, 600)
    area.widget.show()
    yield area
    area.widget.close()


def _raising(*args, **kwargs):
    raise RuntimeError("cache unreadable")


def test_a_raising_service_shows_an_error_in_place_of_the_view(area):
    from gui.project_detail.loaders.standard import load_standard_dataset

    window = SimpleNamespace(
        view_controller=SimpleNamespace(get_standard_view=_raising), result_service=None
    )
    area.show_standard()

    load_standard_dataset(window, "Drifts", "X", 1, area)

    assert area.message_label.isVisible()
    assert area.message_label.property("error") is True
    assert "cache unreadable" in area.message_label.text()
    assert not area.standard_view.isVisible()


def test_no_data_is_a_visible_message(area):
    from gui.project_detail.loaders.foundation import load_joint_plot

    window = SimpleNamespace(
        result_service=SimpleNamespace(get_joint_dataset=lambda *a, **k: None),
        controller=SimpleNamespace(get_active_context=lambda: "NLTHA"),
    )
    area.show_soil_pressure()

    load_joint_plot(window, 1, area, "SoilPressures_Min")

    assert area.message_label.isVisible()
    assert area.message_label.property("error") is False
    assert area.message_label.text() == "No soil pressure data available"
    assert not area.soil_pressure_plot_widget.isVisible()


def test_the_next_view_replaces_the_message(area):
    area.show_message("No data", error=False)

    area.show_standard()

    assert not area.message_label.isVisible()
    assert area.standard_view.isVisible()


def test_a_message_keeps_the_story_selector(area):
    area.set_story_options(["L2", "L1"], "L1")

    area.show_message("No joint drifts for L1")

    assert area.story_selector_row.isVisible()


def _comparison_window(area):
    comparison_set = SimpleNamespace(result_set_ids=[1, 2])
    return SimpleNamespace(
        content_area=area,
        content_title=area.content_title,
        data_service=SimpleNamespace(
            get_comparison_set_by_id=lambda _id: comparison_set,
            get_element_by_id=lambda _id: SimpleNamespace(name="P1"),
        ),
        result_service=SimpleNamespace(get_comparison_dataset=lambda **kwargs: None),
    )


@pytest.mark.parametrize("element", [False, True])
def test_comparison_without_data_shows_a_message(area, element):
    from gui.project_detail import event_handlers

    window = _comparison_window(area)
    # A story-scoped joint view was on screen before: its story selector does not apply here
    area.show_soil_pressure()
    area.set_story_options(["L2", "L1"], "L1")

    if element:
        event_handlers.on_comparison_element_selected(window, 5, "WallShears", 1, "V2")
    else:
        event_handlers.on_comparison_selected(window, 5, "Drifts", "X")

    assert area.message_label.isVisible()
    assert area.message_label.property("error") is False
    assert area.message_label.text() == "No comparison data available"
    assert not area.comparison_view.isVisible()
    assert not area.story_selector_row.isVisible()


def test_combined_responses_name_a_failed_type(area):
    from gui.project_detail.loaders.combined import load_combined_responses

    window = SimpleNamespace(result_service=SimpleNamespace(get_maxmin_dataset=_raising))
    area.show_combined_responses()

    load_combined_responses(window, 1, area)

    assert area.message_label.property("error") is True
    assert "Drifts: cache unreadable" in area.message_label.text()

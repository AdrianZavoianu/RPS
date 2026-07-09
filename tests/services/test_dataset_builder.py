"""Tests for services.result_service.dataset_builder.

Not to be confused with tests/processing/test_cache_builder_*.py, which cover
the separate processing.cache_builder module.
"""

from types import SimpleNamespace

import pytest

from services.result_service.dataset_builder import (
    build_element_dataset,
    build_standard_dataset,
)


class FakeStoryProvider:
    def __init__(self, stories):
        self.stories = [
            SimpleNamespace(id=story_id, name=name, sort_order=order)
            for story_id, name, order in stories
        ]
        self.story_index = {s.id: (s.sort_order, s.name) for s in self.stories}

    def ensure_loaded(self):
        pass


THREE_STORIES = ((1, "Base", 0), (2, "L1", 1), (3, "Roof", 2))


def _entry(story_id, sort_order, matrix):
    return SimpleNamespace(
        story_id=story_id, story_sort_order=sort_order, results_matrix=matrix
    )


def test_standard_dataset_orders_stories_top_down():
    provider = FakeStoryProvider(THREE_STORIES)
    entries = [
        _entry(1, 0, {"TH1_X": 0.01}),
        _entry(3, 2, {"TH1_X": 0.03}),
        _entry(2, 1, {"TH1_X": 0.02}),
    ]

    dataset = build_standard_dataset(1, "Drifts", "X", 7, entries, provider)

    assert list(dataset.data["Story"]) == ["Roof", "L1", "Base"]


def test_standard_dataset_applies_multiplier_and_summaries():
    provider = FakeStoryProvider(THREE_STORIES)
    entries = [_entry(1, 0, {"TH1_X": 0.01, "TH2_X": 0.03})]

    dataset = build_standard_dataset(1, "Drifts", "X", 7, entries, provider)

    # Drifts multiplier is 100 (radians of drift ratio shown as %).
    assert dataset.data.loc[0, "TH1"] == pytest.approx(1.0)
    assert dataset.data.loc[0, "TH2"] == pytest.approx(3.0)
    assert dataset.summary_columns == ["Avg", "Max", "Min"]
    assert dataset.data.loc[0, "Avg"] == pytest.approx(2.0)
    assert dataset.data.loc[0, "Max"] == pytest.approx(3.0)
    assert dataset.data.loc[0, "Min"] == pytest.approx(1.0)


def test_pushover_standard_dataset_uses_single_max_summary():
    provider = FakeStoryProvider(THREE_STORIES)
    entries = [_entry(1, 0, {"Push1_X": 0.01, "Push2_X": 0.02})]

    dataset = build_standard_dataset(
        1, "Drifts", "X", 7, entries, provider, is_pushover=True
    )

    assert dataset.summary_columns == ["Max"]
    assert dataset.data.loc[0, "Max"] == pytest.approx(2.0)
    assert "Avg" not in dataset.data.columns
    assert "Min" not in dataset.data.columns


def test_load_case_columns_sorted_lexicographically():
    provider = FakeStoryProvider(THREE_STORIES)
    entries = [_entry(1, 0, {"TH2_X": 0.02, "TH10_X": 0.10, "TH1_X": 0.01})]

    dataset = build_standard_dataset(1, "Drifts", "X", 7, entries, provider)

    assert dataset.load_case_columns == ["TH1", "TH10", "TH2"]
    assert list(dataset.data.columns) == [
        "Story",
        "TH1",
        "TH10",
        "TH2",
        "Avg",
        "Max",
        "Min",
    ]


def test_element_dataset_summaries_only_for_nltha():
    provider = FakeStoryProvider(THREE_STORIES)
    matrix = {"TH1": 0.01, "TH2": 0.03}

    nltha = build_element_dataset(
        1, 11, "Drifts", "X", 7, [_entry(1, 0, matrix)], provider
    )
    pushover = build_element_dataset(
        1, 11, "Drifts", "X", 7, [_entry(1, 0, matrix)], provider, is_pushover=True
    )

    assert nltha.summary_columns == ["Avg", "Max", "Min"]
    assert nltha.data.loc[0, "Avg"] == pytest.approx(2.0)
    assert pushover.summary_columns == []
    assert not any(col in pushover.data.columns for col in ("Avg", "Max", "Min"))
    assert pushover.data.loc[0, "TH2"] == pytest.approx(3.0)


def test_builders_return_none_for_empty_entries():
    provider = FakeStoryProvider(THREE_STORIES)

    assert build_standard_dataset(1, "Drifts", "X", 7, [], provider) is None
    assert build_element_dataset(1, 11, "Drifts", "X", 7, [], provider) is None

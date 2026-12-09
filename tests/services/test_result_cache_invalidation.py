"""Tests for result cache invalidation helpers."""

from services.result_service.providers import ResultCategory
from services.result_service.service import ResultDataService


class _FakeProvider:
    def __init__(self):
        self._cache = {}

    def clear(self):
        self._cache.clear()

    def clear_for_result_set(self, result_set_id: int):
        to_delete = [k for k in self._cache if k[-1] == result_set_id]
        for key in to_delete:
            self._cache.pop(key, None)


def test_invalidate_result_set_clears_targeted_caches():
    # Build service with fake providers to isolate invalidation behavior
    service = ResultDataService(
        project_id=1,
        cache_repo=None,
        story_repo=None,
        load_case_repo=None,
    )

    fake_global = _FakeProvider()
    fake_element = _FakeProvider()
    fake_joint = _FakeProvider()

    fake_global._cache = {("Drifts", "X", 10): "keep", ("Drifts", "X", 1): "drop"}
    fake_element._cache = {(5, "WallShears", "V2", 1): "drop", (6, "WallShears", "V2", 99): "keep"}
    fake_joint._cache = {("SoilPressures_Min", 1): "drop", ("SoilPressures_Min", 99): "keep"}

    service._dataset_providers = {
        ResultCategory.GLOBAL: fake_global,
        ResultCategory.ELEMENT: fake_element,
        ResultCategory.JOINT: fake_joint,
    }

    service._maxmin_cache = {("Drifts", 1): "drop", ("Drifts", 3): "keep"}
    # Real key shapes: (scope, type, direction, element_id, unique_name, set ids, metric) and
    # (scope, type, direction, element_id, set ids). Element 1 is not result set 1.
    pair = ("global", "Drifts", "X", None, None, (1, 2), "Avg")
    other = ("element", "WallShears", "V2", 1, None, (3, 4), "Avg")
    service._comparison_cache = {pair: "drop", other: "keep"}
    service._load_case_comparison_cache = {
        ("global", "Drifts", "X", None, (2, 1)): "drop",
        ("element", "WallShears", "V2", 1, (3, 4)): "keep",
    }
    service._category_cache = {1: "drop", 5: "keep"}

    service.invalidate_result_set(1)

    assert ("Drifts", "X", 1) not in fake_global._cache
    assert ("Drifts", "X", 10) in fake_global._cache

    assert (5, "WallShears", "V2", 1) not in fake_element._cache
    assert (6, "WallShears", "V2", 99) in fake_element._cache

    assert ("SoilPressures_Min", 1) not in fake_joint._cache
    assert ("SoilPressures_Min", 99) in fake_joint._cache

    assert ("Drifts", 1) not in service._maxmin_cache
    assert ("Drifts", 3) in service._maxmin_cache

    assert list(service._comparison_cache) == [other]
    assert list(service._load_case_comparison_cache) == [("element", "WallShears", "V2", 1, (3, 4))]

    assert 1 not in service._category_cache
    assert 5 in service._category_cache

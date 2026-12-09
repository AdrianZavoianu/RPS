"""Tests for the config-driven global cache configuration."""

import importlib

import pytest

from processing.cache_builder_config import GLOBAL_CACHE_CONFIGS, get_cache_config

EXPECTED = {
    "drifts": ("Drifts", "StoryDrift", "drift"),
    "accelerations": ("Accelerations", "StoryAcceleration", "acceleration"),
    "forces": ("Forces", "StoryForce", "force"),
    "displacements": ("Displacements", "StoryDisplacement", "displacement"),
}


def test_configures_exactly_the_four_global_result_types():
    assert set(GLOBAL_CACHE_CONFIGS) == set(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_config_matches_its_model_and_cache_key(name):
    result_type, model_class, value_field = EXPECTED[name]
    config = GLOBAL_CACHE_CONFIGS[name]

    assert config.name == name
    assert config.result_type == result_type
    assert config.model_class == model_class
    assert config.value_field == value_field
    assert config.direction_field == "direction"


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_config_resolves_to_real_model_columns(name):
    """cache_from_config imports the model by name and reads these columns."""
    config = GLOBAL_CACHE_CONFIGS[name]
    model = getattr(importlib.import_module(config.model_module), config.model_class)

    assert hasattr(model, config.value_field)
    assert hasattr(model, config.direction_field)


def test_get_cache_config_returns_named_config():
    assert get_cache_config("drifts") is GLOBAL_CACHE_CONFIGS["drifts"]


def test_get_cache_config_rejects_unknown_name_listing_available():
    with pytest.raises(KeyError) as exc_info:
        get_cache_config("wall_shears_v2")

    message = str(exc_info.value)
    assert "Unknown cache config: wall_shears_v2" in message
    assert "drifts" in message

"""Configuration for the config-driven global caches.

`CacheBuilder.cache_from_config` resolves one of these by name and caches the
story-level result through `_cache_global_result_type`. Element and joint caches
have dedicated builder methods and are not configured here.
"""

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class CacheConfig:
    """How to build the global cache for one story-level result type."""

    name: str
    description: str
    result_type: str  # cache key, e.g. "Drifts"
    model_module: str  # e.g. "database.models"
    model_class: str  # e.g. "StoryDrift"
    value_field: str  # e.g. "drift"
    direction_field: Optional[str] = None  # set when records carry an X/Y direction


GLOBAL_CACHE_CONFIGS: Dict[str, CacheConfig] = {
    "drifts": CacheConfig(
        name="drifts",
        description="Story drift results",
        result_type="Drifts",
        model_module="database.models",
        model_class="StoryDrift",
        value_field="drift",
        direction_field="direction",
    ),
    "accelerations": CacheConfig(
        name="accelerations",
        description="Story acceleration results",
        result_type="Accelerations",
        model_module="database.models",
        model_class="StoryAcceleration",
        value_field="acceleration",
        direction_field="direction",
    ),
    "forces": CacheConfig(
        name="forces",
        description="Story force (base shear) results",
        result_type="Forces",
        model_module="database.models",
        model_class="StoryForce",
        value_field="force",
        direction_field="direction",
    ),
    "displacements": CacheConfig(
        name="displacements",
        description="Story displacement results",
        result_type="Displacements",
        model_module="database.models",
        model_class="StoryDisplacement",
        value_field="displacement",
        direction_field="direction",
    ),
}


def get_cache_config(config_name: str) -> CacheConfig:
    """Return the config named `config_name`; raise KeyError naming the known configs."""
    if config_name not in GLOBAL_CACHE_CONFIGS:
        raise KeyError(
            f"Unknown cache config: {config_name}. "
            f"Available: {list(GLOBAL_CACHE_CONFIGS.keys())}"
        )
    return GLOBAL_CACHE_CONFIGS[config_name]

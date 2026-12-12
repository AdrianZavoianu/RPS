"""Repository package - provides clean interface to database operations.

All repositories are re-exported here for backward compatibility.
"""

from .base import BaseRepository
from .project import ProjectRepository
from .load_case import LoadCaseRepository
from .story import (
    StoryRepository,
    StoryDriftDataRepository,
    StoryAccelerationDataRepository,
    StoryForceDataRepository,
    StoryDisplacementDataRepository,
)
from .result_set import ResultSetRepository, ComparisonSetRepository
from .element import ElementRepository
from .cache import (
    CacheRepository,
    ElementCacheRepository,
    JointCacheRepository,
    AbsoluteMaxMinDriftRepository,
    ResultCategoryRepository,
)
from .pushover import PushoverCaseRepository
from .element_results import ElementResultQueryRepository
from .time_series import TimeSeriesRepository
from .materialization import MaterializationRepository

__all__ = [
    "MaterializationRepository",
    # Base
    "BaseRepository",
    # Project
    "ProjectRepository",
    # Load Case
    "LoadCaseRepository",
    # Story
    "StoryRepository",
    "StoryDriftDataRepository",
    "StoryAccelerationDataRepository",
    "StoryForceDataRepository",
    "StoryDisplacementDataRepository",
    # Result Set
    "ResultSetRepository",
    "ComparisonSetRepository",
    # Element
    "ElementRepository",
    "ElementResultQueryRepository",
    # Cache
    "CacheRepository",
    "ElementCacheRepository",
    "JointCacheRepository",
    "AbsoluteMaxMinDriftRepository",
    "ResultCategoryRepository",
    # Pushover
    "PushoverCaseRepository",
    "TimeSeriesRepository",
]

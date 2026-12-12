"""Database models package.

Re-exports all models from submodules for backward compatibility.
New code can import directly from submodules for better organization.
"""

# Base class
from ..base import Base

# Core models
from .core import Project, LoadCase, Story

# Global results
from .global_results import (
    StoryDrift,
    StoryAcceleration,
    StoryForce,
    StoryDisplacement,
)

# Structural elements
from .structure import Element

# Result sets and categories
from .result_sets import ResultSet, ComparisonSet, ResultCategory

# Element-level results
from .element_results import (
    WallShear,
    WallShearHinge,
    BraceAxialHinge,
    QuadRotation,
    ColumnShear,
    ColumnAxial,
    BraceAxial,
    ColumnRotation,
    BeamRotation,
)

# Joint-level results
from .joint_results import (
    SoilPressure,
    VerticalDisplacement,
    JointDrift,
    JointAcceleration,
    JointDisplacement,
)

# Cache tables
from .cache import (
    GlobalResultsCache,
    AbsoluteMaxMinDrift,
    ElementResultsCache,
    JointResultsCache,
    TimeSeriesGlobalCache,
)

# Pushover models
from .pushover import PushoverCase, PushoverCurvePoint

# Import provenance
from .provenance import ResultMaterialization

__all__ = [
    "ResultMaterialization",
    # Base
    "Base",
    # Core
    "Project",
    "LoadCase",
    "Story",
    # Global results
    "StoryDrift",
    "StoryAcceleration",
    "StoryForce",
    "StoryDisplacement",
    # Structure
    "Element",
    # Result sets
    "ResultSet",
    "ComparisonSet",
    "ResultCategory",
    # Element results
    "WallShear",
    "WallShearHinge",
    "BraceAxialHinge",
    "QuadRotation",
    "ColumnShear",
    "ColumnAxial",
    "BraceAxial",
    "ColumnRotation",
    "BeamRotation",
    # Joint results
    "SoilPressure",
    "VerticalDisplacement",
    "JointDrift",
    "JointAcceleration",
    "JointDisplacement",
    # Cache
    "GlobalResultsCache",
    "AbsoluteMaxMinDrift",
    "ElementResultsCache",
    "JointResultsCache",
    "TimeSeriesGlobalCache",
    # Pushover
    "PushoverCase",
    "PushoverCurvePoint",
]

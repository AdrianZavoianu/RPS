"""Result set summary: the governing value of every result type a result set caches.

The governing value of a result type is the signed value of largest magnitude across every
location and load case of its dataset, reported with the location and load case it occurs
at. Each dataset keeps the sign convention it already carries: global datasets hold absolute
envelopes, element and joint datasets may be signed. No engineering limits are involved.

Ties keep the first value in dataset order (row by row, load cases in column order).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from config.result_config import format_result_type_with_unit, get_config

from .models import ResultDataset

GLOBAL = "global"
ELEMENT = "element"
JOINT = "joint"

GLOBAL_DIRECTIONS = ("X", "Y")


class SummaryError(RuntimeError):
    """A result type's data could not be summarised; the message names the type."""


@dataclass(frozen=True)
class SummaryType:
    """The source of one summary row: a cached result type, and a direction for global types.

    ``label_args`` are the arguments of ``format_result_type_with_unit`` for the row label.
    """

    source: str
    cache_type: str
    direction: Optional[str]
    label_args: Tuple[str, Optional[str]]

    @property
    def label(self) -> str:
        return format_result_type_with_unit(*self.label_args)


@dataclass(frozen=True)
class SummaryRow:
    """Governing value of one result type (and direction or component)."""

    cache_type: str
    direction: Optional[str]
    label: str
    value: float
    load_case: str
    story: Optional[str]
    element: Optional[str]
    joint: Optional[str]
    unique_name: Optional[str]
    # Mean over load cases at the governing location; None for pushover sets
    mean: Optional[float]
    # Load cases with at least one value in the dataset
    load_case_count: int
    decimal_places: int

    @property
    def location(self) -> str:
        joint = self.joint
        if joint is not None and self.unique_name:
            joint = f"{joint} (Unique Name {self.unique_name})"
        return ", ".join(part for part in (self.element, joint, self.story) if part)


@dataclass(frozen=True)
class ResultSetSummary:
    result_set_id: int
    is_pushover: bool
    rows: Tuple[SummaryRow, ...]


def _global(result_type: str) -> List[SummaryType]:
    return [
        SummaryType(GLOBAL, result_type, direction, (result_type, direction))
        for direction in GLOBAL_DIRECTIONS
    ]


def _element(cache_type: str, label_type: str, label_direction: Optional[str] = None):
    return SummaryType(ELEMENT, cache_type, None, (label_type, label_direction))


def _joint(cache_type: str) -> SummaryType:
    return SummaryType(JOINT, cache_type, None, (cache_type, None))


# Row order follows the results tree of each analysis type (nltha_builders, pushover_builders).
NLTHA_ORDER: Tuple[SummaryType, ...] = (
    *_global("Drifts"),
    *_global("Accelerations"),
    *_global("Forces"),
    *_global("Displacements"),
    _element("WallShears_V2", "WallShears", "V2"),
    _element("WallShears_V3", "WallShears", "V3"),
    _element("QuadRotations_Pier", "QuadRotations"),
    _element("WallShearHinges_Displacement", "WallShearHinges_Displacement"),
    _element("ColumnShears_V2", "ColumnShears", "V2"),
    _element("ColumnShears_V3", "ColumnShears", "V3"),
    _element("ColumnAxials_Min", "ColumnAxials", "Min"),
    _element("ColumnAxials_Max", "ColumnAxials", "Max"),
    _element("ColumnRotations_R2", "ColumnRotations", "R2"),
    _element("ColumnRotations_R3", "ColumnRotations", "R3"),
    _element("BraceAxials_Min", "BraceAxials", "Min"),
    _element("BraceAxials_Max", "BraceAxials", "Max"),
    _element("BraceAxialHinges_Displacement", "BraceAxialHinges_Displacement"),
    _element("BeamRotations_R3Plastic", "BeamRotations"),
    _joint("SoilPressures_Min"),
    _joint("VerticalDisplacements_Min"),
    _joint("JointReactions_Max"),
    _joint("JointReactions_Min"),
    _joint("JointDrifts_X"),
    _joint("JointDrifts_Y"),
    _joint("JointAccelerations_X"),
    _joint("JointAccelerations_Y"),
    _joint("JointDisplacements_X"),
    _joint("JointDisplacements_Y"),
)

PUSHOVER_ORDER: Tuple[SummaryType, ...] = (
    *_global("Drifts"),
    *_global("Forces"),
    *_global("Displacements"),
    _element("WallShears_V2", "WallShears", "V2"),
    _element("WallShears_V3", "WallShears", "V3"),
    _element("QuadRotations", "QuadRotations"),
    _element("ColumnShears_V2", "ColumnShears", "V2"),
    _element("ColumnShears_V3", "ColumnShears", "V3"),
    _element("ColumnRotations_R2", "ColumnRotations", "R2"),
    _element("ColumnRotations_R3", "ColumnRotations", "R3"),
    _element("BeamRotations", "BeamRotations"),
    _element("BraceAxials_Min", "BraceAxials", "Min"),
    _element("BraceAxials_Max", "BraceAxials", "Max"),
    _joint("JointDisplacements_Ux"),
    _joint("JointDisplacements_Uy"),
    _joint("JointDisplacements_Uz"),
    _joint("SoilPressures_Min"),
    _joint("VerticalDisplacements_Min"),
    _joint("JointReactions_Max"),
    _joint("JointReactions_Min"),
)

# Every known type once; a set holding a type its own tree does not list (pushover
# accelerations, say) still gets its row, after the types the tree lists.
KNOWN_TYPES: Tuple[SummaryType, ...] = tuple(dict.fromkeys(NLTHA_ORDER + PUSHOVER_ORDER))


def summary_types(
    is_pushover: bool,
    global_types: Iterable[str],
    element_types: Iterable[str],
    joint_types: Iterable[str],
) -> List[SummaryType]:
    """The summary rows to build for the cached types, in tree order.

    A cached type without a summary definition is an error rather than a missing row.
    """
    stored = {
        (source, cache_type)
        for source, types in (
            (GLOBAL, global_types),
            (ELEMENT, element_types),
            (JOINT, joint_types),
        )
        for cache_type in types
    }
    known = {(spec.source, spec.cache_type) for spec in KNOWN_TYPES}
    unknown = sorted(f"{source} '{cache_type}'" for source, cache_type in stored - known)
    if unknown:
        raise SummaryError(f"No summary definition for cached result types: {', '.join(unknown)}")

    order = PUSHOVER_ORDER if is_pushover else NLTHA_ORDER
    ordered = order + tuple(spec for spec in KNOWN_TYPES if spec not in order)
    return [spec for spec in ordered if (spec.source, spec.cache_type) in stored]


def governing_cell(values: np.ndarray) -> Optional[Tuple[int, int]]:
    """(row, column) of the value of largest magnitude, or None when there is no value."""
    if values.size == 0 or np.isnan(values).all():
        return None
    flat_index = int(np.nanargmax(np.abs(values)))
    row, column = np.unravel_index(flat_index, values.shape)
    return int(row), int(column)


def summarize_frame(
    spec: SummaryType,
    frame: pd.DataFrame,
    load_case_columns: Sequence[str],
    location_columns: Dict[str, str],
    decimal_places: int,
    with_mean: bool,
) -> Optional[SummaryRow]:
    """Summarise one dataset frame; None when it holds no value.

    ``location_columns`` maps a ``SummaryRow`` location field (story, element, joint,
    unique_name) to the frame column holding it.
    """
    load_case_columns = list(load_case_columns)
    # Dataset values are numeric (NaN where a location lacks a load case); anything else fails
    values = frame[load_case_columns].to_numpy(dtype=float)
    cell = governing_cell(values)
    if cell is None:
        return None
    row, column = cell

    location = {field: None for field in ("story", "element", "joint", "unique_name")}
    for field, frame_column in location_columns.items():
        text = frame.iloc[row][frame_column]
        location[field] = None if pd.isna(text) else str(text)

    return SummaryRow(
        cache_type=spec.cache_type,
        direction=spec.direction,
        label=spec.label,
        value=float(values[row, column]),
        load_case=str(load_case_columns[column]),
        mean=float(np.nanmean(values[row])) if with_mean else None,
        load_case_count=int((~np.isnan(values)).any(axis=0).sum()),
        decimal_places=decimal_places,
        **location,
    )


def element_frame(
    entries: Sequence[object],
    element_names: Dict[int, str],
    story_names: Dict[int, str],
    multiplier: float,
) -> Tuple[pd.DataFrame, List[str]]:
    """All elements' cache entries of one type as one frame: Element, Story, load cases.

    Values are scaled by the type's display multiplier, as the element dataset does.
    """
    values = pd.DataFrame([entry.results_matrix or {} for entry in entries])
    load_case_columns = sorted(values.columns)
    values = values[load_case_columns].astype(float) * multiplier
    locations = pd.DataFrame(
        {
            "Element": [element_names[entry.element_id] for entry in entries],
            "Story": [story_names[entry.story_id] for entry in entries],
        }
    )
    return pd.concat([locations, values], axis=1), load_case_columns


def _summarize_type(
    spec: SummaryType,
    result_set_id: int,
    is_pushover: bool,
    get_standard_dataset: Callable[..., Optional[ResultDataset]],
    get_joint_dataset: Callable[..., Optional[ResultDataset]],
    get_element_entries: Callable[[str], Sequence[object]],
    element_names: Dict[int, str],
    story_names: Dict[int, str],
) -> Optional[SummaryRow]:
    with_mean = not is_pushover
    if spec.source == ELEMENT:
        entries = get_element_entries(spec.cache_type)
        if not entries:
            return None
        config = get_config(spec.cache_type)
        frame, load_cases = element_frame(entries, element_names, story_names, config.multiplier)
        locations = {"element": "Element", "story": "Story"}
        return summarize_frame(spec, frame, load_cases, locations, config.decimal_places, with_mean)

    if spec.source == GLOBAL:
        dataset = get_standard_dataset(
            spec.cache_type, spec.direction, result_set_id, is_pushover=is_pushover
        )
        locations = {"story": "Story"}
    else:
        dataset = get_joint_dataset(spec.cache_type, result_set_id, is_pushover=is_pushover)
        if dataset is not None and "Label" in dataset.data.columns:
            locations = {"story": "Story", "joint": "Label", "unique_name": "Unique Name"}
        else:
            locations = {"joint": "Shell Object", "unique_name": "Unique Name"}
    if dataset is None:
        return None
    return summarize_frame(
        spec,
        dataset.data,
        dataset.load_case_columns,
        locations,
        dataset.config.decimal_places,
        with_mean,
    )


def build_result_set_summary(
    *,
    result_set_id: int,
    is_pushover: bool,
    global_types: Iterable[str],
    element_types: Iterable[str],
    joint_types: Iterable[str],
    get_standard_dataset: Callable[..., Optional[ResultDataset]],
    get_joint_dataset: Callable[..., Optional[ResultDataset]],
    get_element_entries: Callable[[str], Sequence[object]],
    element_names: Dict[int, str],
    story_names: Dict[int, str],
) -> ResultSetSummary:
    """One row per cached result type (and direction) that holds a value, in tree order.

    A type whose data cannot be read or summarised fails the whole summary with a
    ``SummaryError`` naming it, rather than dropping its row.
    """
    rows: List[SummaryRow] = []
    for spec in summary_types(is_pushover, global_types, element_types, joint_types):
        try:
            row = _summarize_type(
                spec,
                result_set_id,
                is_pushover,
                get_standard_dataset,
                get_joint_dataset,
                get_element_entries,
                element_names,
                story_names,
            )
        except Exception as exc:
            raise SummaryError(f"Could not summarise {spec.label}: {exc}") from exc
        if row is not None:
            rows.append(row)
    return ResultSetSummary(result_set_id=result_set_id, is_pushover=is_pushover, rows=tuple(rows))

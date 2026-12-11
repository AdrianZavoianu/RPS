"""Comparison builder for multi-result-set comparisons."""

from __future__ import annotations

import logging
from typing import Callable, Dict, List, Optional

import pandas as pd

from config.result_config import ResultTypeConfig
from database.repositories import ResultSetRepository

from .models import (
    ComparisonDataset,
    ComparisonSeries,
    LoadCaseComparisonDataset,
    LoadCaseComparisonPanel,
    ResultDatasetMeta,
)
from config.result_config import format_result_type_with_unit

logger = logging.getLogger(__name__)


class _NoData(Exception):
    """A result set that has nothing to compare: its series shows the warning, the dataset the message."""

    def __init__(self, series_warning: str, message: str):
        super().__init__(message)
        self.series_warning = series_warning
        self.message = message


def _compare(
    *,
    result_type: str,
    direction: Optional[str],
    result_set_ids: List[int],
    metric: str,
    config: ResultTypeConfig,
    key_column: str,
    display_name: str,
    result_set_repo: ResultSetRepository,
    load_values: Callable[[int, str], Dict[str, float]],
) -> ComparisonDataset:
    """Compare one value per row key (story or load case) across result sets.

    ``load_values(result_set_id, result_set_name)`` returns the set's values by key or raises
    ``_NoData``. Any other error marks that set as failed and is logged; the others still compare.
    Rows follow first appearance across the sets; the ratio column is last / first set with data.
    """
    series_list: List[ComparisonSeries] = []
    warnings: List[str] = []
    keys: List[str] = []

    for result_set_id in result_set_ids:
        result_set = result_set_repo.get_by_id(result_set_id)
        if not result_set:
            warnings.append(f"Result set ID {result_set_id} not found")
            continue
        name = result_set.name

        try:
            values = load_values(result_set_id, name)
        except _NoData as missing:
            values, warning = None, missing.series_warning
            warnings.append(missing.message)
        except Exception as e:
            logger.exception("Comparison: loading %s for %s failed", result_type, name)
            values, warning = None, f"Error loading data: {str(e)}"
            warnings.append(f"{name}: Error loading data - {str(e)}")
        else:
            warning = None
            for key in values:
                if key not in keys:
                    keys.append(key)

        series_list.append(
            ComparisonSeries(
                result_set_id=result_set_id,
                result_set_name=name,
                values=values or {},
                has_data=values is not None,
                warning=warning,
            )
        )

    if not keys:
        df = pd.DataFrame(columns=[key_column])
    else:
        df = pd.DataFrame(
            [
                {
                    key_column: key,
                    **{f"{s.result_set_name}_{metric}": s.values.get(key) for s in series_list},
                }
                for key in keys
            ]
        )
        with_data = [s for s in series_list if s.has_data]
        if len(with_data) >= 2:
            first, last = with_data[0], with_data[-1]
            df[f"{last.result_set_name}/{first.result_set_name}"] = (
                df[f"{last.result_set_name}_{metric}"] / df[f"{first.result_set_name}_{metric}"]
            )

    return ComparisonDataset(
        result_type=result_type,
        direction=direction,
        metric=metric,
        config=config,
        series=series_list,
        data=df,
        meta=ResultDatasetMeta(
            result_type=result_type,
            direction=direction,
            result_set_id=result_set_ids[0] if result_set_ids else 0,
            display_name=display_name,
        ),
        warnings=warnings,
    )


def _metric_by_story(dataset, metric: str, metric_message: str) -> Dict[str, float]:
    """A story dataset's summary column as {story: value}, skipping blanks."""
    if metric not in dataset.summary_columns:
        raise _NoData(f"Metric '{metric}' not available", metric_message)
    values: Dict[str, float] = {}
    for _, row in dataset.data.iterrows():
        value = row.get(metric)
        if pd.notna(value):
            values[row["Story"]] = float(value)
    return values


def build_global_comparison(
    result_type: str,
    direction: Optional[str],
    result_set_ids: List[int],
    metric: str,
    config: ResultTypeConfig,
    get_dataset_func,  # Callable: get_standard_dataset(result_type, direction, result_set_id)
    result_set_repo: ResultSetRepository,
) -> ComparisonDataset:
    """Compare a global result's per-story ``metric`` (Avg/Max/Min) across result sets."""

    def load_values(result_set_id: int, name: str) -> Dict[str, float]:
        dataset = get_dataset_func(result_type, direction, result_set_id)
        if not dataset:
            raise _NoData(
                f"No data for {result_type}" + (f"_{direction}" if direction else ""),
                f"{name} has no data for {result_type}" + (f" {direction}" if direction else ""),
            )
        return _metric_by_story(
            dataset, metric, f"{name}: Metric '{metric}' not available for {result_type}"
        )

    return _compare(
        result_type=result_type,
        direction=direction,
        result_set_ids=result_set_ids,
        metric=metric,
        config=config,
        key_column="Story",
        display_name=f"Comparison: {format_result_type_with_unit(result_type, direction)}",
        result_set_repo=result_set_repo,
        load_values=load_values,
    )


def build_element_comparison(
    result_type: str,
    direction: Optional[str],
    element_id: int,
    result_set_ids: List[int],
    metric: str,
    config: ResultTypeConfig,
    get_dataset_func,  # Callable: get_element_dataset(element_id, result_type, direction, result_set_id)
    result_set_repo: ResultSetRepository,
) -> ComparisonDataset:
    """Compare one element's per-story ``metric`` (Avg/Max/Min) across result sets."""

    def load_values(result_set_id: int, name: str) -> Dict[str, float]:
        dataset = get_dataset_func(element_id, result_type, direction, result_set_id)
        if not dataset:
            raise _NoData("No data for element", f"{name} has no data for this element")
        return _metric_by_story(dataset, metric, f"{name}: Metric '{metric}' not available")

    unit_name = format_result_type_with_unit(result_type, direction)
    return _compare(
        result_type=result_type,
        direction=direction,
        result_set_ids=result_set_ids,
        metric=metric,
        config=config,
        key_column="Story",
        display_name=f"Comparison: {unit_name} (Element {element_id})",
        result_set_repo=result_set_repo,
        load_values=load_values,
    )


def build_joint_comparison(
    result_type: str,
    unique_name: str,
    result_set_ids: List[int],
    config: ResultTypeConfig,
    get_dataset_func,  # Callable: get_joint_dataset(result_type, result_set_id)
    result_set_repo: ResultSetRepository,
) -> ComparisonDataset:
    """Compare one joint's per-load-case values (soil pressure, vertical displacement, ...)
    across result sets. Joint results have no Avg/Max/Min metric; the columns use ``_Avg``."""

    def load_values(result_set_id: int, name: str) -> Dict[str, float]:
        dataset = get_dataset_func(result_type, result_set_id)
        if not dataset or dataset.data.empty:
            raise _NoData(f"No data for {result_type}", f"{name} has no data for {result_type}")
        rows = dataset.data[dataset.data["Unique Name"] == unique_name]
        if rows.empty:
            raise _NoData(f"No data for {unique_name}", f"{name} has no data for {unique_name}")
        row = rows.iloc[0]
        return {
            load_case: float(row.get(load_case))
            for load_case in dataset.load_case_columns
            if pd.notna(row.get(load_case))
        }

    return _compare(
        result_type=result_type,
        direction="",
        result_set_ids=result_set_ids,
        metric="Avg",
        config=config,
        key_column="Load Case",
        display_name=f"Comparison: {format_result_type_with_unit(result_type, '')} - {unique_name}",
        result_set_repo=result_set_repo,
        load_values=load_values,
    )


def build_all_joints_comparison(
    result_type: str,
    result_set_ids: List[int],
    config: ResultTypeConfig,
    get_dataset_func,  # Callable: get_joint_dataset(result_type, result_set_id)
    result_set_repo: ResultSetRepository,
) -> List[tuple]:
    """
    Build comparison datasets for all joints scatter plot across multiple result sets.

    Returns data in format suitable for comparison scatter plot widget.

    Args:
        result_type: Result type (e.g., 'SoilPressures_Min', 'VerticalDisplacements_Min')
        result_set_ids: List of result set IDs to compare
        config: Result type configuration
        get_dataset_func: Function to get single result set joint dataset
        result_set_repo: Repository for result set names

    Returns:
        List of tuples (result_set_name, df_data, load_cases) where df_data contains all joints.
        A result set without data for the type is left out.

    Raises:
        RuntimeError: naming the result set, when reading one fails. The plot has no place for
            a per-set warning, so a failed set fails the comparison instead of vanishing from it.
    """
    datasets = []

    for result_set_id in result_set_ids:
        result_set = result_set_repo.get_by_id(result_set_id)
        if not result_set:
            continue

        try:
            dataset = get_dataset_func(result_type, result_set_id)
        except Exception as exc:
            raise RuntimeError(f"{result_set.name}: error loading {result_type} - {exc}") from exc

        if not dataset or dataset.data.empty:
            continue

        datasets.append((result_set.name, dataset.data, dataset.load_case_columns))

    return datasets


def build_load_case_comparison(
    result_type: str,
    direction: Optional[str],
    result_set_ids: List[int],
    config: ResultTypeConfig,
    fetch_dataset,  # Callable: (result_set_id) -> Optional[ResultDataset]
    result_set_repo: ResultSetRepository,
) -> LoadCaseComparisonDataset:
    """Build the per-load-case breakdown for a comparison.

    One panel per load case, each holding a story profile for every result set,
    so individual ground motions can be compared instead of only their average.
    Only load cases present in every result set are kept - a panel with a single
    side is not a comparison.

    Args:
        result_type: Result type (e.g., 'Drifts', 'WallShears')
        direction: Direction (e.g., 'X', 'V2') or None
        result_set_ids: Result sets to compare
        config: Result type configuration
        fetch_dataset: Returns the single-result-set dataset for a result set id
        result_set_repo: Repository for result set names

    Returns:
        LoadCaseComparisonDataset (panels may be empty when nothing is shared)
    """
    warnings: List[str] = []
    per_set: List[tuple] = []  # (name, {story: {load_case: value}}, [load cases])

    for result_set_id in result_set_ids:
        result_set = result_set_repo.get_by_id(result_set_id)
        if not result_set:
            warnings.append(f"Result set ID {result_set_id} not found")
            continue

        try:
            dataset = fetch_dataset(result_set_id)
        except Exception as exc:
            # The result set shows as failed; the other result sets still compare
            logger.exception("Comparison: loading %s for %s failed", result_type, result_set.name)
            warnings.append(f"{result_set.name}: Error loading data - {exc}")
            continue

        if not dataset or dataset.data is None or dataset.data.empty:
            warnings.append(f"{result_set.name} has no data for this result type")
            continue

        load_cases = [
            column for column in dataset.load_case_columns if column in dataset.data.columns
        ]
        if not load_cases:
            warnings.append(f"{result_set.name} has no individual load cases")
            continue

        story_map: Dict[str, Dict[str, float]] = {}
        for _, row in dataset.data.iterrows():
            story = row["Story"]
            story_map[story] = {
                load_case: float(row[load_case])
                for load_case in load_cases
                if pd.notna(row[load_case])
            }

        per_set.append((result_set.name, story_map, load_cases, list(dataset.data["Story"])))

    if not per_set:
        return LoadCaseComparisonDataset(
            result_type=result_type,
            direction=direction,
            config=config,
            stories=[],
            result_set_names=[],
            panels=[],
            meta=_load_case_meta(result_type, direction, result_set_ids),
            warnings=warnings,
        )

    # Story order follows the first result set that has data
    stories = per_set[0][3]
    result_set_names = [name for name, _, _, _ in per_set]

    # Load cases common to every result set, in the first set's order
    shared: List[str] = [
        load_case
        for load_case in per_set[0][2]
        if all(load_case in cases for _, _, cases, _ in per_set[1:])
    ]
    dropped = sorted({lc for _, _, cases, _ in per_set for lc in cases} - set(shared))
    if dropped:
        warnings.append(
            "Load cases missing from one or more result sets (excluded): " + ", ".join(dropped)
        )

    panels = [
        LoadCaseComparisonPanel(
            load_case=load_case,
            values={
                name: [story_map.get(story, {}).get(load_case) for story in stories]
                for name, story_map, _, _ in per_set
            },
        )
        for load_case in shared
    ]

    return LoadCaseComparisonDataset(
        result_type=result_type,
        direction=direction,
        config=config,
        stories=stories,
        result_set_names=result_set_names,
        panels=panels,
        meta=_load_case_meta(result_type, direction, result_set_ids),
        warnings=warnings,
    )


def _load_case_meta(
    result_type: str, direction: Optional[str], result_set_ids: List[int]
) -> ResultDatasetMeta:
    return ResultDatasetMeta(
        result_type=result_type,
        direction=direction,
        result_set_id=result_set_ids[0] if result_set_ids else 0,
        display_name=(
            f"Comparison by load case: {format_result_type_with_unit(result_type, direction)}"
        ),
    )

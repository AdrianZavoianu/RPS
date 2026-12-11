"""The report section loader shapes the datasets the result service returns.

Joint datasets come from the real ``JointDatasetProvider`` (fed by a fake cache repository), so
they carry exactly the columns the app's joint views get, including the provider's
``Average``/``Maximum``/``Minimum`` summary columns. GUI modules are imported inside the tests,
after qt_app exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from services.result_service.providers import JointDatasetProvider


@dataclass
class _CacheEntry:
    shell_object: str
    unique_name: str
    results_matrix: dict


class _JointCacheRepo:
    def __init__(self, entries_by_type: dict) -> None:
        self.entries_by_type = entries_by_type

    def get_all_for_type(self, *, project_id, result_set_id, result_type):
        return self.entries_by_type.get(result_type, [])


VERTICAL_DISPLACEMENTS = [
    _CacheEntry("810", "1000", {"TH01": -35.0, "TH02": -38.0}),
    _CacheEntry("811", "1001", {"TH01": -12.0, "TH02": -10.0}),
]
SOIL_PRESSURES = [
    _CacheEntry("F104", "33", {"TH01": -187.0, "TH02": -232.0}),
    _CacheEntry("F105", "812", {"TH01": -89.0, "TH02": -97.0}),
]
# Tension reactions change sign between load cases
REACTIONS_MIN = [
    _CacheEntry("Base-11", "629", {"TH01": 116.0, "TH02": -128.0}),
    _CacheEntry("BML-1271", "1846", {"TH01": 676.0, "TH02": 682.0}),
]
JOINT_DRIFTS_X = [
    _CacheEntry("L02 - 1", "1", {"TH01": 1.25, "TH02": -0.60}),
    _CacheEntry("L01 - 7", "70", {"TH01": 0.40, "TH02": 0.30}),
    _CacheEntry("L02 - 3", "3", {"TH01": 1.10, "TH02": 0.90}),
]


def _loader(analysis_context: str = "NLTHA", **entries_by_type):
    from gui.reporting.report_section_loader import ReportSectionLoader

    stories = SimpleNamespace(stories=[SimpleNamespace(name="L02"), SimpleNamespace(name="L01")])
    provider = JointDatasetProvider(1, _JointCacheRepo(entries_by_type), story_provider=stories)
    service = SimpleNamespace(get_joint_dataset=provider.get)
    return ReportSectionLoader(service, None, 1, analysis_context)


def _joint_data(loader, result_type: str):
    from gui.reporting.report_models import ReportSection

    section = ReportSection(
        title=result_type, result_type=result_type, direction="", result_set_id=7, category="Joint"
    )
    (loaded,) = loader.get_sections_with_data([section])
    return loaded.joint_data


def _row(df, column: str, value: str) -> dict:
    return df[df[column] == value].iloc[0].to_dict()


def test_joint_table_keeps_the_signed_values_of_the_joint_view(qt_app):
    data = _joint_data(
        _loader(VerticalDisplacements_Min=VERTICAL_DISPLACEMENTS), "VerticalDisplacements_Min"
    )

    table = data["top_10"]
    assert list(table.columns) == [
        "Shell Object",
        "Unique Name",
        "TH01",
        "TH02",
        "Avg",
        "Max",
        "Min",
    ]
    assert _row(table, "Shell Object", "810") == {
        "Shell Object": "810",
        "Unique Name": "1000",
        "TH01": -35.0,
        "TH02": -38.0,
        "Avg": -36.5,
        "Max": -35.0,
        "Min": -38.0,
    }
    assert list(data["all_data"].columns) == list(table.columns)


def test_joint_table_ranks_joints_by_magnitude(qt_app):
    data = _joint_data(
        _loader(VerticalDisplacements_Min=VERTICAL_DISPLACEMENTS), "VerticalDisplacements_Min"
    )

    assert data["top_10"]["Shell Object"].tolist() == ["810", "811"]


def test_pushover_joint_table_has_no_average(qt_app):
    data = _joint_data(
        _loader("Pushover", VerticalDisplacements_Min=VERTICAL_DISPLACEMENTS),
        "VerticalDisplacements_Min",
    )

    assert list(data["top_10"].columns) == [
        "Shell Object",
        "Unique Name",
        "TH01",
        "TH02",
        "Max",
        "Min",
    ]
    assert _row(data["top_10"], "Shell Object", "811")["Max"] == -10.0


def test_soil_pressure_table_is_in_magnitudes_throughout(qt_app):
    """The soil pressure table drawers print magnitudes, so every column holds one."""
    data = _joint_data(_loader(SoilPressures_Min=SOIL_PRESSURES), "SoilPressures_Min")

    table = data["top_10"]
    assert list(table.columns) == [
        "Shell Object",
        "Unique Name",
        "TH01",
        "TH02",
        "Avg",
        "Max",
        "Min",
    ]
    row = _row(table, "Shell Object", "F104")
    assert (row["TH01"], row["TH02"], row["Avg"], row["Max"], row["Min"]) == (
        187.0,
        232.0,
        209.5,
        232.0,
        187.0,
    )


def test_joint_plot_data_are_magnitudes_by_load_case(qt_app):
    """The joint scatter plot starts at zero; like the app's joint plot it shows magnitudes."""
    data = _joint_data(
        _loader(VerticalDisplacements_Min=VERTICAL_DISPLACEMENTS), "VerticalDisplacements_Min"
    )

    assert sorted(data["plot_data"]) == [(0, 12.0), (0, 35.0), (1, 10.0), (1, 38.0)]


@pytest.mark.parametrize("context, is_pushover", [("NLTHA", False), ("Pushover", True)])
def test_global_section_fetches_the_dataset_of_its_analysis(qt_app, context, is_pushover):
    """A pushover report's global table matches the pushover view (Max summary, no Avg)."""
    from gui.reporting.report_models import ReportSection
    from gui.reporting.report_section_loader import ReportSectionLoader

    calls = []
    dataset = SimpleNamespace(data=None)

    def get_standard_dataset(*args, **kwargs):
        calls.append((args, kwargs))
        return dataset

    service = SimpleNamespace(get_standard_dataset=get_standard_dataset)
    loader = ReportSectionLoader(service, None, 1, context)
    section = ReportSection(
        title="Story Drifts", result_type="Drifts", direction="X", result_set_id=7
    )

    (loaded,) = loader.load_sections([section])

    assert loaded.dataset is dataset
    assert calls == [(("Drifts", "X", 7), {"is_pushover": is_pushover})]


def test_joint_reaction_table_keeps_compression_and_tension_signs(qt_app):
    data = _joint_data(_loader(JointReactions_Min=REACTIONS_MIN), "JointReactions_Min")

    table = data["top_10"]
    assert list(table.columns) == [
        "Shell Object",
        "Unique Name",
        "TH01",
        "TH02",
        "Avg",
        "Max",
        "Min",
    ]
    row = _row(table, "Shell Object", "Base-11")
    assert (row["TH01"], row["TH02"], row["Avg"], row["Max"], row["Min"]) == (
        116.0,
        -128.0,
        -6.0,
        116.0,
        -128.0,
    )
    assert table["Shell Object"].tolist() == ["BML-1271", "Base-11"]


def test_story_joint_data_are_shaped_as_a_story_scatter(qt_app):
    data = _joint_data(_loader(JointDrifts_X=JOINT_DRIFTS_X), "JointDrifts_X")

    table = data["top_10"]
    assert list(table.columns) == [
        "Story",
        "Joint",
        "Unique Name",
        "TH01",
        "TH02",
        "Avg",
        "Max",
        "Min",
    ]
    # Ranked by mean magnitude: L02-3 (1.00), L02-1 (0.925), L01-7 (0.35)
    assert list(zip(table["Story"], table["Joint"])) == [("L02", "3"), ("L02", "1"), ("L01", "7")]
    row = _row(table, "Unique Name", "1")
    assert (row["TH01"], row["TH02"], row["Max"], row["Min"]) == (1.25, -0.60, 1.25, -0.60)
    assert data["load_cases"] == ["TH01", "TH02"]
    # The plot lists stories bottom first; values keep their sign
    assert data["stories"] == ["L01", "L02"]
    assert sorted(data["plot_data_max"]) == [
        ("L01", 1, 0.30),
        ("L01", 1, 0.40),
        ("L02", 0, -0.60),
        ("L02", 0, 0.90),
        ("L02", 0, 1.10),
        ("L02", 0, 1.25),
    ]
    assert data["plot_data_min"] == []

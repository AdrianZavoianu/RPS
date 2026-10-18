"""Coverage for export helpers and shared scope routing."""

from types import SimpleNamespace

import pytest

from config.result_config import RESULT_CONFIGS
from services.export.utils import (
    build_filename,
    classify_result_scope,
    extract_base_type,
    extract_direction,
    get_result_config,
    unique_excel_sheet_name,
)


def test_extract_direction_respects_config_suffix():
    cfg = SimpleNamespace(direction_suffix="X")
    assert extract_direction("Drifts_X", cfg) == "X"
    assert extract_direction("Drifts", cfg) == "X"


def test_extract_direction_directionless():
    cfg = SimpleNamespace(direction_suffix="")
    assert extract_direction("QuadRotations", cfg) == ""


def test_extract_base_type_splits_once():
    assert extract_base_type("Drifts_X") == "Drifts"
    assert extract_base_type("WallShears_V2") == "WallShears"
    assert extract_base_type("QuadRotations") == "QuadRotations"


def test_build_filename_handles_formats():
    assert build_filename("Foo", "excel") == "Foo.xlsx"
    assert build_filename("Foo", "csv") == "Foo.csv"


def test_get_result_config_known_type():
    cfg = get_result_config("Drifts_X")
    assert cfg is not None
    assert getattr(cfg, "name", None) == "Drifts_X"


def test_get_result_config_raises_for_unknown():
    with pytest.raises(ValueError):
        get_result_config("NotAResult")


def test_every_configured_result_type_has_the_expected_export_scope():
    expected = {
        "global": {"Drifts", "Accelerations", "Forces", "Displacements"},
        "element": {
            "WallShears",
            "WallShearHinges",
            "QuadRotations",
            "ColumnShears",
            "ColumnAxials",
            "BraceAxials",
            "BraceAxialHinges",
            "ColumnRotations",
            "BeamRotations",
        },
        "joint": {
            "SoilPressures",
            "VerticalDisplacements",
            "JointReactions",
            "JointDrifts",
            "JointAccelerations",
            "JointDisplacements",
        },
    }

    for result_type in RESULT_CONFIGS:
        scope = classify_result_scope(result_type)
        matching_base = next(base for base in expected[scope] if result_type.startswith(base))
        assert matching_base


def test_curves_have_a_dedicated_export_scope():
    assert classify_result_scope("Curves") == "curves"


def test_long_sheet_names_remain_unique_after_excel_truncation():
    class WriterStub:
        sheets = {}

    writer = WriterStub()
    max_name = unique_excel_sheet_name(writer, "40Queens Drive Design Set_JointReactions_Max")
    writer.sheets[max_name] = object()
    min_name = unique_excel_sheet_name(writer, "40Queens Drive Design Set_JointReactions_Min")

    assert len(max_name) <= 31
    assert len(min_name) <= 31
    assert min_name != max_name
    assert min_name.endswith("_2")

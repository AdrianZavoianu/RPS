"""Contract tests with isolated synthetic payloads, not engineering fixtures."""

from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from config.result_config import RESULT_CONFIGS
from services.import_database_json import import_database_from_json
from services.import_models import ImportMappings
from services.result_package import (
    CONVENTIONS,
    LEGACY_WARNING,
    SCHEMA_VERSION,
    STORAGE_UNITS,
    attach_v0_fields,
    canonical_bytes,
    digest,
    is_legacy,
    validate,
)


@pytest.fixture
def legacy_document():
    return {
        "version": "test-version",
        "export_timestamp": "2026-10-19T00:00:00",
        "project": {
            "name": "Synthetic contract test",
            "slug": "synthetic-contract-test",
            "description": None,
            "created_at": "2026-10-18T00:00:00",
        },
        "result_sets": [],
        "result_categories": [],
        "load_cases": [],
        "stories": [{"name": "Roof", "sort_order": 0, "elevation": 1.0}],
        "elements": [],
        "result_sheet_mapping": {"global": [], "element": [], "joint": []},
        "normalized_data": {
            "story_drifts": [{"story_name": "Roof", "drift": 0.01}],
            "story_accelerations": [],
            "story_forces": [],
            "story_displacements": [],
            "absolute_maxmin_drifts": [],
            "quad_rotations": [],
            "wall_shears": [],
        },
        "cache_data": {
            "global_results_cache": [
                {"story_name": "Roof", "results_matrix": {"TH01_X": "[1.0, 0.01]"}}
            ],
            "element_results_cache": [],
            "joint_results_cache": [],
        },
    }


@pytest.fixture
def producer():
    return {
        "software": "RPS",
        "version": "test-version",
        "connector_id": "rps.export.excel",
        "exported_at": "2026-10-19T00:00:00Z",
    }


@pytest.fixture
def package(legacy_document, producer):
    return attach_v0_fields(legacy_document, producer)


def test_valid_v0_document(package):
    assert package["schema_version"] == "rps.result-package.v0"
    assert package["units"] == {
        "length": "mm",
        "force": "kN",
        "acceleration": "g",
        "drift": "ratio",
    }
    assert package["provenance"] == {"run_manifest": None, "fidelity": None, "notes": ""}
    assert package["rights"] == {
        "statement": "Results produced by the user's own analysis; no third-party data redistributed."
    }
    assert not is_legacy(package)
    assert validate(package) == []
    assert package["digest"] == digest(package)


def test_attach_is_additive_and_preserves_types(legacy_document, producer):
    original = deepcopy(legacy_document)
    package = attach_v0_fields(legacy_document, producer)
    assert legacy_document == original
    assert set(package) - set(original) == {
        "schema_version",
        "producer",
        "units",
        "conventions",
        "provenance",
        "rights",
        "digest",
    }
    payload = {key: package[key] for key in original}
    assert json.dumps(payload) == json.dumps(original)
    assert package["producer"] == producer
    package["stories"][0]["name"] = "Changed"
    package["producer"]["software"] = "Changed"
    package["units"]["acceleration"] = "Changed"
    package["conventions"]["directions"].append("Z")
    assert legacy_document == original
    assert producer["software"] == "RPS"
    assert STORAGE_UNITS["acceleration"] == "g"
    assert CONVENTIONS["directions"] == ["X", "Y"]


@pytest.mark.parametrize("provenance", [None, {"run_manifest": "run.json", "notes": "test"}])
def test_preserves_supplied_provenance_and_rights(legacy_document, producer, provenance):
    legacy_document["provenance"] = provenance
    legacy_document["rights"] = {"statement": "Synthetic test rights"}
    package = attach_v0_fields(legacy_document, producer)
    assert package["provenance"] == provenance
    assert package["rights"] == legacy_document["rights"]
    assert validate(package) == []


def test_legacy_document_is_valid(legacy_document):
    assert is_legacy(legacy_document)
    assert validate(legacy_document) == []
    assert LEGACY_WARNING == "Legacy package: no version or digest"


def test_legacy_never_checks_new_fields_or_canonicalization():
    document = {"units": "invalid", "digest": "invalid", "value": float("nan")}
    assert is_legacy(document)
    assert validate(document) == []
    assert validate({}) == []


@pytest.mark.parametrize("version", ["rps.result-package.v1", "", None, 0])
def test_unsupported_version_refuses_before_v0_checks(package, version):
    package["schema_version"] = version
    assert not is_legacy(package)
    assert validate(package) == [f"Unsupported result package version: {version}"]


@pytest.mark.parametrize(
    "field", ["producer", "units", "conventions", "provenance", "rights", "digest"]
)
def test_missing_field_refusal(package, field):
    del package[field]
    expected = [f"v0 package missing {field}"]
    if field != "digest":
        expected.append("Package digest mismatch")
    assert validate(package) == expected


def test_all_missing_fields_are_reported_in_order():
    assert validate({"schema_version": SCHEMA_VERSION}) == [
        "v0 package missing producer",
        "v0 package missing units",
        "v0 package missing conventions",
        "v0 package missing provenance",
        "v0 package missing rights",
        "v0 package missing digest",
    ]


@pytest.mark.parametrize(
    "quantity, value, expected",
    [
        ("length", "m", "mm"),
        ("force", "N", "kN"),
        ("acceleration", "mm/s2", "g"),
        ("drift", "%", "ratio"),
    ],
)
def test_unit_refusal_precedes_digest_refusal(package, quantity, value, expected):
    package["units"][quantity] = value
    assert validate(package) == [
        f"Unit {value} for {quantity} is not the storage unit {expected}; convert before export",
        "Package digest mismatch",
    ]
    package["digest"] = digest(package)
    assert validate(package) == [
        f"Unit {value} for {quantity} is not the storage unit {expected}; convert before export"
    ]


def test_missing_quantity_refuses(package):
    del package["units"]["acceleration"]
    assert validate(package) == [
        "Unit None for acceleration is not the storage unit g; convert before export",
        "Package digest mismatch",
    ]


def test_extra_quantity_refuses(package):
    package["units"]["time"] = "s"
    assert validate(package) == [
        "Unit s for time is not the storage unit None; convert before export",
        "Package digest mismatch",
    ]


def test_null_units_refuse_without_crashing(package):
    package["units"] = None
    assert validate(package) == [
        "Unit None for length is not the storage unit mm; convert before export",
        "Unit None for force is not the storage unit kN; convert before export",
        "Unit None for acceleration is not the storage unit g; convert before export",
        "Unit None for drift is not the storage unit ratio; convert before export",
        "Package digest mismatch",
    ]


@pytest.mark.parametrize("value", ["0" * 64, "", None, 123])
def test_digest_mismatch(package, value):
    package["digest"] = value
    assert validate(package) == ["Package digest mismatch"]


def test_result_mutation_refuses(package):
    package["normalized_data"]["story_drifts"][0]["drift"] = 0.02
    assert validate(package) == ["Package digest mismatch"]


@pytest.mark.parametrize("field", ["export_timestamp", "producer"])
def test_timestamps_and_producer_are_covered_by_digest(package, field):
    if field == "producer":
        package[field]["exported_at"] = "2026-10-20T00:00:00Z"
    else:
        package[field] = "2026-10-20T00:00:00"
    assert validate(package) == ["Package digest mismatch"]


def test_recorded_canonical_vector_and_digest():
    # Synthetic fixed vector, hash independently recorded with .NET SHA256.
    document = {
        "z": [1.0, -0.0, 1.25, True, None, {"雪": "café", "digest": "nested"}],
        "a": {"matrix": '{"TH01_X": 1.0}'},
        "digest": "ignored",
    }
    original = deepcopy(document)
    expected = (
        '{"a":{"matrix":"{\\"TH01_X\\": 1.0}"},'
        '"z":[1,0,1.25,true,null,{"digest":"nested","雪":"café"}]}'
    ).encode("utf-8")
    assert canonical_bytes(document) == expected
    assert digest(document) == "f65ed3dd5d7e1bd20eaa47662aa27eadbcacfe98e1db40c4d074c62283ca6991"
    assert document == original
    assert isinstance(document["z"][0], float)


def test_integral_floats_and_integers_have_one_digest():
    assert digest({"n": 1.0, "nested": [{"n": -0.0}, 2.0]}) == digest(
        {"nested": [{"n": 0}, 2], "n": 1}
    )
    assert digest({"n": True}) != digest({"n": 1})


def test_embedded_json_strings_are_not_normalized():
    assert digest({"matrix": '{"case_X": 1.0}'}) != digest({"matrix": '{"case_X": 1}'})


def test_only_top_level_digest_is_excluded():
    assert digest({"value": 1, "digest": "old"}) == digest({"value": 1})
    assert digest({"nested": {"digest": "a"}}) != digest({"nested": {"digest": "b"}})


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_numbers_cannot_be_canonicalized(package, value):
    package["stories"][0]["elevation"] = value
    with pytest.raises(ValueError):
        canonical_bytes(package)
    assert validate(package) == ["Package digest mismatch"]


@pytest.mark.parametrize(
    "result_type, table, field, display_unit, multiplier",
    [
        ("Drifts", "story_drifts", "drift", "%", 100.0),
        ("Displacements", "story_displacements", "displacement", "mm", 1.0),
        ("Accelerations", "story_accelerations", "acceleration", "g", 1.0),
        ("Forces", "story_forces", "force", "kN", 1.0),
    ],
)
def test_unit_evidence_and_importer_preserve_values(
    result_type, table, field, display_unit, multiplier
):
    """Display units scale only for presentation; the package importer stores values unchanged."""
    config = RESULT_CONFIGS[result_type]
    assert (config.unit, config.multiplier) == (display_unit, multiplier)

    added = []

    @contextmanager
    def session():
        yield SimpleNamespace(add=added.append, commit=lambda: None)

    record = {"story_name": "L1", "load_case_name": "LC1", "direction": "X", field: 0.125}
    import_database_from_json(
        SimpleNamespace(session=session),
        {"normalized_data": {table: [record]}},
        ImportMappings(
            project_id=1,
            result_set_mapping={},
            result_category_mapping={},
            load_case_mapping={"LC1": 1},
            story_mapping={"L1": 1},
            element_mapping={},
        ),
    )
    assert len(added) == 1
    assert getattr(added[0], field) == 0.125


def test_schema_covers_document_and_matches_contract(package):
    schema_path = Path(__file__).parents[2] / "docs/contracts/result_package_v0.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == set(schema["required"]) == set(package)
    assert schema["properties"]["schema_version"]["const"] == SCHEMA_VERSION
    assert schema["properties"]["units"]["const"] == STORAGE_UNITS
    for key, value in CONVENTIONS.items():
        assert schema["properties"]["conventions"]["properties"][key]["const"] == value

    def check_nodes(node, root=False):
        if isinstance(node, dict):
            if not root:
                assert node.get("additionalProperties") is not False
            if "$ref" in node:
                prefix, name = node["$ref"].rsplit("/", 1)
                assert prefix == "#/$defs"
                assert name in schema["$defs"]
            for value in node.values():
                check_nodes(value)
        elif isinstance(node, list):
            for value in node:
                check_nodes(value)

    check_nodes(schema, root=True)

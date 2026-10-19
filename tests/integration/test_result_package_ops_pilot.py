"""Vendored OPS pilot package -> preview -> import -> schema-valid RPS re-export."""

import hashlib
import json
from pathlib import Path
import re

import pytest

from database.models import Story, StoryDrift
from services.import_models import ImportProjectExcelOptions
from services.import_service import ImportService
from tests.integration.test_result_package_round_trip import export_project, read_pair

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "resources" / "result_package" / "ops-pilot-v0.xlsx"
SIDECAR = FIXTURE.with_suffix(".json")
RECEIPT = FIXTURE.with_suffix(".source")
SCHEMA = json.loads(
    (ROOT / "docs" / "contracts" / "result_package_v0.schema.json").read_text(encoding="utf-8")
)

# Quoted from the receipt, ops-pilot-v0.source (OPS commit 44f3cd9):
#   "story_count": 13,
#   "drift_maximum_ratio": 0.008059114624121216,
STORY_COUNT = 13
DRIFT_MAXIMUM_RATIO = 0.008059114624121216


# TODO: replace with jsonschema once it is a declared dev dependency. RPS declares
# no JSON Schema validator, so this supports only the keywords the v0 schema uses.
def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


JSON_TYPES = {
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
    "string": lambda value: isinstance(value, str),
    "null": lambda value: value is None,
    "number": is_number,
    # Draft 2020-12: a number with a zero fractional part is an integer.
    "integer": lambda value: is_number(value) and float(value).is_integer(),
}
# Draft 2020-12 treats format as an annotation; the schema declares no assertion vocabulary.
ANNOTATIONS = {"$schema", "$defs", "title", "description", "format"}


def schema_errors(instance, schema=SCHEMA, path="") -> list:
    """Return (JSON pointer, keyword) per violation; raise on any unsupported keyword."""
    errors = []
    for keyword, value in schema.items():
        if keyword in ANNOTATIONS:
            continue
        if keyword == "type":
            names = [value] if isinstance(value, str) else value
            if not any(JSON_TYPES[name](instance) for name in names):
                errors.append((path, keyword))
        elif keyword == "const":
            if instance != value:
                errors.append((path, keyword))
        elif keyword == "pattern":
            if isinstance(instance, str) and not re.search(value, instance):
                errors.append((path, keyword))
        elif keyword == "required":
            if isinstance(instance, dict) and any(key not in instance for key in value):
                errors.append((path, keyword))
        elif keyword == "additionalProperties" and value is False:
            if isinstance(instance, dict) and set(instance) - set(schema.get("properties", {})):
                errors.append((path, keyword))
        elif keyword == "properties":
            if isinstance(instance, dict):
                for key, subschema in value.items():
                    if key in instance:
                        errors += schema_errors(instance[key], subschema, f"{path}/{key}")
        elif keyword == "items":
            if isinstance(instance, list):
                for index, item in enumerate(instance):
                    errors += schema_errors(item, value, f"{path}/{index}")
        elif keyword == "allOf":
            for subschema in value:
                errors += schema_errors(instance, subschema, path)
        elif keyword == "$ref" and value.startswith("#/$defs/"):
            errors += schema_errors(instance, SCHEMA["$defs"][value.removeprefix("#/$defs/")], path)
        else:
            raise NotImplementedError(f"Unsupported schema keyword: {keyword}={value!r}")
    return errors


def test_ops_pilot_imports_unchanged_and_reexports_a_schema_valid_package(
    isolated_application_storage, tmp_path
):
    receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    assert (receipt["story_count"], receipt["drift_maximum_ratio"]) == (
        STORY_COUNT,
        DRIFT_MAXIMUM_RATIO,
    )
    # The vendored pair is byte-identical to what OPS recorded, under its OPS names.
    for name, path in (("pilot-v0.xlsx", FIXTURE), ("pilot-v0.json", SIDECAR)):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == receipt["files"][name], name
    assert schema_errors(read_pair(FIXTURE, SIDECAR)) == []

    isolated_application_storage("ops")
    service = ImportService()
    preview = service.preview_import(FIXTURE)
    assert preview.can_import
    assert preview.warnings == []
    assert (preview.package_version, preview.producer, preview.digest_state) == (
        "rps.result-package.v0",
        "OPS 0.11.0",
        "verified",
    )
    context = service.import_project_excel(ImportProjectExcelOptions(FIXTURE))
    with context.session() as session:
        assert session.query(Story).count() == STORY_COUNT
        drifts = session.query(StoryDrift.story_id, StoryDrift.drift).all()
    assert len({story_id for story_id, _ in drifts}) == STORY_COUNT
    assert max(abs(drift) for _, drift in drifts) == DRIFT_MAXIMUM_RATIO

    document = export_project(context, tmp_path / "ops-pilot-reexport.xlsx")
    assert document["producer"]["software"] == "RPS"
    assert schema_errors(document) == []


VIOLATIONS = {
    "const": (lambda document: document["units"].update(drift="%"), [("/units", "const")]),
    "additionalProperties": (
        lambda document: document.update(extra=True),
        [("", "additionalProperties")],
    ),
    "required": (lambda document: document.pop("digest"), [("", "required")]),
    "pattern": (lambda document: document.update(digest="ABC"), [("/digest", "pattern")]),
    "type-through-ref": (
        lambda document: document["normalized_data"]["story_drifts"][0].update(story_name=5),
        [("/normalized_data/story_drifts/0/story_name", "type")],
    ),
}


@pytest.mark.parametrize("violation", VIOLATIONS)
def test_schema_validator_reports_each_violation(violation):
    mutate, expected = VIOLATIONS[violation]
    document = json.loads(SIDECAR.read_text(encoding="utf-8"))
    mutate(document)
    assert schema_errors(document) == expected


def test_schema_validator_refuses_unsupported_keywords():
    with pytest.raises(NotImplementedError, match="minLength"):
        schema_errors("", {"minLength": 1})

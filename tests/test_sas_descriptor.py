"""Validate the SAS-owned schema subset without adding a validator dependency."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/sas/sas.app.v1.json"
SCHEMA = json.loads(FIXTURE.read_bytes())
DESCRIPTOR = json.loads((ROOT / "sas.app.json").read_bytes())


def check(value, schema: dict, path: str = "$") -> None:
    from rps_sas_launch import validate_schema

    try:
        validate_schema(value, schema)
    except ValueError as error:
        raise AssertionError(f"{path}: {error}") from error


def check_model_constraints(descriptor: dict) -> None:
    """Additional constraints visible in SAS's supplied model, beyond JSON Schema."""
    operations = descriptor["operations"]
    assert len({op["id"] for op in operations}) == len(operations)
    for operation in operations:
        assert operation["argv"] or operation["surface"] != "cli"
        names = set(re.findall(r"\{([^{}]+)\}", "\n".join(operation["argv"])))
        assert names - {"python", "cli", "root", "env_root"} == operation["params"].keys()
    environment = descriptor["environment"]
    for relative in [
        environment["interpreter"],
        *environment["pythonpath"],
        *environment["lockfiles"],
    ]:
        assert not PureWindowsPath(relative).anchor
        assert ".." not in PureWindowsPath(relative).parts
        assert "\\" not in relative and "\0" not in relative
    for prerequisite in descriptor["prerequisites"]:
        re.compile(prerequisite["version_pattern"])


def test_descriptor_and_provenance():
    check(DESCRIPTOR, SCHEMA)
    check_model_constraints(DESCRIPTOR)
    source = FIXTURE.with_suffix(".json.source").read_text(encoding="utf-8")
    assert "commit: e55799368a9bd6b8a8e6174ba827f960627a844b" in source
    assert f"raw_sha256: {hashlib.sha256(FIXTURE.read_bytes()).hexdigest()}" in source
    assert DESCRIPTOR["os"] == "windows"
    assert DESCRIPTOR["environment"]["interpreter"] == "Scripts/python.exe"
    for command in ("open", "readiness", "stop"):
        block = DESCRIPTOR["launch"] if command == "open" else DESCRIPTOR["launch"][command]
        assert block["argv"] == ["{python}", "-m", "rps_sas_launch", command, "{launch_context}"]


@pytest.mark.parametrize("name", ["sas.app.v1", "sas.launch-context.v1", "sas.readiness.v1"])
def test_launch_schema_provenance(name):
    fixture = FIXTURE.parent / f"{name}.json"
    source = fixture.with_suffix(".json.source").read_text(encoding="utf-8")
    assert "branch: ui/integration" in source
    assert "commit: e55799368a9bd6b8a8e6174ba827f960627a844b" in source
    assert f"path: schemas/{name}.json" in source
    assert f"raw_sha256: {hashlib.sha256(fixture.read_bytes()).hexdigest()}" in source


@pytest.mark.parametrize(
    "fault", ["unknown", "missing", "enum", "type", "param", "pattern", "empty"]
)
def test_invalid_descriptor_is_refused(fault):
    invalid = deepcopy(DESCRIPTOR)
    operation = invalid["operations"][-1]
    if fault == "unknown":
        operation["unexpected"] = True
    elif fault == "missing":
        del operation["store"]
    elif fault == "enum":
        operation["effect"] = "write"
    elif fault == "type":
        operation["argv"] = "python -m cli_sas import"
    elif fault == "param":
        operation["params"]["source"] = "file"
    elif fault == "pattern":
        operation["id"] = "invalid id"
    else:
        invalid["environment"]["packages"] = []
    with pytest.raises(AssertionError):
        check(invalid, SCHEMA)


def test_undeclared_placeholder_is_refused():
    invalid = deepcopy(DESCRIPTOR)
    invalid["operations"][-1]["argv"].append("{undeclared}")
    with pytest.raises(AssertionError):
        check_model_constraints(invalid)


def test_capabilities_argv_and_loaded_code():
    substitutions = {"python": sys.executable, "root": str(ROOT)}
    argv = [part.format_map(substitutions) for part in DESCRIPTOR["capabilities"]["argv"]]
    environment = os.environ.copy()
    environment.update(DESCRIPTOR["environment"]["env"])
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONPATH"] = os.pathsep.join(
        str(ROOT / path) for path in DESCRIPTOR["environment"]["pythonpath"]
    )
    result = subprocess.run(
        argv, cwd=ROOT, env=environment, capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    declaration = json.loads(result.stdout)
    assert declaration["schema_version"] == "cgk.capabilities.v1"
    assert declaration["app"] == DESCRIPTOR["app"]
    operations = {op["id"]: op for op in DESCRIPTOR["operations"]}
    assert {item["command"] for item in declaration["commands"]} == operations.keys()
    for command in declaration["commands"]:
        operation = operations[command["command"]]
        assert command["command"] in operation["argv"]
        assert set(command["accepts"]) == set(operation["inputs"])
        assert set(command["produces"]) == set(operation["produces"])
    assert operations["import"]["effect"] == "native-write"
    assert operations["import"]["gate"] == "none"
    assert operations["import"]["argv"][-2:] == ["--store", "@store"]
    assert operations["preview"]["effect"] == operations["capabilities"]["effect"] == "read"
    for package in DESCRIPTOR["environment"]["packages"]:
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import importlib, sys; print(importlib.import_module(sys.argv[1]).__file__)",
                package,
            ],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stderr
        assert Path(result.stdout.strip()).resolve().is_relative_to(ROOT)

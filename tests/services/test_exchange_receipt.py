"""Pinned CGK D5 parity, store preflight, receipt payload and staging failures."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import tomllib

import pytest

from services import exchange_receipt as exchange
from services.result_package import canonical_bytes

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "tests/resources/cgk/geo_digest_cases.json"
DIGEST_CASES = json.loads(CASES.read_text(encoding="utf-8"))


def make_store(path: Path) -> Path:
    """A synthetic, disposable store with a valid project-identity envelope."""
    identity = {
        "schema_version": "cgk.project-identity.v1",
        "producer": {"app": "cgk", "version": "test", "commit": None},
        "created_utc": "2026-11-01T00:00:00Z",
        "inputs": [],
        "project_id": "848cf5b6-d530-4da4-976d-4bf5c9af59a8",
        "name": "Synthetic test store",
        "structures": [],
    }
    (path / "exchange").mkdir(parents=True)
    digest = exchange.d5_digest(identity)
    (path / "exchange" / f"{digest}.json").write_bytes(exchange.d5_bytes(identity))
    (path / "project.json").write_text(
        json.dumps({"schema_version": "cgk.store.v1", "identity": digest}), encoding="utf-8"
    )
    return path


def files_under(path: Path) -> dict[str, bytes]:
    return {
        str(file.relative_to(path)): file.read_bytes() for file in path.rglob("*") if file.is_file()
    }


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.delenv("SIP_PROJECT_STORE", raising=False)
    return make_store(tmp_path / "store")


@pytest.fixture
def receipt():
    return exchange.build_receipt(
        {
            "schema_version": "rps.result-package.v0",
            "digest": "a" * 64,
            "producer": {"software": "Synthetic producer"},
            "provenance": {"notes": "Test only"},
        },
        b"synthetic workbook bytes",
        project={"id": 1, "name": "Synthetic", "slug": "synthetic"},
        result_sets=[{"id": 2, "name": "DES", "analysis_type": "NLTHA"}],
        rows={"story_drifts": {"imported": 3, "skipped": 0}},
        refusal=None,
    )


def test_vendor_provenance_and_all_ten_cases():
    assert len(DIGEST_CASES) == 10
    for path, source_path, expected in (
        (
            CASES,
            "tests/fixtures/geo_digest_cases.json",
            "28237b13d46246ec252ec99b0146d2f9e4d7c4dff5df804fd6b24a59d7e7fdb9",
        ),
        (
            ROOT / "docs/vendor/cgk-store-contract.md",
            "docs/STORE.md",
            "a4c5803c02a569309c1e52e8d3318175daf5d91e0326bdc3e32b3c6dc48b391e",
        ),
    ):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected
        assert json.loads(Path(f"{path}.source").read_text(encoding="utf-8")) == {
            "repository": "CGK",
            "branch": "structure-graph/integration",
            "commit": "2c199f36f865e443adfadd3fdd3b49ee9cfc8cb6",
            "source_path": source_path,
            "sha256": expected,
        }


@pytest.mark.parametrize("case", DIGEST_CASES, ids=lambda case: case["name"])
def test_all_recorded_d5_digests(case):
    assert exchange.d5_digest(case["value"]) == case["expected"]


def test_d5_keeps_every_digest_key_without_mutating_input():
    value = {"digest": "retain", "nested": [{"digest": "also", "x": -0.0}], "y": 1.0}
    before = deepcopy(value)
    encoded = exchange.d5_bytes(value)
    assert encoded == b'{"digest":"retain","nested":[{"digest":"also","x":0}],"y":1}'
    assert value == before
    assert type(value["y"]) is float
    assert encoded != canonical_bytes(value)


@pytest.mark.parametrize(
    "value", [float("nan"), float("inf"), -float("inf"), {"x": [float("nan")]}]
)
def test_d5_refuses_nonfinite_numbers(value):
    with pytest.raises(ValueError):
        exchange.d5_bytes(value)


@pytest.mark.parametrize("value", [{1: "invalid"}, {"nested": [{None: "invalid"}]}])
def test_d5_refuses_nonstring_keys(value):
    with pytest.raises(TypeError, match="string object keys"):
        exchange.d5_bytes(value)


def test_store_option_precedes_environment_and_default_is_none(store, monkeypatch):
    assert exchange.configured_store(None) is None
    monkeypatch.setenv("SIP_PROJECT_STORE", str(store))
    assert exchange.configured_store(None) == store
    monkeypatch.setenv("SIP_PROJECT_STORE", str(store / "missing"))
    assert exchange.configured_store(store) == store


@pytest.mark.parametrize(
    "pointer",
    [
        "not JSON",
        "[]",
        '{"schema_version":"cgk.store.v1","identity":NaN}',
        '{"schema_version":"cgk.store.v1","identity":"a","identity":"b"}',
        json.dumps({"schema_version": "cgk.store.v2", "identity": "a" * 64}),
        json.dumps({"schema_version": "cgk.store.v1", "identity": "A" * 64}),
        json.dumps({"schema_version": "cgk.store.v1", "identity": "../identity"}),
        json.dumps({"schema_version": "cgk.store.v1", "identity": "a" * 64, "extra": 1}),
    ],
)
def test_invalid_store_pointer_is_refused(store, pointer):
    (store / "project.json").write_text(pointer, encoding="utf-8")
    before = files_under(store)
    with pytest.raises(ValueError, match="^Invalid SIP project store:"):
        exchange.configured_store(store)
    assert files_under(store) == before


def test_missing_identity_is_refused(store):
    for path in (store / "exchange").glob("*.json"):
        path.unlink()
    with pytest.raises(ValueError, match="identity record does not exist"):
        exchange.configured_store(store)


def test_producer_version_and_commit_fallback(monkeypatch):
    from utils import provenance

    def no_git(*args, **kwargs):
        raise subprocess.TimeoutExpired("git", 5)

    monkeypatch.setattr(provenance.subprocess, "run", no_git)
    provenance.code_identity.cache_clear()
    try:
        with (ROOT / "pyproject.toml").open("rb") as file:
            version = tomllib.load(file)["project"]["version"]
        assert exchange._producer() == {"app": "rps", "version": version, "commit": None}
    finally:
        provenance.code_identity.cache_clear()


@pytest.mark.parametrize("legacy", [False, True])
def test_refusal_payload_has_no_database_identity(legacy):
    document = {"producer": {"software": "test"}, "provenance": {"notes": "unchanged"}}
    if not legacy:
        document.update(schema_version="rps.result-package.v9", digest="b" * 64)
    receipt = exchange.build_receipt(
        document,
        b"test",
        project=None,
        result_sets=[],
        rows={},
        refusal="Exact refusal",
    )
    assert receipt["outcome"] == "refused"
    assert receipt["refusal"] == "Exact refusal"
    assert receipt["rps_project"] is None
    assert receipt["result_sets"] == []
    assert receipt["rows"] == {}
    assert receipt["package"] == {
        "schema_version": document.get("schema_version"),
        "digest": document.get("digest"),
        "producer": document["producer"],
        "provenance": document["provenance"],
    }
    assert len(receipt["refs"]) == (1 if legacy else 2)
    document["provenance"]["notes"] = "changed"
    assert receipt["package"]["provenance"]["notes"] == "unchanged"


@pytest.mark.parametrize("digest", [None, "malformed"])
def test_refused_missing_native_identity_is_not_fabricated(digest):
    receipt = exchange.build_receipt(
        {"schema_version": "rps.result-package.v0", "digest": digest},
        b"test",
        project=None,
        result_sets=[],
        rows={},
        refusal="Package digest mismatch",
    )
    assert receipt["package"]["digest"] == digest
    assert [entry["ref"]["kind"] for entry in receipt["refs"]] == ["artifact"]


def test_stage_is_canonical_create_only_and_reuses_real_creation_time(store, receipt):
    path = exchange.stage_receipt(store, receipt, b"synthetic workbook bytes")
    before = files_under(store)
    assert path.name == f"{hashlib.sha256(path.read_bytes()).hexdigest()}.json"
    assert path.read_bytes() == exchange.d5_bytes(receipt)
    retry = deepcopy(receipt)
    retry["created_utc"] = "2099-01-01T00:00:00Z"
    assert exchange.stage_receipt(store, retry, b"synthetic workbook bytes") == path
    assert files_under(store) == before
    assert json.loads(path.read_bytes())["created_utc"] == receipt["created_utc"]


@pytest.mark.parametrize("destination", ["artifact", "receipt"])
def test_conflicting_files_are_preserved_and_no_partner_is_created(store, receipt, destination):
    artifact_hash = hashlib.sha256(b"synthetic workbook bytes").hexdigest()
    path = (
        store / "staging/artifacts" / f"{artifact_hash}.xlsx"
        if destination == "artifact"
        else store / "staging/exchange" / f"{exchange.d5_digest(receipt)}.json"
    )
    path.parent.mkdir(parents=True)
    path.write_bytes(b"conflicting bytes")
    before = files_under(store)
    with pytest.raises(FileExistsError, match="different bytes"):
        exchange.stage_receipt(store, receipt, b"synthetic workbook bytes")
    assert files_under(store) == before


@pytest.mark.parametrize("fail_at", [1, 2])
@pytest.mark.parametrize("preexisting_artifact", [False, True])
def test_failed_publish_rolls_back_new_files_only(
    store, receipt, monkeypatch, fail_at, preexisting_artifact
):
    workbook = b"synthetic workbook bytes"
    if preexisting_artifact:
        artifact = store / "staging/artifacts" / f"{hashlib.sha256(workbook).hexdigest()}.xlsx"
        artifact.parent.mkdir(parents=True)
        artifact.write_bytes(workbook)
        if fail_at == 2:
            # Only the receipt needs publishing in this case.
            fail_at = 1
    before = files_under(store)
    replace = exchange.os.replace
    calls = 0

    def fail(source, target):
        nonlocal calls
        calls += 1
        if calls == fail_at:
            raise OSError("injected publish failure")
        return replace(source, target)

    monkeypatch.setattr(exchange.os, "replace", fail)
    with pytest.raises(OSError, match="injected publish failure"):
        exchange.stage_receipt(store, receipt, workbook)
    assert files_under(store) == before


def test_failed_temporary_write_leaves_no_files(store, receipt, monkeypatch):
    before = files_under(store)

    def fail(*args):
        raise OSError("injected disk failure")

    monkeypatch.setattr(exchange.os, "fsync", fail)
    with pytest.raises(OSError, match="injected disk failure"):
        exchange.stage_receipt(store, receipt, b"synthetic workbook bytes")
    assert files_under(store) == before


def test_wrong_workbook_is_not_staged(store, receipt):
    before = files_under(store)
    with pytest.raises(ValueError, match="does not match"):
        exchange.stage_receipt(store, receipt, b"different workbook")
    assert files_under(store) == before

"""Real OPS pilot import with receipt counts checked against disposable databases."""

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import tomllib

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from database.base import Base
from database.models import Project, ResultSet
from services import exchange_receipt as exchange
from services.import_models import ImportProjectExcelOptions
from services.import_service import ImportService
from services.result_package import digest
from tests.integration.test_result_package_round_trip import PACKAGE_TABLES, database_rows
from tests.services.test_exchange_receipt import files_under, make_store
from tests.services.test_import_package import write_workbook

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/resources/result_package/ops-pilot-v0.xlsx"
DOCUMENT = json.loads(FIXTURE.with_suffix(".json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def no_environment_store(monkeypatch):
    monkeypatch.delenv("SIP_PROJECT_STORE", raising=False)


@pytest.fixture
def store(tmp_path):
    return make_store(tmp_path / "store")


def read_receipt(store: Path, workbook: Path) -> dict:
    paths = list((store / "staging/exchange").glob("*.json"))
    assert len(paths) == 1
    content = paths[0].read_bytes()
    receipt = json.loads(content)
    assert content == exchange.d5_bytes(receipt)
    assert paths[0].stem == hashlib.sha256(content).hexdigest()
    artifact_hash = hashlib.sha256(workbook.read_bytes()).hexdigest()
    artifacts = list((store / "staging/artifacts").iterdir())
    assert [path.name for path in artifacts] == [f"{artifact_hash}.xlsx"]
    assert artifacts[0].read_bytes() == workbook.read_bytes()
    assert receipt["schema_version"] == "rps.import-receipt.v1"
    assert set(receipt) == {
        "schema_version",
        "producer",
        "created_utc",
        "inputs",
        "refs",
        "package",
        "rps_project",
        "result_sets",
        "rows",
        "outcome",
        "refusal",
    }
    with (ROOT / "pyproject.toml").open("rb") as file:
        version = tomllib.load(file)["project"]["version"]
    assert set(receipt["producer"]) == {"app", "version", "commit"}
    assert receipt["producer"]["app"] == "rps"
    assert receipt["producer"]["version"] == version
    commit = receipt["producer"]["commit"]
    assert commit is None or re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit)
    assert re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|\+00:00)", receipt["created_utc"]
    )
    assert datetime.fromisoformat(
        receipt["created_utc"].replace("Z", "+00:00")
    ).utcoffset() == timedelta(0)
    assert receipt["inputs"] == []
    assert receipt["refs"][0] == {
        "ref": {"kind": "artifact", "sha256": artifact_hash, "media": exchange.WORKBOOK_MEDIA},
        "relation": "artifact",
    }
    expected_refs = [receipt["refs"][0]]
    if receipt["package"]["digest"] is not None:
        expected_refs.append(
            {
                "ref": {
                    "kind": "native",
                    "app": "rps",
                    "scheme": "result-package",
                    "id": None,
                    "digest": receipt["package"]["digest"],
                    "digest_contract": "rps-package-v0",
                },
                "relation": "corresponds",
            }
        )
    for result_set in receipt["result_sets"]:
        expected_refs.append(
            {
                "ref": {
                    "kind": "native",
                    "app": "rps",
                    "scheme": "result-set",
                    "id": f"{receipt['rps_project']['slug']}/{result_set['name']}",
                    "digest": None,
                    "digest_contract": None,
                },
                "relation": "output",
            }
        )
    assert receipt["refs"] == expected_refs
    return receipt


def assert_database_counts(context, receipt: dict, document: dict) -> None:
    assert set(receipt["rows"]) == set(PACKAGE_TABLES)
    with context.session() as session:
        project = session.query(Project).one()
        assert receipt["rps_project"] == {
            "id": project.id,
            "name": project.name,
            "slug": context.slug,
        }
        assert receipt["result_sets"] == [
            {"id": row.id, "name": row.name, "analysis_type": row.analysis_type}
            for row in session.query(ResultSet).order_by(ResultSet.id)
        ]
        for category in PACKAGE_TABLES:
            table = Base.metadata.tables[category]
            actual = session.scalar(select(func.count()).select_from(table))
            records = document.get("normalized_data", {}).get(
                category, document.get("cache_data", {}).get(category, [])
            )
            assert receipt["rows"][category] == {
                "imported": actual,
                "skipped": len(records) - actual,
            }


@pytest.mark.parametrize("source", ["option", "environment"])
def test_ops_pilot_stages_contract_receipt_with_actual_database_counts(
    isolated_application_storage, store, monkeypatch, source
):
    isolated_application_storage("pilot")
    if source == "environment":
        monkeypatch.setenv("SIP_PROJECT_STORE", str(store))
    options = ImportProjectExcelOptions(FIXTURE, store_dir=store if source == "option" else None)
    context = ImportService().import_project_excel(options)
    receipt = read_receipt(store, FIXTURE)
    assert receipt["outcome"] == "complete"
    assert receipt["refusal"] is None
    assert receipt["package"] == {
        key: DOCUMENT[key] for key in ("schema_version", "digest", "producer", "provenance")
    }
    assert_database_counts(context, receipt, DOCUMENT)
    assert receipt["rows"]["story_drifts"] == {"imported": 26, "skipped": 0}
    assert sum(count["imported"] for count in receipt["rows"].values()) == 143


@pytest.mark.parametrize("field", ["story_name", "load_case_name"])
def test_partial_import_preserves_unconfigured_rows_and_reports_skips(
    isolated_application_storage, tmp_path, store, field
):
    document = deepcopy(DOCUMENT)
    for records in document["normalized_data"].values():
        if records and field in records[0]:
            records[0][field] = "Unknown synthetic name"
    if field == "story_name":
        document["cache_data"]["global_results_cache"][0][field] = "Unknown synthetic name"
    document["digest"] = digest(document)
    workbook = tmp_path / "partial.xlsx"
    write_workbook(workbook, document)
    isolated_application_storage("without-store")
    baseline = ImportService().import_project_excel(ImportProjectExcelOptions(workbook))
    expected_rows = database_rows(baseline)
    isolated_application_storage("with-store")
    context = ImportService().import_project_excel(
        ImportProjectExcelOptions(workbook, store_dir=store)
    )
    receipt = read_receipt(store, workbook)
    assert receipt["outcome"] == "partial"
    assert receipt["refusal"] is None
    assert_database_counts(context, receipt, document)
    assert receipt["rows"]["story_drifts"] == {"imported": 25, "skipped": 1}
    assert sum(count["skipped"] for count in receipt["rows"].values()) == (
        5 if field == "story_name" else 4
    )
    assert database_rows(context) == expected_rows


@pytest.mark.parametrize(
    "fault,message",
    [
        ("digest", "Package digest mismatch"),
        ("version", "Unsupported result package version: rps.result-package.v9"),
    ],
)
def test_package_refusal_stages_exact_message_before_any_database_write(
    isolated_application_storage, tmp_path, store, fault, message
):
    storage = isolated_application_storage("refused")
    document = deepcopy(DOCUMENT)
    if fault == "digest":
        document["project"]["name"] = "Changed without digest update"
    else:
        document["schema_version"] = "rps.result-package.v9"
        document["digest"] = digest(document)
    workbook = tmp_path / "refused.xlsx"
    write_workbook(workbook, document)
    before = files_under(storage)
    for _ in range(2):
        with pytest.raises(ValueError) as error:
            ImportService().import_project_excel(
                ImportProjectExcelOptions(workbook, store_dir=store)
            )
        assert str(error.value) == message
        receipt = read_receipt(store, workbook)
        assert receipt["outcome"] == "refused"
        assert receipt["refusal"] == message
        assert receipt["rps_project"] is None
        assert receipt["result_sets"] == []
        assert receipt["rows"] == {}
        assert receipt["package"]["digest"] == document["digest"]
        assert files_under(storage) == before


@pytest.mark.parametrize("fault", ["missing", "malformed", "missing-identity"])
def test_bad_store_is_checked_before_reading_workbook_or_writing_database(
    isolated_application_storage, tmp_path, store, fault, monkeypatch
):
    storage = isolated_application_storage("bad-store")
    if fault == "missing":
        (store / "project.json").unlink()
    elif fault == "malformed":
        (store / "project.json").write_text("{}", encoding="utf-8")
    else:
        for path in (store / "exchange").glob("*.json"):
            path.unlink()
    before = files_under(storage)

    def unexpected_read(*args, **kwargs):
        pytest.fail("Workbook was read before store validation")

    monkeypatch.setattr("services.import_service.pd.read_excel", unexpected_read)
    with pytest.raises(ValueError, match="^Invalid SIP project store:"):
        ImportService().import_project_excel(
            ImportProjectExcelOptions(tmp_path / "absent.xlsx", store_dir=store)
        )
    assert files_under(storage) == before
    assert not (store / "staging").exists()


def test_equivalent_rerun_stages_identical_bytes_and_no_extra_files(
    isolated_application_storage, store
):
    isolated_application_storage("first")
    ImportService().import_project_excel(ImportProjectExcelOptions(FIXTURE, store_dir=store))
    before = files_under(store)
    isolated_application_storage("repeat")
    ImportService().import_project_excel(ImportProjectExcelOptions(FIXTURE, store_dir=store))
    assert files_under(store) == before
    # Preserve the base importer's duplicate-result-set failure in an existing DB.
    with pytest.raises(IntegrityError):
        ImportService().import_project_excel(ImportProjectExcelOptions(FIXTURE, store_dir=store))
    assert files_under(store) == before


def test_no_store_never_builds_a_receipt(isolated_application_storage, monkeypatch):
    isolated_application_storage("no-store")

    def unexpected_receipt(*args, **kwargs):
        pytest.fail("No-store import called the receipt builder")

    monkeypatch.setattr("services.import_service.stage_import_receipt", unexpected_receipt)
    context = ImportService().import_project_excel(ImportProjectExcelOptions(FIXTURE))
    with context.session() as session:
        assert session.query(ResultSet).count() == 1


def test_legacy_package_stages_without_native_package_identity(
    isolated_application_storage, tmp_path, store
):
    isolated_application_storage("legacy")
    document = deepcopy(DOCUMENT)
    del document["schema_version"]
    document["digest"] = "legacy digest must be ignored"
    workbook = tmp_path / "legacy.xlsx"
    write_workbook(workbook, document)
    context = ImportService().import_project_excel(
        ImportProjectExcelOptions(workbook, store_dir=store)
    )
    receipt = read_receipt(store, workbook)
    assert receipt["package"]["schema_version"] is None
    assert receipt["package"]["digest"] is None
    assert receipt["package"]["producer"] == document["producer"]
    assert receipt["package"]["provenance"] == document["provenance"]
    assert_database_counts(context, receipt, document)


def test_staging_failure_reports_committed_import_and_does_not_signal_success(
    isolated_application_storage, store, monkeypatch
):
    isolated_application_storage("staging-failed")
    before = files_under(store)
    contexts = []
    messages = []
    real_stage = exchange.stage_import_receipt

    def observe_context(*args, **kwargs):
        contexts.append(kwargs["context"])
        return real_stage(*args, **kwargs)

    def fail_replace(source, target):
        if Path(target).suffix == ".json":
            raise OSError("injected receipt failure")
        return original_replace(source, target)

    original_replace = exchange.os.replace
    monkeypatch.setattr("services.import_service.stage_import_receipt", observe_context)
    monkeypatch.setattr(exchange.os, "replace", fail_replace)
    with pytest.raises(RuntimeError, match="^Import succeeded, but the receipt was not staged:"):
        ImportService().import_project_excel(
            ImportProjectExcelOptions(FIXTURE, store_dir=store),
            lambda message, *_: messages.append(message),
        )
    assert "Import complete!" not in messages
    with contexts[0].session() as session:
        assert session.query(Project).count() == 1
        assert (
            session.scalar(select(func.count()).select_from(Base.metadata.tables["story_drifts"]))
            == 26
        )
    assert files_under(store) == before


def test_refusal_staging_failure_keeps_original_message_and_cause(
    isolated_application_storage, tmp_path, store, monkeypatch, caplog
):
    storage = isolated_application_storage("refused-staging-failed")
    document = deepcopy(DOCUMENT)
    document["digest"] = "0" * 64
    workbook = tmp_path / "refused.xlsx"
    write_workbook(workbook, document)
    before = files_under(storage)
    store_before = files_under(store)

    def fail(*args):
        raise OSError("injected receipt failure")

    monkeypatch.setattr(exchange.os, "replace", fail)
    with pytest.raises(ValueError) as error:
        ImportService().import_project_excel(ImportProjectExcelOptions(workbook, store_dir=store))
    assert str(error.value) == "Package digest mismatch"
    assert isinstance(error.value.__cause__, OSError)
    assert "receipt was not staged" in caplog.text
    assert files_under(storage) == before
    assert files_under(store) == store_before

"""Headless CLI regression tests using disposable catalogs and real OPS data."""

from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

import cli_sas
from services.result_package import digest
from tests.services.test_exchange_receipt import files_under, make_store
from tests.services.test_import_package import write_workbook

ROOT = Path(__file__).resolve().parents[1]
WORKBOOK = ROOT / "tests/resources/result_package/ops-pilot-v0.xlsx"
DOCUMENT = json.loads(WORKBOOK.with_suffix(".json").read_bytes())


@pytest.fixture
def store(tmp_path):
    return make_store(tmp_path / "store")


def arguments(tmp_path, store, source=WORKBOOK):
    return [
        "import",
        str(source),
        "--data-root",
        str(tmp_path / "data"),
        "--project",
        "CLI Pilot",
        "--result-set",
        "DES",
        "--store",
        str(store),
    ]


def run_cli(args, cwd, **extra_env):
    environment = os.environ.copy()
    environment.update(PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1", **extra_env)
    return subprocess.run(
        [sys.executable, "-m", "cli_sas", *args],
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_preview_is_read_only_and_capabilities_are_headless(tmp_path):
    before = files_under(tmp_path)
    for command in (["capabilities"], ["preview", str(WORKBOOK)]):
        result = run_cli(command, tmp_path, SIP_PROJECT_STORE=str(tmp_path / "invalid-store"))
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        if command[0] == "preview":
            assert output["can_import"]
            assert output["result_sets_count"] == 1
            assert output["stories_count"] == 13
            assert output["package_version"] == "rps.result-package.v0"
            assert output["digest_state"] == "verified"
    assert files_under(tmp_path) == before
    result = run_cli(["preview", str(tmp_path / "missing.xlsx")], tmp_path)
    assert result.returncode == 1
    assert not json.loads(result.stdout)["can_import"]


@pytest.mark.parametrize("option", ["--data-root", "--project", "--result-set", "--store"])
def test_required_options_have_no_environment_fallback(tmp_path, store, option):
    args = arguments(tmp_path, store)
    index = args.index(option)
    del args[index : index + 2]
    result = run_cli(args, tmp_path, SIP_PROJECT_STORE=str(store))
    assert result.returncode == 2
    assert option in result.stderr
    assert not (tmp_path / "data").exists()
    assert not (store / "staging").exists()


def test_import_real_workbook_stages_receipt_and_uses_explicit_root(tmp_path, store):
    result = run_cli(arguments(tmp_path, store), tmp_path, SIP_PROJECT_STORE="invalid")
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    receipt = json.loads(Path(output["path"]).read_bytes())
    assert output["receipt"] == receipt
    assert output["outcome"] == receipt["outcome"] == "complete"
    assert receipt["rps_project"]["name"] == output["project_name"] == "CLI Pilot"
    assert receipt["rps_project"]["slug"] == output["project_slug"] == "cli-pilot"
    assert [row["name"] for row in receipt["result_sets"]] == ["DES"]
    assert receipt["rows"]["story_drifts"] == {"imported": 26, "skipped": 0}
    data = tmp_path / "data"
    assert (data / cli_sas.MARKER).is_file()
    assert (data / "catalog.db").is_file()
    database = data / "projects/cli-pilot/cli-pilot.db"
    with sqlite3.connect(database) as connection:
        assert connection.execute("select count(*) from story_drifts").fetchone()[0] == 26
    artifacts = list((store / "staging/artifacts").glob("*.xlsx"))
    assert len(artifacts) == 1
    assert artifacts[0].read_bytes() == WORKBOOK.read_bytes()
    # An owned root can accept another named project without touching the first.
    args = arguments(tmp_path, store)
    args[args.index("--project") + 1] = "Second Pilot"
    result = run_cli(args, tmp_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["project_slug"] == "second-pilot"
    # Existing service duplicate-set failures must never reuse an old success.
    result = run_cli(arguments(tmp_path, store), tmp_path)
    assert result.returncode == 1
    assert not result.stdout
    assert "error" in json.loads(result.stderr.splitlines()[-1])


@pytest.mark.parametrize("field", ["story_name", "load_case_name"])
def test_partial_outcome_is_read_from_receipt(tmp_path, store, field, capsys):
    document = deepcopy(DOCUMENT)
    document["normalized_data"]["story_drifts"][0][field] = "Unknown synthetic name"
    document["digest"] = digest(document)
    workbook = tmp_path / "partial.xlsx"
    write_workbook(workbook, document)
    assert cli_sas.main(arguments(tmp_path, store, workbook)) == 3
    output = json.loads(capsys.readouterr().out)
    assert output["outcome"] == output["receipt"]["outcome"] == "partial"
    assert output["receipt"]["rows"]["story_drifts"] == {"imported": 25, "skipped": 1}


def test_service_refusal_is_reported_including_identical_retry(tmp_path, store, capsys):
    document = deepcopy(DOCUMENT)
    document["digest"] = "0" * 64
    workbook = tmp_path / "refused.xlsx"
    write_workbook(workbook, document)
    for _ in range(2):
        assert cli_sas.main(arguments(tmp_path, store, workbook)) == 1
        output = json.loads(capsys.readouterr().out)
        assert output["outcome"] == "refused"
        assert output["receipt"]["refusal"] == "Package digest mismatch"
        assert output["receipt"]["rps_project"] is None
    assert not (tmp_path / "data/catalog.db").exists()
    assert len(list((store / "staging/exchange").glob("*.json"))) == 1


def test_refusal_staging_failure_does_not_reuse_old_receipt(tmp_path, store, monkeypatch, capsys):
    document = deepcopy(DOCUMENT)
    document["digest"] = "0" * 64
    workbook = tmp_path / "refused.xlsx"
    write_workbook(workbook, document)
    assert cli_sas.main(arguments(tmp_path, store, workbook)) == 1
    assert json.loads(capsys.readouterr().out)["outcome"] == "refused"

    def fail(*args, **kwargs):
        raise OSError("Synthetic refusal staging failure")

    monkeypatch.setattr("services.import_service.stage_import_receipt", fail)
    assert cli_sas.main(arguments(tmp_path, store, workbook)) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "error" in json.loads(captured.err)


def test_missing_receipt_is_an_error(tmp_path, store, monkeypatch, capsys):
    monkeypatch.setattr("services.import_service.stage_import_receipt", lambda *a, **kw: None)
    assert cli_sas.main(arguments(tmp_path, store)) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "found 0" in json.loads(captured.err)["error"]


def test_legacy_workbook_uses_existing_import_services(tmp_path, store, capsys):
    document = deepcopy(DOCUMENT)
    del document["schema_version"]
    workbook = tmp_path / "legacy.xlsx"
    write_workbook(workbook, document)
    assert cli_sas.main(arguments(tmp_path, store, workbook)) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["receipt"]["package"]["schema_version"] is None
    assert output["outcome"] == "complete"


@pytest.mark.parametrize("option", ["--data-root", "--project", "--result-set", "--store"])
def test_empty_options_are_refused(tmp_path, store, option):
    args = arguments(tmp_path, store)
    args[args.index(option) + 1] = " "
    with pytest.raises(SystemExit) as error:
        cli_sas.main(args)
    assert error.value.code == 2
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("names", [[], ["MCE"], ["DES", "MCE"]])
def test_result_set_mismatch_is_refused_before_writes(tmp_path, store, capsys, names):
    document = deepcopy(DOCUMENT)
    document["result_sets"] = [{"name": name} for name in names]
    document["digest"] = digest(document)
    workbook = tmp_path / "mismatch.xlsx"
    write_workbook(workbook, document)
    assert cli_sas.main(arguments(tmp_path, store, workbook)) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "exactly one result set" in json.loads(captured.err)["error"]
    assert not (tmp_path / "data").exists()
    assert not (store / "staging").exists()


@pytest.mark.parametrize("marker", [None, "{}", "not json"])
def test_unowned_nonempty_root_is_untouched(tmp_path, store, capsys, marker):
    data = tmp_path / "data"
    data.mkdir()
    (data / "owner.txt").write_text("owner work", encoding="utf-8")
    if marker is not None:
        (data / cli_sas.MARKER).write_text(marker, encoding="utf-8")
    before = files_under(data)
    assert cli_sas.main(arguments(tmp_path, store)) == 1
    assert "Non-empty --data-root" in json.loads(capsys.readouterr().err)["error"]
    assert files_under(data) == before


def test_default_root_is_refused(tmp_path, store, capsys):
    args = arguments(tmp_path, store)
    args[args.index("--data-root") + 1] = str(ROOT / "data")
    assert cli_sas.main(args) == 1
    assert "default data directory" in json.loads(capsys.readouterr().err)["error"]


def test_invalid_store_does_not_create_database(tmp_path, capsys):
    assert cli_sas.main(arguments(tmp_path, tmp_path / "absent-store")) == 1
    assert "Invalid SIP project store" in json.loads(capsys.readouterr().err)["error"]
    assert not (tmp_path / "data").exists()


def test_storage_state_restored_and_staging_failure_not_success(
    tmp_path, store, monkeypatch, capsys
):
    from database import base, catalog_base

    previous = (base.PROJECTS_DIR, catalog_base._catalog_engine, catalog_base.CatalogSessionLocal)

    def fail(*args, **kwargs):
        raise OSError("Synthetic receipt failure")

    monkeypatch.setattr("services.import_service.stage_import_receipt", fail)
    assert cli_sas.main(arguments(tmp_path, store)) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "Import succeeded, but the receipt was not staged" in json.loads(captured.err)["error"]
    assert (
        base.PROJECTS_DIR,
        catalog_base._catalog_engine,
        catalog_base.CatalogSessionLocal,
    ) == previous

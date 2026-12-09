"""Offline SAS contract, target verification and isolated native process checks."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

import pytest

from rps_sas_launch import Launch, data_root, validate_contract, verify_store, workbook_bytes
from tests.services.test_exchange_receipt import files_under, make_store
from tests.test_cli_sas import DOCUMENT, ROOT, WORKBOOK, arguments, run_cli


def make_launch(
    directory: Path, *, receipt: bool = False, source: Path = WORKBOOK
) -> tuple[Path, dict]:
    directory.mkdir(parents=True)
    store = make_store(directory / "store")
    (store / "artifacts").mkdir()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    (store / "artifacts" / f"{digest}.xlsx").write_bytes(source.read_bytes())
    target = {"kind": "artifact", "id_or_digest": digest}
    if receipt:
        result = run_cli(arguments(directory, store, source), ROOT)
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        assert output["receipt"]["rows"]["story_drifts"] == {"imported": 26, "skipped": 0}
        staged = Path(output["path"])
        shutil.copyfile(staged, store / "exchange" / staged.name)
        target = {"kind": "rps.import-receipt.v1", "id_or_digest": staged.stem}
    doc = {
        "schema_version": "sas.launch-context.v1",
        "instance_id": "i_test",
        "workspace_id": "w_test",
        "workspace_path": str(directory.resolve()),
        "resolution_d5": "1" * 64,
        "app_id": "opaque_rps_binding",
        "root": str(ROOT),
        "interpreter": sys.executable,
        "store_path": str(store),
        "store_identity": json.loads((store / "project.json").read_bytes())["identity"],
        "target": target,
        "target_source": "completed-step" if receipt else "verified-artifact",
        "ports": {},
        "created_utc": "2026-11-24T00:00:00Z",
    }
    if receipt:
        doc["target_path"] = str(directory / "data")
    path = directory / "context.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path, doc


def environment() -> dict:
    return {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)]),
        "PYTHONDONTWRITEBYTECODE": "1",
        "QT_QPA_PLATFORM": "offscreen",
    }


def command(name: str, path: Path) -> subprocess.CompletedProcess:
    descriptor = json.loads((ROOT / "sas.app.json").read_bytes())["launch"]
    block = descriptor if name == "open" else descriptor[name]
    values = {"python": sys.executable, "launch_context": str(path)}
    return subprocess.run(
        [arg.format_map(values) for arg in block["argv"]],
        cwd=ROOT,
        env=environment(),
        capture_output=True,
        text=True,
        timeout=40,
    )


def probe(path: Path) -> dict:
    result = command("readiness", path)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    validate_contract(report, "sas.readiness.v1")
    return report


def test_probe_exact_stdout_and_wrong_instance(tmp_path):
    path, doc = make_launch(tmp_path / "job")
    launch = Launch.read(path)
    assert probe(path)["state"] == "starting"
    launch.write(launch.report("running", target=doc["target"]))
    assert probe(path)["target"] == doc["target"]
    foreign_path, foreign_doc = make_launch(tmp_path / "other")
    foreign_doc["instance_id"] = "another_instance"
    foreign_path.write_text(json.dumps(foreign_doc))
    foreign = Launch.read(foreign_path)
    foreign.write(foreign.report("running", target=foreign_doc["target"]))
    (launch.state_dir / "state.json").write_bytes((foreign.state_dir / "state.json").read_bytes())
    assert probe(path)["state"] == "unknown"


def test_mismatch_stale_state_and_direct_stop(tmp_path):
    path, _ = make_launch(tmp_path / "job")
    launch = Launch.read(path)
    wrong = {"kind": "artifact", "id_or_digest": "f" * 64}
    launch.write(launch.report("running", target=wrong))
    assert probe(path)["state"] == "failed"
    assert probe(path)["target"] == wrong
    state = json.loads((launch.state_dir / "state.json").read_bytes())
    state["updated"] = 0
    (launch.state_dir / "state.json").write_text(json.dumps(state))
    assert probe(path)["state"] == "unknown"
    result = command("stop", path)
    assert result.returncode != 0
    assert not result.stdout
    assert "sas down rps" in result.stderr


@pytest.mark.parametrize(
    "fault", ["date", "missing-target", "checkout", "interpreter", "ports", "unknown"]
)
def test_invalid_context_is_refused_without_state(tmp_path, fault):
    path, doc = make_launch(tmp_path / "job")
    if fault == "date":
        doc["created_utc"] = "2026-02-30T25:00:00Z"
    elif fault == "missing-target":
        del doc["target"]
    elif fault == "checkout":
        doc["root"] = str(tmp_path)
    elif fault == "interpreter":
        doc["interpreter"] = str(tmp_path / "python.exe")
    elif fault == "ports":
        doc["ports"] = {"default": 8000}
    else:
        doc["unexpected"] = True
    path.write_text(json.dumps(doc))
    result = command("open", path)
    assert result.returncode != 0 and result.stderr
    assert not (path.parent / ".rps").exists()


@pytest.mark.parametrize(
    "fault", ["wrong-kind", "missing-workbook", "substituted", "store", "companion"]
)
def test_target_refusals(tmp_path, fault):
    path, doc = make_launch(tmp_path / "job")
    artifact = Path(doc["store_path"]) / "artifacts" / f"{doc['target']['id_or_digest']}.xlsx"
    if fault == "wrong-kind":
        doc["target"]["kind"] = "ops.run-record.v1"
    elif fault == "missing-workbook":
        artifact.unlink()
    elif fault == "substituted":
        artifact.write_bytes(b"substituted workbook")
    elif fault == "store":
        doc["store_identity"] = "f" * 64
    else:
        doc["target_inputs"] = {"companion": {"path": str(artifact), "raw_sha256": "f" * 64}}
    path.write_text(json.dumps(doc))
    assert command("open", path).returncode == 1
    expected = "needs-input" if fault == "missing-workbook" else "failed"
    assert probe(path)["state"] == expected
    assert not (ROOT / "data" / "projects" / "cli-pilot").exists()


@pytest.mark.parametrize(
    "fault",
    [
        "no-root",
        "escaped-root",
        "marker",
        "missing-db",
        "bad-d5",
        "project",
        "set",
        "partial",
        "rows",
        "receipt-date",
        "view-load",
    ],
)
def test_receipt_refusals(tmp_path, fault):
    path, doc = make_launch(tmp_path / "job", receipt=True)
    root = Path(doc["target_path"])
    receipt_path = Path(doc["store_path"]) / "exchange" / f"{doc['target']['id_or_digest']}.json"
    if fault == "no-root":
        del doc["target_path"]
    elif fault == "escaped-root":
        doc["target_path"] = str(tmp_path)
    elif fault == "marker":
        (root / ".rps-cli-import.json").write_text("{}")
    elif fault == "missing-db":
        (root / "projects/cli-pilot/cli-pilot.db").unlink()
    elif fault == "bad-d5":
        receipt_path.write_text("{}")
    elif fault in {"project", "set"}:
        with sqlite3.connect(root / "projects/cli-pilot/cli-pilot.db") as connection:
            table = "projects" if fault == "project" else "result_sets"
            connection.execute(f"update {table} set name = 'Different'")
    elif fault == "view-load":
        with sqlite3.connect(root / "projects/cli-pilot/cli-pilot.db") as connection:
            connection.execute("drop table comparison_sets")
    else:
        from services.exchange_receipt import d5_bytes, d5_digest

        receipt = json.loads(receipt_path.read_bytes())
        if fault == "partial":
            receipt["outcome"] = "partial"
        elif fault == "rows":
            receipt["rows"]["story_drifts"]["imported"] = -1
        else:
            receipt["created_utc"] = "2026-02-30T00:00:00Z"
        digest = d5_digest(receipt)
        receipt_path.with_name(f"{digest}.json").write_bytes(d5_bytes(receipt))
        doc["target"]["id_or_digest"] = digest
    path.write_text(json.dumps(doc))
    before = files_under(root)
    assert command("open", path).returncode == 1
    assert probe(path)["state"] in {"needs-input", "failed"}
    assert files_under(root) == before


@pytest.mark.parametrize(
    "mutation", ["no-reason", "no-target", "window-url", "invalid-port", "bad-date"]
)
def test_schema_conditionals_and_date_time(tmp_path, mutation):
    path, doc = make_launch(tmp_path / "job")
    launch = Launch.read(path)
    report = launch.report("running", target=doc["target"])
    name = "sas.readiness.v1"
    if mutation == "no-reason":
        report["state"] = "failed"
    elif mutation == "no-target":
        del report["target"]
    elif mutation == "window-url":
        report["url"] = "http://127.0.0.1:8000"
    else:
        report, name = doc, "sas.launch-context.v1"
        if mutation == "invalid-port":
            report["ports"] = {"default": 65536}
        else:
            report["created_utc"] = "2026-02-30T00:00:00Z"
    with pytest.raises(ValueError):
        validate_contract(report, name)


def test_verified_snapshot_and_data_root(tmp_path):
    path, doc = make_launch(tmp_path / "job")
    launch = Launch.read(path)
    store = verify_store(launch)
    assert workbook_bytes(store, doc["target"]["id_or_digest"]) == WORKBOOK.read_bytes()
    assert data_root(launch) == launch.state_dir / "data"


def wait_file(path: Path, process: subprocess.Popen) -> dict:
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if path.exists():
            return json.loads(path.read_bytes())
        if process.poll() is not None:
            stdout, stderr = process.communicate()
            pytest.fail(f"Native test process exited {process.returncode}: {stdout}\n{stderr}")
        time.sleep(0.05)
    pytest.fail(f"Native test process did not produce {path.name}")


def test_two_native_jobs_same_checkout_are_isolated(tmp_path):
    from services.result_package import digest
    from tests.services.test_import_package import write_workbook

    document = deepcopy(DOCUMENT)
    document["project"]["description"] = "Second isolated job workbook"
    document["digest"] = digest(document)
    second_workbook = tmp_path / "second.xlsx"
    write_workbook(second_workbook, document)
    jobs = [
        make_launch(tmp_path / "a", receipt=True),
        make_launch(tmp_path / "b", receipt=True, source=second_workbook),
    ]
    checkout_before = files_under(ROOT / "data")
    snapshots = [files_under(Path(doc["target_path"])) for _, doc in jobs]
    stores = [files_under(Path(doc["store_path"])) for _, doc in jobs]
    processes = []
    try:
        for path, _ in jobs:
            processes.append(
                subprocess.Popen(
                    [sys.executable, "-m", "tests.gui.test_sas_launch", str(path), "hold"],
                    cwd=ROOT,
                    env=environment(),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            )
        reports = [
            wait_file(path.parent / "observed.json", process)
            for (path, _), process in zip(jobs, processes)
        ]
        assert reports[0]["project_id"] == reports[1]["project_id"] == 1
        assert reports[0]["selected"] == reports[1]["selected"] == 1
        assert reports[0]["db"] != reports[1]["db"]
        for (path, doc), report in zip(jobs, reports):
            assert probe(path)["target"] == doc["target"]
            assert Path(report["settings"]).is_relative_to(path.parent)
            assert Path(report["log"]).is_relative_to(path.parent)
            assert Path(report["settings"]).is_file()
            assert Path(report["log"]).is_file()
            assert report["ports"] == {}
        (jobs[0][0].parent / "close.request").write_text("close")
        processes[0].communicate(timeout=20)
        assert processes[0].returncode == 0
        assert probe(jobs[0][0])["state"] == "stopped"
        assert probe(jobs[1][0])["state"] == "running"
        (jobs[1][0].parent / "close.request").write_text("close")
        processes[1].communicate(timeout=20)
        assert processes[1].returncode == 0
        assert files_under(ROOT / "data") == checkout_before
        for (_, doc), snapshot, store in zip(jobs, snapshots, stores):
            assert files_under(Path(doc["target_path"])) == snapshot
            assert files_under(Path(doc["store_path"])) == store
    finally:
        for (path, _), process in zip(jobs, processes):
            (path.parent / "close.request").write_text("close")
            try:
                process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()  # Only our disposable offscreen test child.
                process.communicate()

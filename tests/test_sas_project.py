"""SAS project level: declaration, identify, context, busy lease, summary and suite channel.

Every data root is a disposable CLI import; nothing touches data/ in the checkout.
"""

import hashlib
import http.server
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

from rps_sas_hub import ACTIVATE_TIMEOUT, HubClient, HubUnavailable, body_sha256, hub_mac
import rps_sas_launch
from rps_sas_launch import NeedsInput, read_json, validate_contract
from rps_sas_project import identify, read_context, verify_target
from tests.services.test_exchange_receipt import files_under
from tests.test_cli_sas import ROOT
from utils.editor_lease import LEASE_FILE, EditorBusy, EditorLease

FIXTURES = ROOT / "tests/fixtures/sas"
PROJECT_ID = "6b0d6f4e-2c1a-4f7e-9d3b-8a5c2e1f0d9a"
TARGET = {"kind": "rps.project", "id_or_digest": "cli-pilot"}


def environment() -> dict:
    return {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)]),
        "PYTHONDONTWRITEBYTECODE": "1",
        "QT_QPA_PLATFORM": "offscreen",
    }


def declared(family: str, **values) -> list[str]:
    declaration = json.loads((ROOT / "sas.project.json").read_bytes())
    block = {
        "identify": declaration["identify"],
        "open": declaration["launch"],
        "readiness": declaration["launch"]["readiness"],
        "stop": declaration["launch"]["stop"],
        "summary": declaration["summary"],
    }[family]
    return [arg.format(python=sys.executable, **values) for arg in block["argv"]]


def run(family: str, timeout: int = 60, **values) -> subprocess.CompletedProcess:
    return subprocess.run(
        declared(family, **values),
        cwd=ROOT,
        env=environment(),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def make_context(directory: Path, data_root: Path, **changes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema_version": "sas.project-launch-context.v1",
        "instance_id": "i_live",
        "project_id": PROJECT_ID,
        "project_name": "Portal",
        "store_path": str(directory / "store"),
        "store_identity": "a" * 64,
        "app_id": "rps",
        "root": str(ROOT),
        "interpreter": sys.executable,
        "target": dict(TARGET),
        "locator": str(data_root / "projects" / "cli-pilot"),
        "catalogue": str(data_root),
        "ports": {},
        "hub": str(directory / "i_live.hub.json"),
        "created_utc": "2026-12-09T22:00:00Z",
        **changes,
    }
    path = directory / "i_live.context.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def readiness(path: Path) -> dict:
    result = run("readiness", project_context=str(path))
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    validate_contract(report, "sas.readiness.v1")
    return report


# -- declaration and identify -----------------------------------------------------------


def test_vendored_project_contracts_match_their_provenance():
    sources = [
        source
        for source in FIXTURES.glob("*.source")
        if "commit: 9aa58651b8a7d58a28543de47df39f830863619d" in source.read_text(encoding="utf-8")
    ]
    assert len(sources) == 9
    for source in sources:
        raw = source.with_suffix("").read_bytes()
        assert f"raw_sha256: {hashlib.sha256(raw).hexdigest()}" in source.read_text(
            encoding="utf-8"
        )


def test_declaration_matches_schema_and_placeholder_families():
    declaration = read_json(ROOT / "sas.project.json")
    validate_contract(declaration, "sas.project-app.v1")
    assert declaration["app"] == json.loads((ROOT / "sas.app.json").read_bytes())["app"]

    def names(argv):
        return {m for arg in argv for m in re.findall(r"\{([\w.-]+)\}", arg)}

    assert names(declaration["identify"]["argv"]) == {"python", "locator"}
    for block in (
        declaration["launch"],
        *(declaration["launch"][k] for k in ("readiness", "stop")),
    ):
        assert names(block["argv"]) == {"python", "project_context"}
    assert names(declaration["summary"]["argv"]) == {"python", "summary_request"}
    assert declaration["summary"]["accepts"] == [{"kind": "native", "schema_version": None}]


def test_identify_is_read_only_and_canonical(data_root):
    before = files_under(data_root)
    result = run("identify", locator=str(data_root / "projects" / "cli-pilot"))
    assert result.returncode == 0, result.stderr
    identity = json.loads(result.stdout)
    validate_contract(identity, "sas.native-identity.v1")
    assert identity == {
        "schema_version": "sas.native-identity.v1",
        "target": TARGET,
        "catalogue": str(data_root),
        "name": "CLI Pilot",
    }
    # A non-canonical spelling of the same folder gives the same identity.
    spelled = data_root / "projects" / ".." / "projects" / "cli-pilot"
    assert identify(str(spelled)) == identity
    assert files_under(data_root) == before
    assert not (data_root / LEASE_FILE).exists()


@pytest.mark.parametrize(
    "fault, reason",
    [
        ("relative", "must be an absolute"),
        ("missing", "not found \\(missing or moved\\)"),
        ("not-a-project", "is not a <data root>"),
        ("no-row", "has no project 'cli-pilot'"),
        ("moved-db", "Project database missing or moved"),
        ("other-project", "does not hold project 'CLI Pilot'"),
    ],
)
def test_identify_refusals(data_root, fault, reason):
    locator = data_root / "projects" / "cli-pilot"
    database = locator / "cli-pilot.db"
    if fault == "relative":
        locator = Path("projects/cli-pilot")
    elif fault == "missing":
        locator = data_root / "projects" / "elsewhere"
    elif fault == "not-a-project":
        locator = data_root
    elif fault == "no-row":
        with sqlite3.connect(data_root / "catalog.db") as connection:
            connection.execute("delete from projects")
    elif fault == "moved-db":
        database.rename(database.with_name("moved.db"))
    else:
        with sqlite3.connect(database) as connection:
            connection.execute("update projects set name = 'Another'")
    before = files_under(data_root)
    with pytest.raises(NeedsInput, match=reason):
        identify(str(locator))
    assert files_under(data_root) == before


def test_declared_identify_refusal_prints_nothing_on_stdout(data_root):
    result = run("identify", locator=str(data_root / "projects" / "absent"))
    assert result.returncode == 1 and not result.stdout
    assert "RPS identify refused: RPS project folder not found" in result.stderr


# -- project launch context --------------------------------------------------------------


def test_context_matches_schema_and_reads(data_root, tmp_path):
    path = make_context(tmp_path / "state", data_root)
    validate_contract(read_json(path), "sas.project-launch-context.v1")
    launch = read_context(path)
    assert launch.state_dir == path.resolve().parent / "rps-ui" / "i_live"
    assert verify_target(launch) == (data_root, "CLI Pilot")
    assert not launch.state_dir.exists()


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"unexpected": True}, "Unknown field"),
        ({"schema_version": "sas.launch-context.v1"}, "Invalid constant"),
        ({"target": {"kind": "rps.import-receipt.v1", "id_or_digest": "x"}}, "target kind"),
        ({"ports": {"default": 41001}}, "do not allocate ports"),
        ({"catalogue": None}, "must name it"),
        ({"root": "C:\\elsewhere"}, "checkout or interpreter"),
        ({"created_utc": "2026-02-30T00:00:00Z"}, "day is out of range"),
    ],
)
def test_context_refusals(data_root, tmp_path, change, reason):
    path = make_context(tmp_path / "state", data_root, **change)
    with pytest.raises(ValueError, match=reason):
        read_context(path)


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"catalogue": "C:\\another-data-root"}, "differs from the launch catalogue"),
        ({"target": {"kind": "rps.project", "id_or_digest": "other"}}, "now opens 'cli-pilot'"),
    ],
)
def test_target_must_still_be_what_the_locator_opens(data_root, tmp_path, change, reason):
    launch = read_context(make_context(tmp_path / "state", data_root, **change))
    with pytest.raises(NeedsInput, match=reason):
        verify_target(launch)


def test_readiness_states_and_direct_stop(data_root, tmp_path, monkeypatch):
    path = make_context(tmp_path / "state", data_root)
    assert readiness(path)["state"] == "starting"
    launch = read_context(path)
    launch.write(launch.report("running", target=TARGET))
    assert readiness(path)["target"] == TARGET
    # A read refused during the window's rename (\\wsl.localhost) is retried.
    refusals = iter([PermissionError("renaming"), PermissionError("renaming")])
    original = rps_sas_launch.read_json

    def flaky(file):
        if file.name == "state.json" and (refusal := next(refusals, None)):
            raise refusal
        return original(file)

    monkeypatch.setattr(rps_sas_launch, "read_json", flaky)
    assert read_context(path).readiness()["target"] == TARGET
    monkeypatch.undo()
    other = {"kind": "rps.project", "id_or_digest": "other"}
    launch.write(launch.report("running", target=other))
    assert readiness(path)["state"] == "failed"
    result = run("stop", project_context=str(path))
    assert result.returncode == 1 and not result.stdout
    assert "sas down rps" in result.stderr


@pytest.mark.parametrize("fault", ["moved-db", "busy"])
def test_open_distinguishes_a_moved_database_from_an_occupied_editor(data_root, tmp_path, fault):
    path = make_context(tmp_path / "state", data_root)
    standalone = None
    if fault == "moved-db":
        database = data_root / "projects/cli-pilot/cli-pilot.db"
        database.rename(database.with_name("moved.db"))
    else:
        standalone = EditorLease(data_root, exclusive=False)
    try:
        result = run("open", project_context=str(path))
    finally:
        if standalone:
            standalone.release()
    assert result.returncode == 1
    report = readiness(path)
    assert report["state"] == "needs-input"
    expected = (
        "Project database missing or moved" if fault == "moved-db" else "Busy - owner unknown"
    )
    assert report["reason"].startswith(expected), report
    assert not (data_root / "logs").exists()  # refused before any storage or GUI binding


# -- editor lease ------------------------------------------------------------------------


def test_editor_lease_shared_by_standalone_and_exclusive_for_a_project_session(tmp_path):
    first = EditorLease(tmp_path, exclusive=False)
    second = EditorLease(tmp_path, exclusive=False)  # two standalone windows coexist
    with pytest.raises(EditorBusy, match="Busy - owner unknown"):
        EditorLease(tmp_path, exclusive=True)
    first.release()
    second.release()
    session = EditorLease(tmp_path, exclusive=True)
    with pytest.raises(EditorBusy, match="SAS project session"):
        EditorLease(tmp_path, exclusive=False)
    with pytest.raises(EditorBusy):
        EditorLease(tmp_path, exclusive=True)
    session.release()
    EditorLease(tmp_path, exclusive=True).release()


# -- summary -----------------------------------------------------------------------------


def summary_request(directory: Path, data_root: Path, rows: int = 1000, **source) -> Path:
    request = {
        "schema_version": "sas.summary-request.v1",
        "source": {
            "kind": "native",
            "locator": str(data_root / "projects" / "cli-pilot"),
            "target": dict(TARGET),
            **source,
        },
        "limits": {"rows": rows, "points": 5000},
    }
    path = directory / "summary-request.json"
    path.write_text(json.dumps(request), encoding="utf-8")
    return path


def test_summary_projects_result_sets_cases_and_story_results_with_units(data_root, tmp_path):
    before = files_under(data_root)
    result = run("summary", summary_request=str(summary_request(tmp_path, data_root)))
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    validate_contract(document, "sas.summary.v1")
    assert document["source"]["kind"] == "native" and document["source"]["target"] == TARGET
    facts = {fact["label"]: fact["value"] for fact in document["facts"]}
    assert facts == {
        "Project": "CLI Pilot",
        "Stories": 13,
        "Load cases": 1,
        "Result sets": 1,
        "Comparison sets": 0,
    }
    tables = {table["name"]: table for table in document["tables"]}
    assert tables["Result sets"]["rows"] == [{"name": "DES", "analysis": "NLTHA"}]
    drifts = tables["DES - Story Drifts [%] - X Direction"]
    assert [(c["label"], c["unit"]) for c in drifts["columns"]] == [
        ("Story", None),
        ("TH01", "%"),
        ("Avg", "%"),
        ("Max", "%"),
        ("Min", "%"),
    ]
    assert len(drifts["rows"]) == 13
    # RPS caches drift ratios; its display unit is % (multiplier 100).
    with sqlite3.connect(data_root / "projects/cli-pilot/cli-pilot.db") as connection:
        cached = json.loads(
            connection.execute(
                "select c.results_matrix from global_results_cache c join stories s "
                "on s.id = c.story_id where c.result_type = 'Drifts' and s.name = 'L01'"
            ).fetchone()[0]
        )
    row = next(row for row in drifts["rows"] if row["story"] == "L01")
    assert row["lc1"] == pytest.approx(cached["TH01_X"] * 100)
    assert files_under(data_root) == before


def test_summary_honours_the_row_limit(data_root, tmp_path):
    result = run("summary", summary_request=str(summary_request(tmp_path, data_root, rows=2)))
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    assert all(len(table["rows"]) <= 2 for table in document["tables"])
    facts = {fact["label"]: fact["value"] for fact in document["facts"]}
    assert facts["Stories rows omitted"] == 11
    assert facts["DES - Story Drifts [%] - X Direction rows omitted"] == 11


@pytest.mark.parametrize("fault", ["record", "target", "extra"])
def test_summary_refusals(data_root, tmp_path, fault):
    if fault == "record":
        path = tmp_path / "request.json"
        path.write_text(
            json.dumps(
                {
                    "schema_version": "sas.summary-request.v1",
                    "source": {
                        "kind": "record",
                        "path": "C:\\store\\records\\x.json",
                        "sha256": "a" * 64,
                        "schema_version": "rps.import-receipt.v1",
                    },
                    "limits": {"rows": 10, "points": 10},
                }
            )
        )
        reason = "only its native project, not a record"
    elif fault == "target":
        path = summary_request(
            tmp_path, data_root, target={"kind": "rps.project", "id_or_digest": "x"}
        )
        reason = "opens another project"
    else:
        path = summary_request(tmp_path, data_root, unexpected=True)
        reason = "No schema alternative matched|Not exactly one"
    result = run("summary", summary_request=str(path))
    assert result.returncode == 1 and not result.stdout
    assert re.search(reason, result.stderr), result.stderr


# -- suite channel -----------------------------------------------------------------------


VECTOR = json.loads((FIXTURES / "hub-mac-vector.json").read_bytes())


def test_hub_mac_matches_shared_vector():
    request, reply = VECTOR["request"], VECTOR["reply"]
    ids = (VECTOR["instance_id"], VECTOR["generation"])
    assert body_sha256(request["body"].encode()) == request["body_sha256"]
    assert body_sha256(reply["body"].encode()) == reply["body_sha256"]
    assert (
        hub_mac(
            VECTOR["key"],
            "sas-hub-request",
            *ids,
            request["method"],
            request["path"],
            VECTOR["nonce"],
            request["body_sha256"],
        )
        == request["mac"]
    )
    assert (
        hub_mac(
            VECTOR["key"],
            "sas-hub-reply",
            *ids,
            VECTOR["nonce"],
            reply["status"],
            reply["body_sha256"],
        )
        == reply["mac"]
    )


class FakeHub:
    """A loopback stand-in for SAS's suite channel with controllable misbehaviour."""

    def __init__(self, sidecar: Path, instance: str = "i_live"):
        self.instance, self.key, self.generation = instance, "1" * 64, "g-1"
        self.mode, self.requests, self.activations = "ok", [], []
        hub = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):  # noqa: N802
                hub.answer(self, b"")

            def do_POST(self):  # noqa: N802
                hub.answer(self, self.rfile.read(int(self.headers["Content-Length"])))

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.sidecar = sidecar
        self.sidecar.parent.mkdir(parents=True, exist_ok=True)
        self.write_sidecar()

    def write_sidecar(self):
        self.sidecar.write_text(
            json.dumps(
                {
                    "schema_version": "sas.hub-credential.v1",
                    "instance_id": self.instance,
                    "endpoint": f"http://127.0.0.1:{self.server.server_port}",
                    "generation": self.generation,
                    "key": self.key,
                }
            )
        )
        validate_contract(read_json(self.sidecar), "sas.hub-credential.v1")

    def restart(self):
        self.key, self.generation = "2" * 64, "g-2"
        self.write_sidecar()

    def members(self):
        return {
            "schema_version": "sas.hub-members.v1",
            "project_id": PROJECT_ID,
            "project_name": "Portal",
            "roster_revision": 3,
            "members": [
                {
                    "member_id": "m-ops",
                    "app": "ops",
                    "state": "stopped",
                    "reason": "Not started",
                    "surface": "window",
                    "current": False,
                },
                {
                    "member_id": "m-rps",
                    "app": "rps",
                    "state": "running",
                    "reason": None,
                    "surface": "window",
                    "current": True,
                },
                {
                    "member_id": "m-vla",
                    "app": "vla",
                    "state": "running",
                    "reason": None,
                    "surface": "web",
                    "current": False,
                },
            ],
        }

    def answer(self, handler, body):
        headers = {
            name: handler.headers.get(name)
            for name in ("SAS-Hub-Instance", "SAS-Hub-Generation", "SAS-Hub-Nonce", "SAS-Hub-MAC")
        }
        self.requests.append(
            {
                "path": handler.path,
                "headers": {name.lower(): value for name, value in handler.headers.items()},
            }
        )
        nonce = headers["SAS-Hub-Nonce"]
        expected = hub_mac(
            self.key,
            "sas-hub-request",
            self.instance,
            self.generation,
            handler.command,
            handler.path,
            nonce,
            body_sha256(body),
        )
        if self.mode == "reject" or headers["SAS-Hub-Generation"] != self.generation:
            status, reply = 401, b'{"error":"generation"}'
        elif headers["SAS-Hub-MAC"] != expected or handler.headers.get("Origin"):
            status, reply = 403, b'{"error":"mac"}'
        elif handler.path == "/hub/v1/members":
            status, reply = 200, json.dumps(self.members()).encode()
        else:
            command = json.loads(body)
            self.activations.append(command)
            outcome = {"m-vla": ("url", "http://127.0.0.1:41001/projects/1")}.get(
                command["member_id"], ("starting", None)
            )
            status, reply = (
                200,
                json.dumps(
                    {
                        "schema_version": "sas.hub-activation.v1",
                        "command_id": command["command_id"],
                        "outcome": outcome[0],
                        "url": outcome[1],
                        "reason": None,
                    }
                ).encode(),
            )
        mac = hub_mac(
            self.key,
            "sas-hub-reply",
            self.instance,
            self.generation,
            nonce,
            status,
            body_sha256(reply),
        )
        if self.mode == "tamper":
            mac = "0" * 64
        elif self.mode == "tamper-body":
            reply = reply.replace(b"Portal", b"Forged")
        handler.send_response(status)
        handler.send_header("SAS-Hub-MAC", mac)
        handler.send_header("Content-Length", str(len(reply)))
        handler.end_headers()
        handler.wfile.write(reply)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake_hub(tmp_path):
    hub = FakeHub(tmp_path / "state" / "i_live.hub.json")
    yield hub
    hub.close()


def test_hub_client_lists_and_activates_with_verified_macs(fake_hub):
    client = HubClient(fake_hub.sidecar, "i_live", PROJECT_ID)
    timeouts, opener = [], client._opener
    client._opener = SimpleNamespace(
        open=lambda request, timeout: timeouts.append(timeout)
        or opener.open(request, timeout=timeout)
    )
    members = client.members()
    assert [m["app"] for m in members["members"]] == ["ops", "rps", "vla"]
    activation = client.activate("m-vla", members["roster_revision"], "c-1")
    assert activation["outcome"] == "url" and activation["url"].startswith("http://127.0.0.1:")
    assert fake_hub.activations == [
        {"member_id": "m-vla", "roster_revision": 3, "command_id": "c-1"}
    ]
    # Members poll briefly; activation waits for SAS to focus or start a window.
    assert timeouts == [3.0, ACTIVATE_TIMEOUT] and ACTIVATE_TIMEOUT > 5
    for request in fake_hub.requests:
        assert fake_hub.key not in json.dumps(request["headers"])  # the key is never sent
        assert "origin" not in request["headers"]
    assert len({r["headers"]["sas-hub-nonce"] for r in fake_hub.requests}) == 2


@pytest.mark.parametrize("mode", ["tamper", "tamper-body"])
def test_unverified_reply_means_sas_unavailable(fake_hub, mode):
    fake_hub.mode = mode
    with pytest.raises(HubUnavailable, match="SAS unavailable: reply failed verification"):
        HubClient(fake_hub.sidecar, "i_live", PROJECT_ID).members()


def test_generation_mismatch_rereads_the_sidecar_once(fake_hub):
    client = HubClient(fake_hub.sidecar, "i_live", PROJECT_ID)
    client.members()
    fake_hub.restart()  # SAS restarted: new generation and key in the sidecar
    assert client.members()["roster_revision"] == 3
    assert [r["headers"]["sas-hub-generation"] for r in fake_hub.requests] == ["g-1", "g-1", "g-2"]
    fake_hub.mode = "reject"
    with pytest.raises(HubUnavailable, match="credential refused after reread"):
        client.members()
    assert len(fake_hub.requests) == 5  # one reread, never a loop


def test_absent_or_foreign_sas_is_unavailable(fake_hub, tmp_path):
    with pytest.raises(HubUnavailable, match="another instance"):
        HubClient(fake_hub.sidecar, "i_other", PROJECT_ID).members()
    with pytest.raises(HubUnavailable, match="another project"):
        HubClient(fake_hub.sidecar, "i_live", "00000000-0000-0000-0000-000000000000").members()
    with pytest.raises(HubUnavailable, match="no usable hub credential"):
        HubClient(tmp_path / "missing.json", "i_live", PROJECT_ID).members()
    fake_hub.close()
    with pytest.raises(HubUnavailable, match="SAS unavailable"):
        HubClient(fake_hub.sidecar, "i_live", PROJECT_ID).members()

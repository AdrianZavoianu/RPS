"""SAS native launch adapter. Probe and stop deliberately import no Qt or database."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import tomllib
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "tests/fixtures/sas"
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
RECEIPT = "rps.import-receipt.v1"
MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@lru_cache(maxsize=1)
def build_identity() -> str:
    """Fingerprint the actual loaded checkout, including uncommitted source."""
    with (ROOT / "pyproject.toml").open("rb") as source:
        version = tomllib.load(source)["project"]["version"]
    digest = hashlib.sha256()
    for path in sorted((ROOT / "src").rglob("*.py")):
        digest.update(path.relative_to(ROOT).as_posix().encode("utf-8") + b"\0")
        digest.update(path.read_bytes())
    return f"rps {version} source-sha256:{digest.hexdigest()}"


class NeedsInput(ValueError):
    """A valid job lacks the saved data needed for this view."""


def _pairs(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _constant(value: str) -> None:
    raise ValueError(f"Non-finite JSON number: {value}")


def read_json(path: Path) -> Any:
    return json.loads(path.read_bytes(), object_pairs_hook=_pairs, parse_constant=_constant)


def validate_schema(value: Any, schema: dict, root: dict | None = None) -> None:
    """Validate the pinned contracts' keyword subset, including calendar dates.

    RPS has no JSON Schema dependency. Unknown keywords fail closed so a new
    upstream contract cannot silently bypass validation. No external refs/network.
    """
    root = schema if root is None else root
    supported = {
        "$schema",
        "$defs",
        "$ref",
        "title",
        "description",
        "discriminator",
        "default",
        "type",
        "properties",
        "patternProperties",
        "required",
        "additionalProperties",
        "items",
        "minItems",
        "maxItems",
        "minProperties",
        "anyOf",
        "oneOf",
        "allOf",
        "if",
        "then",
        "else",
        "not",
        "enum",
        "const",
        "pattern",
        "format",
        "minimum",
        "maximum",
    }
    if schema.keys() - supported:
        raise ValueError(f"Unsupported schema keywords: {schema.keys() - supported}")

    def valid(child: dict) -> bool:
        try:
            validate_schema(value, child, root)
        except ValueError:
            return False
        return True

    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/$defs/"):
            raise ValueError("Only local contract references are supported")
        validate_schema(value, root["$defs"][ref.split("/")[-1]], root)
    if "anyOf" in schema and not any(valid(child) for child in schema["anyOf"]):
        raise ValueError("No schema alternative matched")
    if "oneOf" in schema and sum(valid(child) for child in schema["oneOf"]) != 1:
        raise ValueError("Not exactly one schema alternative matched")
    for child in schema.get("allOf", []):
        validate_schema(value, child, root)
    if "not" in schema and valid(schema["not"]):
        raise ValueError("Forbidden value")
    if "if" in schema:
        branch = "then" if valid(schema["if"]) else "else"
        validate_schema(value, schema.get(branch, {}), root)
    types = {
        "object": dict,
        "array": list,
        "string": str,
        "boolean": bool,
        "null": type(None),
        "integer": int,
    }
    if schema.get("type") == "number":
        if type(value) not in (int, float):
            raise ValueError("Expected number")
    elif "type" in schema and type(value) is not types[schema["type"]]:
        raise ValueError(f"Expected {schema['type']}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError("Invalid enum value")
    if "const" in schema and value != schema["const"]:
        raise ValueError("Invalid constant")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise ValueError("Invalid string pattern")
        if "format" in schema:
            if schema["format"] != "date-time":
                raise ValueError("Unsupported format")
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("date-time must include timezone")
    if type(value) is int:
        if value < schema.get("minimum", value) or value > schema.get("maximum", value):
            raise ValueError("Number outside allowed range")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            raise ValueError("Too few items")
        if len(value) > schema.get("maxItems", len(value)):
            raise ValueError("Too many items")
        for item in value:
            validate_schema(item, schema.get("items", {}), root)
    if isinstance(value, dict):
        if set(schema.get("required", [])) - value.keys():
            raise ValueError("Missing required fields")
        if len(value) < schema.get("minProperties", 0):
            raise ValueError("Too few properties")
        for key, item in value.items():
            children = []
            if key in schema.get("properties", {}):
                children.append(schema["properties"][key])
            children.extend(
                child
                for pattern, child in schema.get("patternProperties", {}).items()
                if re.search(pattern, key)
            )
            if not children:
                additional = schema.get("additionalProperties", True)
                if additional is False:
                    raise ValueError(f"Unknown field: {key}")
                if isinstance(additional, dict):
                    children.append(additional)
            for child in children:
                validate_schema(item, child, root)


def validate_contract(value: dict, name: str) -> None:
    validate_schema(value, read_json(CONTRACTS / f"{name}.json"))


def contained(path: Path, parent: Path, *, exists: bool = True) -> Path:
    resolved = path.resolve(strict=exists)
    if resolved == parent or not resolved.is_relative_to(parent):
        raise ValueError(f"Path escapes its permitted root: {path}")
    return resolved


@dataclass(frozen=True)
class Launch:
    document: dict
    context_hash: str
    state_dir: Path

    @classmethod
    def read(cls, path: Path) -> Launch:
        raw = path.read_bytes()
        doc = json.loads(raw, object_pairs_hook=_pairs, parse_constant=_constant)
        validate_contract(doc, "sas.launch-context.v1")
        if (
            Path(doc["root"]).resolve() != ROOT
            or Path(doc["interpreter"]).resolve() != Path(sys.executable).resolve()
        ):
            raise ValueError("Context checkout or interpreter differs from this process")
        if doc["ports"]:
            raise ValueError("RPS native windows do not allocate ports")
        workspace = Path(doc["workspace_path"]).resolve(strict=True)
        if not workspace.is_dir():
            raise ValueError("Workspace is not a directory")
        state = contained(workspace / ".rps/launches" / doc["instance_id"], workspace, exists=False)
        return cls(doc, hashlib.sha256(raw).hexdigest(), state)

    def report(self, state: str, reason: str | None = None, target: dict | None = None) -> dict:
        result = {
            "schema_version": "sas.readiness.v1",
            "instance_id": self.document["instance_id"],
            "surface": "window",
            "build": build_identity(),
            "state": state,
        }
        if reason is not None:
            result["reason"] = reason
        if target is not None:
            result["target"] = target
        validate_contract(result, "sas.readiness.v1")
        return result

    def write(self, report: dict) -> None:
        validate_contract(report, "sas.readiness.v1")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.state_dir / "state.tmp"
        temporary.write_text(
            json.dumps(
                {"context_hash": self.context_hash, "updated": time.time(), "report": report}
            ),
            encoding="utf-8",
        )
        temporary.replace(self.state_dir / "state.json")

    def read_state(self) -> dict:
        for attempt in range(5):
            try:
                return read_json(self.state_dir / "state.json")
            except PermissionError:
                # A project launch keeps this folder on \\wsl.localhost, where a read
                # during the window's rename is refused; the next read sees the new file.
                if attempt == 4:
                    raise
                time.sleep(0.05)

    def readiness(self) -> dict:
        try:
            state = self.read_state()
            report = state["report"]
            validate_contract(report, "sas.readiness.v1")
            if (
                state["context_hash"] != self.context_hash
                or report["instance_id"] != self.document["instance_id"]
            ):
                raise ValueError("State belongs to another instance or context")
            if (
                report["state"] in {"running", "starting"}
                and not 0 <= time.time() - state["updated"] <= 10
            ):
                raise ValueError("No recent observation from the native window")
            if report["state"] == "running" and report.get("target") != self.document["target"]:
                return self.report(
                    "failed", "Visible target differs from the launch context", report.get("target")
                )
            return report
        except FileNotFoundError:
            return self.report("starting", "Waiting for the native window to load")
        except (OSError, ValueError, KeyError, TypeError) as error:
            return self.report("unknown", f"Unverifiable instance evidence: {error}")


def verify_store(launch: Launch) -> Path:
    doc = launch.document
    store = Path(doc["store_path"]).resolve(strict=True)
    pointer = read_json(contained(store / "project.json", store))
    if pointer != {"schema_version": "cgk.store.v1", "identity": doc["store_identity"]}:
        raise ValueError("Store identity does not match the context")
    identity = contained(store / "exchange" / f"{doc['store_identity']}.json", store)
    # CGK stores canonical D5 records. Project identity must be the witnessed bytes.
    if hashlib.sha256(identity.read_bytes()).hexdigest() != doc["store_identity"]:
        raise ValueError("Store identity record digest mismatch")
    if read_json(identity).get("schema_version") != "cgk.project-identity.v1":
        raise ValueError("Invalid store identity record")
    for witness in doc.get("target_inputs", {}).values():
        if hashlib.sha256(Path(witness["path"]).read_bytes()).hexdigest() != witness["raw_sha256"]:
            raise ValueError("Reviewed companion input changed")
    return store


def workbook_bytes(store: Path, digest: str) -> bytes:
    if not SHA256.fullmatch(digest):
        raise ValueError("Workbook target requires a lowercase SHA-256")
    path = contained(store / "artifacts" / f"{digest}.xlsx", store)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Published workbook SHA-256 mismatch")
    return raw


def data_root(launch: Launch) -> Path:
    doc = launch.document
    if doc["target"]["kind"] == "artifact":
        return launch.state_dir / "data"
    if doc["target"]["kind"] != RECEIPT:
        raise ValueError(f"Unsupported RPS target kind: {doc['target']['kind']}")
    if not doc.get("target_path"):
        raise NeedsInput("Receipt review requires the completed step's data root")
    workspace = Path(doc["workspace_path"]).resolve(strict=True)
    root = contained(Path(doc["target_path"]), workspace)
    if root.is_relative_to(workspace / ".sas") or root.is_relative_to(ROOT / "data"):
        raise ValueError("Receipt data root is not a job output directory")
    marker = read_json(contained(root / ".rps-cli-import.json", root))
    if marker != {"schema_version": "rps.cli-storage.v1", "data_root": str(root)}:
        raise ValueError("Receipt data root is not the witnessed CLI import root")
    contained(root / "catalog.db", root)
    return root


def validate_receipt_payload(receipt: dict, workbook: bytes) -> None:
    """Validate the RPS v1 envelope and its relationship to the loaded workbook."""
    from services.import_preview import workbook_document
    from services.result_package import is_legacy

    producer = receipt["producer"]
    if not isinstance(producer, dict) or set(producer) != {"app", "version", "commit"}:
        raise ValueError("Invalid receipt producer")
    if (
        producer["app"] != "rps"
        or not isinstance(producer["version"], str)
        or not producer["version"].strip()
    ):
        raise ValueError("Invalid receipt producer identity")
    commit = producer["commit"]
    if commit is not None and (
        not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit)
    ):
        raise ValueError("Invalid receipt producer commit")
    timestamp_schema = read_json(CONTRACTS / "sas.launch-context.v1.json")["properties"][
        "created_utc"
    ]
    validate_schema(receipt["created_utc"], timestamp_schema)
    if receipt["inputs"] != []:
        raise ValueError("RPS v1 receipts have no record inputs")
    rows = receipt["rows"]
    categories = {
        "story_drifts",
        "story_accelerations",
        "story_forces",
        "story_displacements",
        "absolute_maxmin_drifts",
        "quad_rotations",
        "wall_shears",
        "global_results_cache",
        "element_results_cache",
        "joint_results_cache",
    }
    if not isinstance(rows, dict) or set(rows) != categories:
        raise ValueError("Receipt row categories do not match v1")
    for count in rows.values():
        if (
            not isinstance(count, dict)
            or set(count) != {"imported", "skipped"}
            or any(type(n) is not int or n < 0 for n in count.values())
            or count["skipped"] != 0
        ):
            raise ValueError("Invalid complete receipt row counts")
    document = workbook_document(workbook)
    legacy = is_legacy(document)
    package = {
        "schema_version": None if legacy else document.get("schema_version"),
        "digest": None if legacy else document.get("digest"),
        "producer": document.get("producer"),
        "provenance": document.get("provenance"),
    }
    if receipt["package"] != package:
        raise ValueError("Receipt package differs from its workbook")
    expected = [receipt["refs"][0]]
    if package["digest"] is not None:
        expected.append(
            {
                "ref": {
                    "kind": "native",
                    "app": "rps",
                    "scheme": "result-package",
                    "id": None,
                    "digest": package["digest"],
                    "digest_contract": "rps-package-v0",
                },
                "relation": "corresponds",
            }
        )
    result = receipt["result_sets"][0]
    expected.append(
        {
            "ref": {
                "kind": "native",
                "app": "rps",
                "scheme": "result-set",
                "id": f"{receipt['rps_project']['slug']}/{result['name']}",
                "digest": None,
                "digest_contract": None,
            },
            "relation": "output",
        }
    )
    if receipt["refs"] != expected:
        raise ValueError("Receipt native references do not match its payload")


def load_receipt(launch: Launch, store: Path, root: Path) -> tuple[dict, bytes, Any]:
    """Verify the published receipt and its existing native project. Never import."""
    from services.exchange_receipt import d5_bytes, d5_digest
    from services.project_service import get_project_context, verify_receipt_selection

    digest = launch.document["target"]["id_or_digest"]
    if not SHA256.fullmatch(digest):
        raise ValueError("Receipt target requires a lowercase D5")
    path = contained(store / "exchange" / f"{digest}.json", store)
    raw = path.read_bytes()
    receipt = json.loads(raw, object_pairs_hook=_pairs, parse_constant=_constant)
    if d5_digest(receipt) != digest or d5_bytes(receipt) != raw:
        raise ValueError("Receipt D5 mismatch or noncanonical bytes")
    required = {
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
    if (
        not isinstance(receipt, dict)
        or set(receipt) != required
        or receipt["schema_version"] != RECEIPT
    ):
        raise ValueError("Invalid import receipt schema")
    if receipt["outcome"] != "complete" or receipt["refusal"] is not None:
        raise NeedsInput("Receipt does not describe a complete import")
    sets, project = receipt["result_sets"], receipt["rps_project"]
    if not isinstance(sets, list) or len(sets) != 1:
        raise NeedsInput("Receipt must identify exactly one result set")
    for value, keys in (
        (project, {"id", "name", "slug"}),
        (sets[0], {"id", "name", "analysis_type"}),
    ):
        if (
            not isinstance(value, dict)
            or set(value) != keys
            or type(value["id"]) is not int
            or value["id"] <= 0
        ):
            raise ValueError("Invalid native identity in receipt")
        if any(not isinstance(value[key], str) or not value[key].strip() for key in keys - {"id"}):
            raise ValueError("Missing native identity in receipt")
    if sets[0]["analysis_type"] not in {"NLTHA", "Pushover"}:
        raise ValueError("Unsupported receipt analysis type")
    refs = receipt["refs"]
    if not isinstance(refs, list) or not refs:
        raise ValueError("Receipt has no workbook reference")
    ref = refs[0]
    artifact = ref.get("ref", {})
    if (
        ref.get("relation") != "artifact"
        or set(artifact) != {"kind", "sha256", "media"}
        or artifact["kind"] != "artifact"
        or artifact["media"] != MEDIA
    ):
        raise ValueError("Invalid receipt workbook reference")
    workbook = workbook_bytes(store, artifact["sha256"])
    validate_receipt_payload(receipt, workbook)
    context = get_project_context(project["name"])
    if context is None:
        raise NeedsInput("Receipt project is missing from the job catalog")
    if context.slug != project["slug"]:
        raise ValueError("Catalog slug differs from the receipt")
    contained(context.db_path, root)
    verify_receipt_selection(context, project, sets[0])
    return receipt, workbook, context


def open_window(launch: Launch, app: Any) -> Any:
    """Create the real view after storage binding; injectable QApplication for tests."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QLabel, QMainWindow
    from gui.dialogs.import_.workbook_preview_widget import WorkbookPreviewWidget
    from services.import_preview import preview_import, workbook_document, workbook_rows

    store = verify_store(launch)
    kind = launch.document["target"]["kind"]
    if kind == "artifact":
        workbook = workbook_bytes(store, launch.document["target"]["id_or_digest"])
        document = workbook_document(workbook)
        preview = preview_import(workbook)
        window = QMainWindow()
        widget = WorkbookPreviewWidget()
        widget.show_preview(
            preview, raw_sha256=hashlib.sha256(workbook).hexdigest(), rows=workbook_rows(document)
        )
        window.setCentralWidget(widget)
        window.setWindowTitle(f"RPS - Workbook Review - {preview.project_name}")
        window.resize(900, 700)
        observed = {"kind": "artifact", "id_or_digest": widget.raw_sha256}
        receipt = None
    else:
        from config.runtime_paths import paths
        from gui.project_detail.window import ProjectDetailWindow
        from services.project_runtime import build_project_runtime

        receipt, workbook, context = load_receipt(launch, store, paths().data)
        runtime = build_project_runtime(context)
        try:
            window = ProjectDetailWindow(runtime)
            if window.project_load_error:
                raise ValueError(f"Project view failed to load: {window.project_load_error}")
            window.browser.select_result_set(receipt["result_sets"][0]["id"])
        except Exception:
            runtime.dispose()
            raise
        from services.exchange_receipt import d5_digest

        observed = {"kind": RECEIPT, "id_or_digest": d5_digest(receipt)}
        window.setWindowTitle(f"RPS - {context.name} - {receipt['result_sets'][0]['name']}")
        window.receipt_identity = QLabel(
            f"Opened receipt D5: {observed['id_or_digest']}\n"
            f"Workbook SHA-256: {hashlib.sha256(workbook).hexdigest()}\n"
            + "Receipt rows: "
            + "; ".join(
                f"{name}: {count['imported']} imported / {count['skipped']} skipped"
                for name, count in receipt["rows"].items()
                if count["imported"] or count["skipped"]
            )
        )
        window.receipt_identity.setTextFormat(Qt.TextFormat.PlainText)
        window.receipt_identity.setWordWrap(True)
        window.receipt_identity.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        window.centralWidget().layout.insertWidget(1, window.receipt_identity)
    window.launch_observer = observe_window(
        launch, app, window, lambda: job_report(launch, window, observed, receipt)
    )
    if receipt:
        window.browser.tree.currentItemChanged.connect(window.launch_observer.refresh)
        window.browser.selection_changed.connect(window.launch_observer.refresh)
    window.show()
    app.processEvents()
    window.launch_observer.refresh()
    return window


def job_report(launch: Launch, window: Any, observed: dict, receipt: dict | None) -> dict:
    """The job window's readiness: the opened target, while the receipt's set stays selected."""
    if receipt:
        from services.project_service import verify_receipt_selection

        selected = receipt["result_sets"][0]
        if (
            getattr(window, "project_load_error", None)
            or window.browser.selected_result_set_id() != selected["id"]
            or window.controller.selection.result_set_id != selected["id"]
            or window.controller.get_active_context().value != selected["analysis_type"]
        ):
            return launch.report("failed", "Visible result set differs from the opened receipt")
        try:
            verify_receipt_selection(window.context, receipt["rps_project"], selected)
        except Exception as error:
            return launch.report("failed", f"Native selection is no longer verified: {error}")
    return launch.report("running", target=observed)


def observe_window(launch: Launch, app: Any, window: Any, current: Any) -> Any:
    """Keep readiness tied to the visible view and intercept all native close events.

    `current()` returns the readiness report for what the window shows now.
    """
    from PyQt6.QtCore import QEvent, QObject, QThread, QTimer
    from PyQt6.QtWidgets import QDialog

    class Observer(QObject):
        def __init__(self):
            super().__init__(window)
            self.closed = False
            self.external_close = False
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.refresh)
            self.timer.start(500)
            app.installEventFilter(self)
            app.aboutToQuit.connect(self.stopped)

        def close_reason(self) -> str | None:
            session = getattr(window, "session", None)
            if session is not None and (session.new or session.dirty or session.deleted):
                return "Unsaved project changes; finish or cancel edits before closing"
            for widget in app.topLevelWidgets():
                if isinstance(widget, QDialog) and widget.isVisible():
                    return "Finish or cancel the open dialog before closing RPS"
            objects = [window, *window.findChildren(QObject), *app.topLevelWidgets()]
            for obj in objects:
                workers = [obj, *vars(obj).values()]
                if any(isinstance(worker, QThread) and worker.isRunning() for worker in workers):
                    return "A background operation is active; wait before closing RPS"
            return None

        def request_close(self, widget=None) -> bool:
            """Deliver a supervisor-equivalent close (also used by offline tests)."""
            self.external_close = True
            try:
                return (widget if widget is not None else window).close()
            finally:
                self.external_close = False

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Close and (
                obj is window
                or (isinstance(obj, QDialog) and (event.spontaneous() or self.external_close))
            ):
                reason = self.close_reason()
                if reason:
                    event.ignore()
                    window.statusBar().show()
                    window.statusBar().showMessage(reason)
                    print(reason, file=sys.stderr)
                    return True
            if obj is window and event.type() == QEvent.Type.Hide:
                self.stopped()
            return False

        def stopped(self):
            if not self.closed:
                self.closed = True
                self.timer.stop()
                launch.write(launch.report("stopped", "Native window closed"))

        def refresh(self, *_args):
            if self.closed or not window.isVisible():
                return
            launch.write(current())

    return Observer()


def open_launch(launch: Launch) -> int:
    from config.runtime_paths import bind_launch

    if (launch.state_dir / "state.json").exists():
        raise ValueError("This instance already has launch evidence; use a fresh SAS instance")
    try:
        root = data_root(launch)
        bind_launch(root, launch.state_dir)
        launch.write(launch.report("starting", "Loading the saved native target"))
        from utils.logging_utils import setup_logging
        from main import create_application

        setup_logging()
        app = create_application([sys.argv[0]])
        window = open_window(launch, app)
        result = app.exec()
        window.launch_observer.stopped()
        return result
    except (NeedsInput, FileNotFoundError) as error:
        launch.write(launch.report("needs-input", str(error)))
        print(str(error), file=sys.stderr)
        return 1
    except Exception as error:
        launch.write(launch.report("failed", str(error)))
        print(str(error), file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("open", "readiness", "stop"))
    parser.add_argument("launch_context", type=Path)
    args = parser.parse_args(argv)
    try:
        launch = Launch.read(args.launch_context)
        if args.command == "readiness":
            print(json.dumps(launch.readiness(), ensure_ascii=True, allow_nan=False))
            return 0
        if args.command == "stop":
            print(
                "Close authority belongs to the SAS Windows supervisor; use sas down rps",
                file=sys.stderr,
            )
            return 1
        return open_launch(launch)
    except Exception as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

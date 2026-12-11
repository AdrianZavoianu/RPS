"""SAS project launch of a native RPS project: identify, open, readiness, stop and summary.

The locator is the absolute path of the project's folder inside an existing data root,
`<data root>\\projects\\<slug>`. The data root is the catalogue. `observe` is the one
identity rule for identify, readiness and summary: the catalogue row for the slug and its
in-root project database holding that project. Identity reads use SQLite mode=ro and import
no storage or Qt module. The job path (`rps_sas_launch`) is unchanged.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import sys
from typing import Any

from rps_sas_launch import (
    ROOT,
    Launch,
    NeedsInput,
    _constant,
    _pairs,
    contained,
    observe_window,
    read_json,
    validate_contract,
)

PROJECT_KIND = "rps.project"
STORY_RESULTS = ("Drifts", "Accelerations", "Forces", "Displacements")


def locate(locator: str) -> tuple[Path, str]:
    """Return the canonical data root and slug named by a project-folder locator."""
    path = Path(locator)
    if not path.is_absolute():
        raise NeedsInput(f"Locator must be an absolute RPS project folder path: {locator}")
    try:
        folder = path.resolve(strict=True)
    except FileNotFoundError:
        raise NeedsInput(f"RPS project folder not found (missing or moved): {locator}") from None
    if not folder.is_dir() or folder.parent.name != "projects":
        raise NeedsInput(f"Locator is not a <data root>\\projects\\<slug> folder: {locator}")
    return folder.parent.parent, folder.name


def _rows(database: Path, query: str, args: tuple) -> list:
    try:
        connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
        try:
            return connection.execute(query, args).fetchall()
        finally:
            connection.close()
    except sqlite3.Error as error:
        raise ValueError(f"Unreadable RPS database {database}: {error}") from error


def observe(data_root: Path, slug: str) -> tuple[dict, str]:
    """The target and project name of a catalogue row whose in-root database holds it."""
    catalog = data_root / "catalog.db"
    if not catalog.is_file():
        raise NeedsInput(f"No RPS catalogue in the data root: {catalog}")
    rows = _rows(catalog, "select name from projects where slug = ?", (slug,))
    if not rows:
        raise NeedsInput(f"The catalogue {catalog} has no project '{slug}'")
    name = rows[0][0]
    # The canonical location, as services.project_service resolves it; never the stored db_path.
    database = data_root / "projects" / slug / f"{slug}.db"
    if not database.is_file():
        raise NeedsInput(f"Project database missing or moved: {database}")
    if _rows(database, "select count(*) from projects where name = ?", (name,))[0][0] != 1:
        raise NeedsInput(f"Project database {database} does not hold project '{name}'")
    return {"kind": PROJECT_KIND, "id_or_digest": slug}, name


def identify(locator: str) -> dict:
    data_root, slug = locate(locator)
    target, name = observe(data_root, slug)
    return {
        "schema_version": "sas.native-identity.v1",
        "target": target,
        "catalogue": str(data_root),
        "name": name,
    }


def read_context(path: Path) -> Launch:
    raw = path.read_bytes()
    doc = json.loads(raw, object_pairs_hook=_pairs, parse_constant=_constant)
    validate_contract(doc, "sas.project-launch-context.v1")
    if (
        Path(doc["root"]).resolve() != ROOT
        or Path(doc["interpreter"]).resolve() != Path(sys.executable).resolve()
    ):
        raise ValueError("Context checkout or interpreter differs from this process")
    if doc["ports"]:
        raise ValueError("RPS native windows do not allocate ports")
    if doc["target"]["kind"] != PROJECT_KIND:
        raise ValueError(f"Unsupported RPS project target kind: {doc['target']['kind']}")
    if doc["catalogue"] is None:
        raise ValueError("An RPS project lives in a data root; the context must name it")
    # Beside SAS's context, as a job keeps its observation in the job workspace.
    parent = path.resolve().parent
    state = contained(parent / "rps-ui" / doc["instance_id"], parent, exists=False)
    return Launch(doc, hashlib.sha256(raw).hexdigest(), state)


def verify_target(launch: Launch) -> tuple[Path, str]:
    doc = launch.document
    data_root, slug = locate(doc["locator"])
    if str(data_root) != doc["catalogue"]:
        raise NeedsInput("The locator's data root differs from the launch catalogue")
    target, name = observe(data_root, slug)
    if target != doc["target"]:
        raise NeedsInput(f"The locator now opens '{slug}', not the launch target")
    return data_root, name


def project_report(launch: Launch, window: Any, data_root: Path) -> dict:
    """Readiness from the project the window has loaded, with the identify rule."""
    if getattr(window, "project_load_error", None):
        return launch.report("failed", f"Project view failed to load: {window.project_load_error}")
    try:
        target, name = observe(data_root, window.context.slug)
    except (OSError, ValueError) as error:
        return launch.report("needs-input", str(error))
    if name != window.project_name or target != launch.document["target"]:
        return launch.report("needs-input", f"The window holds another project: {name}")
    return launch.report("running", target=target)


def open_window(launch: Launch, app: Any, data_root: Path, name: str) -> Any:
    """The standalone project window on the verified project, plus the suite header."""
    from gui.project_detail.suite_header import SuiteHeader
    from gui.project_detail.window import ProjectDetailWindow
    from rps_sas_hub import HubClient
    from services.project_runtime import build_project_runtime
    from services.project_service import get_project_context

    doc = launch.document
    context = get_project_context(name)
    if context is None or context.slug != doc["target"]["id_or_digest"]:
        raise NeedsInput(f"The catalogue no longer resolves '{name}' to the launch target")
    runtime = build_project_runtime(context)
    try:
        window = ProjectDetailWindow(runtime)
        if window.project_load_error:
            raise ValueError(f"Project view failed to load: {window.project_load_error}")
    except Exception:
        runtime.dispose()
        raise
    client = HubClient(Path(doc["hub"]), doc["instance_id"], doc["project_id"])
    window.header.show_suite_header(SuiteHeader(client))
    window.launch_observer = observe_window(
        launch, app, window, lambda: project_report(launch, window, data_root)
    )
    window.show()
    app.processEvents()
    window.launch_observer.refresh()
    return window


def open_project(launch: Launch) -> int:
    from config.runtime_paths import bind_launch
    from utils.editor_lease import EditorBusy, EditorLease

    if (launch.state_dir / "state.json").exists():
        raise ValueError("This instance already has launch evidence; use a fresh SAS instance")
    lease = None
    try:
        launch.write(launch.report("starting", "Opening the native project"))
        data_root, name = verify_target(launch)
        lease = EditorLease(data_root, exclusive=True)
        # As a standalone start of this data root: its settings and logs live with it.
        bind_launch(data_root, data_root)
        from main import create_application
        from PyQt6 import sip
        from PyQt6.QtCore import QThreadPool
        from rps_sas_hub import ACTIVATE_TIMEOUT
        from utils.logging_utils import setup_logging

        setup_logging()
        app = create_application([sys.argv[0]])
        window = open_window(launch, app, data_root, name)
        result = app.exec()
        window.launch_observer.stopped()
        # Let an in-flight hub call (bounded by its timeout) finish while its receivers exist.
        QThreadPool.globalInstance().waitForDone(int(ACTIVATE_TIMEOUT * 1000) + 1000)
        # Destroy the window before the QApplication, never in garbage-collection order.
        sip.delete(window)
        return result
    except (NeedsInput, EditorBusy, FileNotFoundError) as error:
        launch.write(launch.report("needs-input", str(error)))
        print(str(error), file=sys.stderr)
        return 1
    except Exception as error:
        launch.write(launch.report("failed", str(error)))
        print(str(error), file=sys.stderr)
        return 1
    finally:
        if lease is not None:
            lease.release()


def _value(value: Any) -> Any:
    if value is None or isinstance(value, str):
        return value
    number = float(value)
    return None if math.isnan(number) else number


def _table(name: str, columns: list, rows: list, total: int, facts: list) -> dict:
    """`rows` are already bounded; say how many the bound left out."""
    if total > len(rows):
        facts.append({"label": f"{name} rows omitted", "value": total - len(rows), "unit": None})
    return {
        "name": name,
        "columns": [{"key": k, "label": label, "unit": unit} for k, label, unit in columns],
        "rows": rows,
    }


def story_table(result_set: Any, dataset: Any, limit: int, facts: list) -> dict:
    """RPS's own display dataset: stories top-down, load cases and summary in its unit."""
    unit = dataset.config.unit
    keys = {"Story": ("story", "Story", None)}
    for index, column in enumerate(dataset.load_case_columns, 1):
        keys[column] = (f"lc{index}", column, unit)
    for column in dataset.summary_columns:
        keys[column] = (column.lower(), column, unit)
    frame = dataset.data[list(keys)]
    rows = [
        {keys[column][0]: _value(value) for column, value in zip(keys, record)}
        for record in frame.head(limit).itertuples(index=False)
    ]
    name = f"{result_set.name} - {dataset.meta.display_name}"
    return _table(name, list(keys.values()), rows, len(frame), facts)


def summary(request_path: Path) -> dict:
    request = read_json(request_path)
    kind = request.get("source", {}).get("kind") if isinstance(request, dict) else None
    if kind in ("record", "artifact"):
        raise NeedsInput(f"RPS summarises only its native project, not a {kind}")
    validate_contract(request, "sas.summary-request.v1")
    source, limit = request["source"], request["limits"]["rows"]
    data_root, slug = locate(source["locator"])
    target, name = observe(data_root, slug)
    if target != source["target"]:
        raise NeedsInput("The locator opens another project than the request names")
    from config.runtime_paths import bind_launch

    bind_launch(data_root, data_root, read_only=True)
    from database.models import ComparisonSet, GlobalResultsCache
    from services.project_runtime import build_project_runtime
    from services.project_service import get_project_context

    context = get_project_context(name)
    if context is None or context.slug != slug:
        raise NeedsInput(f"The catalogue no longer resolves '{name}' to '{slug}'")
    observed = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    runtime = build_project_runtime(context)
    try:
        project, session = runtime.project, runtime.session
        stories = sorted(project.stories, key=lambda story: story.sort_order)
        cases = sorted(project.load_cases, key=lambda case: case.id)
        sets = sorted(project.result_sets, key=lambda result_set: result_set.id)
        comparisons = session.query(ComparisonSet).filter_by(project_id=project.id).count()
        facts = [
            {"label": "Project", "value": project.name, "unit": None},
            {"label": "Stories", "value": len(stories), "unit": None},
            {"label": "Load cases", "value": len(cases), "unit": None},
            {"label": "Result sets", "value": len(sets), "unit": None},
            {"label": "Comparison sets", "value": comparisons, "unit": None},
        ]
        tables = [
            _table(
                "Result sets",
                [("name", "Result set", None), ("analysis", "Analysis", None)],
                [{"name": s.name, "analysis": s.analysis_type} for s in sets[:limit]],
                len(sets),
                facts,
            ),
            _table(
                "Load cases",
                [("name", "Load case", None), ("type", "Type", None)],
                [{"name": c.name, "type": c.case_type} for c in cases[:limit]],
                len(cases),
                facts,
            ),
            # Elevations are omitted: RPS records no unit for them.
            _table(
                "Stories",
                [("name", "Story", None), ("order", "Order (bottom up)", None)],
                [{"name": s.name, "order": s.sort_order} for s in stories[:limit]],
                len(stories),
                facts,
            ),
        ]
        for result_set in sets:
            present = {
                row[0]
                for row in session.query(GlobalResultsCache.result_type)
                .filter_by(project_id=project.id, result_set_id=result_set.id)
                .distinct()
            }
            for result_type in (t for t in STORY_RESULTS if t in present):
                for direction in ("X", "Y"):
                    dataset = runtime.result_service.get_standard_dataset(
                        result_type,
                        direction,
                        result_set.id,
                        is_pushover=result_set.analysis_type == "Pushover",
                    )
                    if dataset is not None:
                        tables.append(story_table(result_set, dataset, limit, facts))
    finally:
        runtime.dispose()
    return {
        "schema_version": "sas.summary.v1",
        "title": f"RPS project {name}",
        "source": {"kind": "native", "target": target, "observed_utc": observed, "revision": None},
        "facts": facts,
        "tables": tables,
        "series": [],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("identify", "summary", "open", "readiness", "stop"))
    parser.add_argument("argument", help="locator, summary request or project context path")
    args = parser.parse_args(argv)
    if args.command == "stop":
        print(
            "Close authority belongs to the SAS Windows supervisor; use sas down rps",
            file=sys.stderr,
        )
        return 1
    try:
        if args.command in ("identify", "summary"):
            value = (
                identify(args.argument)
                if args.command == "identify"
                else summary(Path(args.argument))
            )
            validate_contract(
                value, "sas.native-identity.v1" if args.command == "identify" else "sas.summary.v1"
            )
            print(json.dumps(value, ensure_ascii=True, allow_nan=False))
            return 0
        launch = read_context(Path(args.argument))
        if args.command == "readiness":
            print(json.dumps(launch.readiness(), ensure_ascii=True, allow_nan=False))
            return 0
        return open_project(launch)
    except Exception as error:
        print(f"RPS {args.command} refused: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

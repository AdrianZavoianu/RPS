"""A real offscreen SAS project launch in a fresh process, against a fake SAS hub.

This module also supplies the child harness for the test; it is not a launch mode.
"""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import traceback


def test_live_project_is_edited_in_place_with_the_suite_header(data_root, tmp_path):
    from tests.test_sas_project import (
        TARGET,
        FakeHub,
        environment,
        make_context,
        readiness,
        run,
        summary_request,
    )
    from tests.test_cli_sas import ROOT
    from utils.editor_lease import EditorLease

    path = make_context(tmp_path / "state", data_root)
    hub = FakeHub(Path(json.loads(path.read_bytes())["hub"]))
    try:
        result = subprocess.run(
            [sys.executable, "-m", "tests.gui.test_sas_project", str(path)],
            cwd=ROOT,
            env=environment(),
            capture_output=True,
            text=True,
            timeout=120,
        )
    finally:
        hub.close()
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    observed = json.loads((path.parent / "observed.json").read_bytes())
    assert "error" not in observed, observed["error"]
    assert observed["ready"]["state"] == "running" and observed["ready"]["target"] == TARGET
    assert observed["header"] == ["OPS  Stopped", "RPS  Running", "VLA  Running"]
    assert observed["current_marked"] and not observed["current_focusable"]
    assert observed["activation_word"] == "Starting"
    assert [a["member_id"] for a in hub.activations] == ["m-ops"]
    assert observed["after_save"]["state"] == "running"
    assert observed["removed"]["state"] == "needs-input"
    assert "has no project 'cli-pilot'" in observed["removed"]["reason"]
    assert observed["restored"]["state"] == "running"
    assert observed["dirty_close_refused"]
    assert observed["unavailable"] == "SAS unavailable"
    assert observed["entries_enabled"] == [False, False, False]
    assert observed["ready_while_unavailable"]["state"] == "running"
    assert readiness(path)["state"] == "stopped"
    # Settings and logs live with the data root, as in a standalone start of it.
    assert (data_root / "logs").is_dir()
    # The edit is in the native project: an independent read after the window closed.
    summary = run("summary", summary_request=str(summary_request(tmp_path, data_root)))
    assert summary.returncode == 0, summary.stderr
    tables = {t["name"]: t for t in json.loads(summary.stdout)["tables"]}
    assert tables["Result sets"]["rows"] == [{"name": "DES renamed", "analysis": "NLTHA"}]
    EditorLease(data_root, exclusive=True).release()  # the session's lease ended with it


def child(path: Path) -> int:
    import rps_sas_project as project
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtTest import QTest

    context = json.loads(path.read_bytes())
    data_root = Path(context["catalogue"])
    observed: dict = {}

    def wait(condition, timeout=15):
        deadline = time.monotonic() + timeout
        while not condition():
            if time.monotonic() > deadline:
                raise AssertionError("Condition not reached in time")
            QTest.qWait(50)

    def script(launch, window):
        try:
            header = window.header.suite_header
            wait(lambda: len(header.entries) == 3)
            observed["header"] = [entry.text() for entry in header.entries.values()]
            current = header.entries["m-rps"]
            observed["current_marked"] = current.isChecked()
            observed["current_focusable"] = current.focusPolicy() != Qt.FocusPolicy.NoFocus
            header.entries["m-ops"].click()
            wait(lambda: header.status.text() == "Starting")
            observed["activation_word"] = header.status.text()
            window.launch_observer.refresh()
            observed["ready"] = launch.readiness()
            # An ordinary edit through RPS's own data service; it commits at once.
            result_set = window.data_service.get_result_sets(window.project_id)[0]
            window.data_service.rename_result_set(result_set.id, "DES renamed")
            window.session.expire_all()
            window.load_project_data()
            window.launch_observer.refresh()
            observed["after_save"] = launch.readiness()
            # Another program removes, then restores, the catalogue row.
            with sqlite3.connect(data_root / "catalog.db") as connection:
                rows = connection.execute("select * from projects").fetchall()
                connection.execute("delete from projects")
            window.launch_observer.refresh()
            observed["removed"] = launch.readiness()
            with sqlite3.connect(data_root / "catalog.db") as connection:
                marks = ",".join("?" * len(rows[0]))
                connection.executemany(f"insert into projects values ({marks})", rows)
            window.launch_observer.refresh()
            observed["restored"] = launch.readiness()
            window.project.description = "Unsaved test change"
            observed["dirty_close_refused"] = not window.close() and window.isVisible()
            window.session.rollback()
            # SAS stops answering: the header disables switching, editing continues.
            header.client._credential = {
                **header.client._credential,
                "endpoint": "http://127.0.0.1:9",
            }
            header.refresh()
            wait(lambda: header.status.text() == "SAS unavailable")
            observed["unavailable"] = header.status.text()
            observed["entries_enabled"] = [e.isEnabled() for e in header.entries.values()]
            window.launch_observer.refresh()
            observed["ready_while_unavailable"] = launch.readiness()
            window.grab().save(str(path.parent / "window.png"))
        except Exception:
            observed["error"] = traceback.format_exc()
        (path.parent / "observed.json").write_text(json.dumps(observed), encoding="utf-8")
        window.close()

    original = project.open_window

    def captured(launch, app, data_root, name):
        from PyQt6.QtGui import QFontDatabase

        # The offscreen backend finds no system fonts here; register one for the capture.
        font = Path("C:/Windows/Fonts/segoeui.ttf")
        if font.exists():
            QFontDatabase.addApplicationFont(str(font))
        window = original(launch, app, data_root, name)
        QTimer.singleShot(0, lambda: script(launch, window))
        return window

    project.open_window = captured
    # No test-suite imports here: storage must be bound by the launcher first.
    argv = json.loads((project.ROOT / "sas.project.json").read_bytes())["launch"]["argv"]
    return project.main([arg.format(project_context=str(path)) for arg in argv[3:]])


if __name__ == "__main__":
    raise SystemExit(child(Path(sys.argv[1])))

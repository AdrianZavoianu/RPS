"""Real offscreen launch windows in fresh processes with job-scoped storage.

This module also supplies the bounded child harness for these tests. It is not
an application launch mode; native desktop checks belong to the coordinator.
"""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys


def run_window(path: Path, mode: str) -> dict:
    from tests.test_sas_launch import ROOT, environment

    try:
        result = subprocess.run(
            [sys.executable, "-m", "tests.gui.test_sas_launch", str(path), mode],
            cwd=ROOT,
            env=environment(),
            capture_output=True,
            text=True,
            timeout=45,
        )
    except subprocess.TimeoutExpired as error:
        raise AssertionError(f"Native child timed out: {error.stderr}") from error
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    return json.loads((path.parent / "observed.json").read_bytes())


def test_read_only_preview_renders_verified_rows(tmp_path):
    from tests.test_sas_launch import make_launch, probe
    from tests.services.test_exchange_receipt import files_under

    path, doc = make_launch(tmp_path / "review")
    before = files_under(Path(doc["store_path"]))
    report = run_window(path, "preview")
    assert report["target"] == doc["target"]
    assert "normalized_data.story_drifts: 26" in report["text"]
    assert "Workbook rows (IMPORT_DATA)" in report["text"]
    assert "Digest: verified" in report["text"]
    assert "Validation passed" in report["text"]
    assert report["read_only"] and report["import_buttons"] == 0
    assert not list(path.parent.rglob("*.db"))
    assert files_under(Path(doc["store_path"])) == before
    assert probe(path)["state"] == "stopped"


def test_declared_open_runs_real_event_loop_with_injected_close(tmp_path):
    from tests.test_sas_launch import make_launch, probe

    for receipt in (False, True):
        path, doc = make_launch(tmp_path / str(receipt), receipt=receipt)
        report = run_window(path, "cli")
        assert report["state"] == "running"
        assert report["target"] == doc["target"]
        assert probe(path)["state"] == "stopped"


def test_receipt_selects_nonfirst_set_and_refuses_unsaved_close(tmp_path):
    from tests.test_sas_launch import make_launch, probe
    from tests.services.test_exchange_receipt import files_under

    path, doc = make_launch(tmp_path / "review", receipt=True)
    database = Path(doc["target_path"]) / "projects/cli-pilot/cli-pilot.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "insert into result_sets (project_id, name, analysis_type) values (1, 'AAA first', 'NLTHA')"
        )
    before = files_under(Path(doc["target_path"]))
    store_before = files_under(Path(doc["store_path"]))
    report = run_window(path, "receipt")
    assert report["first_set"] == "AAA first"
    assert report["selected"] == 1
    assert report["controller"] == 1
    assert report["analysis"] == "NLTHA"
    assert report["target"] == doc["target"]
    assert report["mismatch"] == "failed"
    assert report["restored"] == "running"
    assert report["close_refused"] and report["dialog_close_refused"]
    assert report["unsaved_text"] == "Pending comparison name"
    assert report["session_close_refused"]
    assert report["worker_close_refused"]
    assert report["worker_db"] == str(database)
    assert files_under(Path(doc["target_path"])) == before
    assert files_under(Path(doc["store_path"])) == store_before
    assert probe(path)["state"] == "stopped"


def child(path: Path, mode: str) -> int:
    if mode == "cli":
        import rps_sas_launch as launcher

        original = launcher.open_window

        def captured(launch, app):
            from PyQt6.QtCore import QTimer

            window = original(launch, app)

            def finish():
                window.launch_observer.refresh()
                (path.parent / "observed.json").write_text(json.dumps(launch.readiness()))
                window.close()

            QTimer.singleShot(250, finish)
            return window

        launcher.open_window = captured
        descriptor = json.loads((launcher.ROOT / "sas.app.json").read_bytes())
        argv = [arg.format(launch_context=str(path)) for arg in descriptor["launch"]["argv"][3:]]
        return launcher.main(argv)

    from rps_sas_launch import Launch, data_root, open_window
    from config.runtime_paths import bind_launch

    launch = Launch.read(path)
    bind_launch(data_root(launch), launch.state_dir)
    launch.write(launch.report("starting", "Offscreen test is loading the native window"))
    from main import create_application
    from utils.logging_utils import setup_logging
    from gui.settings_manager import settings, settings_file
    from PyQt6 import sip
    from PyQt6.QtCore import QThread, QTimer
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QPushButton

    log = setup_logging()
    app = create_application(["offscreen-test"])
    # The offscreen backend does not discover Windows system fonts on this host.
    # Register the installed font for reviewable test captures without changing
    # application font policy or installing any resource.
    from PyQt6.QtGui import QFontDatabase

    font = Path("C:/Windows/Fonts/segoeui.ttf")
    if font.exists():
        QFontDatabase.addApplicationFont(str(font))
    window = open_window(launch, app)
    # Every return path below destroys the window while its QApplication still exists:
    # returning with both as locals released `app` first, and the window's later
    # destruction crashed the child at exit (0xC0000005).
    # Let initial tree population/expansion callbacks fire. Exact launch selection
    # must survive them, not merely be correct at constructor return.
    QTest.qWait(250)
    window.launch_observer.refresh()
    assert launch.readiness()["state"] == "running", launch.readiness()
    observed = {
        "target": launch.readiness()["target"],
        "settings": str(settings_file()),
        "log": str(log),
        "ports": launch.document["ports"],
    }
    settings.plot_shading_enabled = not settings.plot_shading_enabled
    assert window.grab().save(str(path.parent / "window.png"))
    if mode == "preview":
        widget = window.centralWidget()
        observed.update(
            text=widget.toPlainText(),
            read_only=widget.isReadOnly(),
            import_buttons=len(window.findChildren(QPushButton)),
        )
    else:
        observed.update(
            project_id=window.project_id,
            db=str(window.context.db_path),
            selected=window.browser.selected_result_set_id(),
            controller=window.controller.selection.result_set_id,
            analysis=window.controller.get_active_context().value,
        )
    if mode == "receipt":
        from gui.dialogs.comparison.comparison_set_dialog import ComparisonSetDialog
        from database.session import thread_scoped_session
        from sqlalchemy import text

        result_sets = window.data_service.get_result_sets(window.project_id)
        observed["first_set"] = result_sets[0].name
        window.browser.select_result_set(result_sets[0].id)
        window.launch_observer.refresh()
        observed["mismatch"] = launch.readiness()["state"]
        window.browser.select_result_set(1)
        window.launch_observer.refresh()
        observed["restored"] = launch.readiness()["state"]
        dialog = ComparisonSetDialog(window.project_id, result_sets, window.context.session, window)
        dialog.show()
        dialog.name_input.setText("Pending comparison name")
        observed["close_refused"] = not window.close() and window.isVisible()
        observed["dialog_close_refused"] = (
            not window.launch_observer.request_close(dialog) and dialog.isVisible()
        )
        observed["unsaved_text"] = dialog.name_input.text()
        dialog.reject()  # Explicit owner cancellation, unlike an external WM_CLOSE.
        window.project.description = "Unsaved test change"
        observed["session_close_refused"] = not window.close() and window.isVisible()
        window.session.rollback()

        class Worker(QThread):
            def run(self):
                with thread_scoped_session(window.context.db_path) as session:
                    self.db = session.execute(text("pragma database_list")).fetchone()[2]
                self.msleep(350)

        window.worker = Worker()
        window.worker.start()
        observed["worker_close_refused"] = not window.close() and window.isVisible()
        assert window.worker.wait(5000)
        observed["worker_db"] = str(Path(window.worker.db))
    if mode == "hold":
        timer = QTimer(window)
        timer.timeout.connect(
            lambda: window.close() if (path.parent / "close.request").exists() else None
        )
        timer.start(50)
        (path.parent / "observed.json").write_text(json.dumps(observed), encoding="utf-8")
        result = app.exec()
        sip.delete(window)
        return result
    assert window.close()
    app.processEvents()
    assert launch.readiness()["state"] == "stopped"
    (path.parent / "observed.json").write_text(json.dumps(observed), encoding="utf-8")
    sip.delete(window)
    return 0


if __name__ == "__main__":
    raise SystemExit(child(Path(sys.argv[1]), sys.argv[2]))

"""
Results Processing System (RPS) - Main Entry Point

A desktop application for processing structural engineering results from ETABS/SAP2000.
"""

import sys
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from gui.styles import get_stylesheet
from gui.window_utils import set_windows_app_id
from gui.icon_utils import set_app_icons


def create_application(argv: list[str]) -> QApplication:
    """Initialize the common native appearance without opening application data."""
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    set_windows_app_id("StructuralEng.RPS.App.1.0")
    app = QApplication(argv)
    app.setApplicationName("Results Processing System")
    app.setOrganizationName("StructuralEngineering")
    app.setFont(QFont("Segoe UI", 10))
    set_app_icons(app)
    app.setStyleSheet(get_stylesheet())
    return app


def main():
    """Main application entry point."""
    # Run against the exact installed resources without touching project data.
    if "--verify-icons" in sys.argv:
        import argparse
        from pathlib import Path
        from gui.icons.verification import verify_runtime

        parser = argparse.ArgumentParser(description="Verify RPS icons without opening databases")
        parser.add_argument("--verify-icons", type=Path, required=True, metavar="OUTPUT_DIRECTORY")
        args = parser.parse_args()
        app = QApplication([sys.argv[0]])
        app.setFont(QFont("Segoe UI", 10))
        verify_runtime(args.verify_icons)
        return

    from config.runtime_paths import DataRootNotConfigured, paths

    app = create_application(sys.argv)

    # Resolve the data and state roots before anything opens storage (config/runtime_paths.py).
    try:
        roots = paths()
        roots.data.mkdir(parents=True, exist_ok=True)
    except (DataRootNotConfigured, OSError) as error:
        QMessageBox.critical(None, "RPS data folder", str(error))
        sys.exit(1)

    from gui.main_window import MainWindow
    from gui.window_chrome import install_dialog_chrome_filter
    from database.session import init_catalog_db as init_db
    from utils.editor_lease import EditorBusy, EditorLease
    from utils.logging_utils import setup_logging

    # Configure structured logging early so background threads use it
    log_file = setup_logging()

    # Standalone windows share the data root; a SAS project session holds it alone.
    # The lease comes before the catalog is touched.
    try:
        lease = EditorLease(roots.data, exclusive=False)  # noqa: F841 - held until exit
    except EditorBusy as error:
        QMessageBox.critical(None, "RPS data root in use", str(error))
        sys.exit(1)

    # Initialize database (create tables if they don't exist)
    init_db()

    # Dialogs and message boxes draw their own title row (gui/window_chrome.py)
    install_dialog_chrome_filter(app)

    # Create and show main window
    window = MainWindow()
    window.statusBar().showMessage(f"Logs: {log_file}")
    # Launch maximized by default for a full-screen project view
    window.showMaximized()

    # Start event loop. The window is released before the interpreter exits: a shown
    # top-level widget left to interpreter teardown can crash on exit.
    exit_code = app.exec()
    del window
    sys.exit(exit_code)


if __name__ == "__main__":
    main()

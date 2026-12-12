"""The Diagnostics & Logs dialog is reachable from the main window (plan R13)."""


def test_doc_page_opens_diagnostics_on_the_log_file(
    qt_app, isolated_application_storage, tmp_path, monkeypatch
):
    from database import catalog_base
    from gui.dialogs.settings import diagnostics_dialog
    from gui.main_window import MainWindow

    isolated_application_storage("diagnostics")
    catalog_base.CatalogBase.metadata.create_all(bind=catalog_base.catalog_engine())
    log_file = tmp_path / "rps.log"
    log_file.write_text("2026-12-09 | ERROR | import | Sheet 'Story Drifts' missing\n")
    monkeypatch.setattr(diagnostics_dialog, "get_log_file_path", lambda: log_file)

    opened = []

    def record(dialog):
        opened.append(dialog)
        return 0

    monkeypatch.setattr(diagnostics_dialog.DiagnosticsDialog, "exec", record)

    window = MainWindow()
    try:
        assert window.docs_page.isAncestorOf(window.diagnostics_button)
        # "&&" draws a literal "&"; a single "&" would turn "L" into a mnemonic
        assert window.diagnostics_button.text() == "Diagnostics && Logs"
        window.diagnostics_button.click()

        assert len(opened) == 1
        dialog = opened[0]
        assert dialog.parent() is window
        assert "Sheet 'Story Drifts' missing" in dialog.log_view.toPlainText()
        assert str(log_file) in dialog.status_label.text()
    finally:
        window.close()
        window.deleteLater()

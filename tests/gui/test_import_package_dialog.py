"""Package information and refusal state in the project import dialog."""

from pathlib import Path

import pytest

from gui.dialogs.import_.import_project_dialog import ImportProjectDialog, QMessageBox
from services.import_models import ImportPreview


@pytest.mark.parametrize(
    "version, producer, state, warnings, allowed",
    [
        ("rps.result-package.v0", "RPS test-version", "verified", [], True),
        ("legacy", "", "absent", ["Legacy package: no version or digest"], True),
        (
            "rps.result-package.v0",
            "RPS test-version",
            "mismatch",
            ["Package digest mismatch"],
            False,
        ),
    ],
    ids=["v0", "legacy", "refused"],
)
def test_package_summary_and_import_button(
    qt_app, monkeypatch, version, producer, state, warnings, allowed
):
    preview = ImportPreview(
        project_name="Synthetic import",
        description="Test only",
        created_at="",
        exported_at="",
        result_sets_count=1,
        load_cases_count=1,
        stories_count=1,
        elements_count=0,
        result_types=["Drifts_X"],
        warnings=warnings,
        can_import=allowed,
        package_version=version,
        producer=producer,
        digest_state=state,
    )
    monkeypatch.setattr(
        "services.import_service.ImportService.preview_import", lambda self, path: preview
    )
    monkeypatch.setattr("services.project_service.get_project_context", lambda name: None)
    dialog = ImportProjectDialog(Path("synthetic.xlsx"))
    dialog.show()
    qt_app.processEvents()
    try:
        text = dialog.preview_text.toPlainText()
        assert f"Package: {version}" in text
        assert f"Producer: {producer or '(unknown)'}" in text
        assert f"Digest: {state}" in text
        assert all(warning in text for warning in warnings)
        assert dialog.import_btn.isEnabled() is allowed
        dialog.name_input.setText("Another test name")
        assert dialog.import_btn.isEnabled() is allowed
        if not allowed:
            messages = []
            monkeypatch.setattr(
                QMessageBox, "warning", lambda parent, title, message: messages.append(message)
            )
            dialog._start_import()
            assert messages == ["File validation failed. Please check the preview for errors."]
            assert dialog.worker is None
    finally:
        dialog.close()

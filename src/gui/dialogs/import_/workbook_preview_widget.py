"""Shared read-only workbook summary; no import service or catalog dependency."""

from PyQt6.QtWidgets import QTextEdit

from gui.design_tokens import FormStyles
from services.import_models import ImportPreview


class WorkbookPreviewWidget(QTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setStyleSheet(FormStyles.text_log())

    def show_preview(
        self,
        preview: ImportPreview,
        *,
        raw_sha256: str | None = None,
        rows: dict[str, int] | None = None,
    ) -> None:
        self.preview = preview
        self.raw_sha256 = raw_sha256
        lines = [
            f"Project Name: {preview.project_name}",
            f"Description: {preview.description or '(none)'}",
            "",
            f"Created: {preview.created_at}",
            f"Exported: {preview.exported_at}",
            f"Package: {preview.package_version}",
            f"Producer: {preview.producer or '(unknown)'}",
            f"Digest: {preview.digest_state}",
            "",
            "Contents:",
            f"  - Result Sets: {preview.result_sets_count}",
            f"  - Load Cases: {preview.load_cases_count}",
            f"  - Stories: {preview.stories_count}",
            f"  - Elements: {preview.elements_count}",
            "",
            f"Result Types ({len(preview.result_types)}):",
            *(f"  - {value}" for value in preview.result_types),
        ]
        if raw_sha256:
            lines.extend(["", f"Workbook SHA-256: {raw_sha256}", "Read-only workbook review"])
        if rows is not None:
            lines.extend(["", "Workbook rows (IMPORT_DATA):"])
            lines.extend(f"  - {category}: {count}" for category, count in rows.items())
            lines.append("Counts describe workbook rows; cache matrices are not expanded.")
        if preview.warnings:
            lines.extend(["", "Warnings:", *(f"  - {w}" for w in preview.warnings)])
        lines.extend(["", "Validation passed" if preview.can_import else "Validation failed"])
        self.setPlainText("\n".join(lines))

"""Import service for RPS projects."""

import json
import logging
from io import BytesIO
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

from services.exchange_receipt import configured_store, stage_import_receipt
from services.import_models import ImportPreview, ImportProjectExcelOptions
from services.import_database_json import (
    import_database_from_json as import_database_from_json_payload,
)
from services.import_metadata import import_metadata as import_metadata_tables
from services.import_preview import preview_import as build_import_preview
from services.project_service import ProjectContext, ensure_project_context
from services.result_package import LEGACY_WARNING, is_legacy, validate
from utils.provenance import file_source, source_record
from utils.timing import timed

logger = logging.getLogger(__name__)


class ImportService:
    """Service for importing Excel project files."""

    def _record_restore(self, session, document: dict, path: Path, workbook) -> None:
        """One provenance event per restored result set, in the import's transaction.

        The package's own producer and digest are kept; its caches are restored, not rebuilt.
        """
        from database.models import ResultSet
        from database.repositories import MaterializationRepository

        source = source_record(path.name, workbook) if workbook is not None else file_source(path)
        scope = {
            "package": {
                "schema_version": document.get("schema_version"),
                "producer": document.get("producer"),
                "digest": document.get("digest"),
            },
            "caches": "restored",
        }
        repository = MaterializationRepository(session)
        for result_set_id in self._import_context.result_set_mapping.values():
            repository.record(
                result_set=session.get(ResultSet, result_set_id),
                operation="package_restore",
                scope=scope,
                sources=[source],
                outcome="complete",
            )

    @timed
    def preview_import(self, excel_path: Path) -> ImportPreview:
        """Preview Excel file before importing."""
        return build_import_preview(excel_path)

    @timed
    def import_project_excel(
        self,
        options: ImportProjectExcelOptions,
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
    ) -> ProjectContext:
        """Import project from Excel workbook.

        Args:
            options: Import options
            progress_callback: Optional callback(message, current, total)

        Returns:
            ProjectContext for newly imported project

        Raises:
            ValueError: If Excel file is invalid
            IOError: If file cannot be read
        """
        total_steps = 8
        store = configured_store(options.store_dir)
        workbook = options.excel_path.read_bytes() if store is not None else None

        # Step 1: Read import metadata
        if progress_callback:
            progress_callback("Reading import metadata...", 1, total_steps)

        import_data_df = pd.read_excel(
            BytesIO(workbook) if workbook is not None else options.excel_path,
            sheet_name="IMPORT_DATA",
        )

        # Concatenate all rows to reassemble the JSON (may be chunked)
        json_chunks = import_data_df["import_metadata"].tolist()
        json_str = "".join(str(chunk) for chunk in json_chunks if pd.notna(chunk))

        import_metadata = json.loads(json_str)

        # Project creation itself writes to the catalog and project database.
        # Revalidate the file here even if a preview previously accepted it.
        refusals = validate(import_metadata)
        if refusals:
            if store is not None:
                try:
                    stage_import_receipt(store, import_metadata, workbook, refusal=refusals[0])
                except Exception as error:
                    logger.exception("Import refused; receipt was not staged")
                    raise ValueError(refusals[0]) from error
            raise ValueError(refusals[0])
        if is_legacy(import_metadata):
            logger.warning(LEGACY_WARNING)

        project_info = import_metadata.get("project", {})
        project_name = options.new_project_name or project_info.get("name")

        # Step 2: Create project
        if progress_callback:
            progress_callback("Creating project...", 2, total_steps)

        # Create project context (name is already validated by UI)
        context = ensure_project_context(
            name=project_name, description=project_info.get("description", "")
        )

        # Steps 3-7 share one transaction: a failure leaves no package rows behind.
        with context.session() as session:
            # Step 3: Import metadata (result sets, load cases, stories, elements)
            if progress_callback:
                progress_callback("Importing metadata...", 3, total_steps)

            self._import_context = import_metadata_tables(session, context.name, import_metadata)

            # Step 4-7: Import complete database from IMPORT_DATA
            if progress_callback:
                progress_callback("Importing database...", 4, total_steps)

            rows = import_database_from_json_payload(
                session,
                import_metadata,
                self._import_context,
                lambda msg, curr, tot: (
                    progress_callback(msg, 4 + curr, total_steps) if progress_callback else None
                ),
            )
            self._record_restore(session, import_metadata, options.excel_path, workbook)
            session.commit()

        if store is not None:
            try:
                stage_import_receipt(
                    store,
                    import_metadata,
                    workbook,
                    context=context,
                    mappings=self._import_context,
                    rows=rows,
                )
            except Exception as error:
                raise RuntimeError(
                    f"Import succeeded, but the receipt was not staged: {error}"
                ) from error

        # Step 8: Complete
        if progress_callback:
            progress_callback("Import complete!", total_steps, total_steps)

        return context

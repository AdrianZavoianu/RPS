"""Excel export helpers."""

from __future__ import annotations

import json
import logging
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Optional, TYPE_CHECKING

import pandas as pd

from utils.timing import PhaseTimer
from .metadata import ExportMetadataBuilder
from .excel_sections import write_readme_sheet, write_metadata_sheets
from .discovery import ExportDiscovery
from .import_data import ImportDataBuilder
from .formatting import apply_excel_formatting

if TYPE_CHECKING:
    from .service import ProjectExportExcelOptions

logger = logging.getLogger(__name__)


class ExcelDatasetWriter:
    """Writes datasets to Excel with progress callbacks."""

    def __init__(self, progress_callback: Optional[Callable[[str, int, int], None]] = None):
        self.progress_callback = progress_callback or (lambda msg, curr, total: None)

    def write(self, df: pd.DataFrame, output_path: Path) -> None:
        total_steps = 1
        self.progress_callback("Writing file...", 1, total_steps)
        df.to_excel(output_path, index=False, engine="openpyxl")
        self.progress_callback("Export complete!", total_steps, total_steps)


class ProjectExcelExporter:
    """Exports an entire project to a multi-sheet Excel workbook."""

    def __init__(self, context, result_service, app_version: str):
        self.context = context
        self.result_service = result_service
        self.app_version = app_version

    def export_project_excel(
        self,
        options: "ProjectExportExcelOptions",
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
    ) -> None:
        timer = PhaseTimer({"project": self.context.slug})
        total_steps = 10

        if progress_callback:
            progress_callback("Gathering project metadata...", 1, total_steps)

        with timer.measure("metadata"):
            metadata = ExportMetadataBuilder(self.context, self.result_service).build_metadata()

        if progress_callback:
            progress_callback("Creating Excel workbook...", 2, total_steps)

        workbook_buffer = BytesIO()
        with pd.ExcelWriter(workbook_buffer, engine="openpyxl") as writer:
            # Keep the overview first; its digest is available only after the
            # result-sheet mapping and the IMPORT_DATA document are complete.
            writer.book.create_sheet("README", 0)

            if progress_callback:
                progress_callback("Writing metadata sheets...", 4, total_steps)
            with timer.measure("metadata_sheets"):
                write_metadata_sheets(writer, metadata)

            if progress_callback:
                progress_callback("Writing result data sheets...", 5, total_steps)

            with timer.measure("result_sheets"):
                result_sheets = self._write_result_data_sheets(
                    writer,
                    metadata,
                    options,
                    (
                        (lambda msg, curr, tot: progress_callback(msg, 5 + curr, total_steps))
                        if progress_callback
                        else None
                    ),
                )

            if progress_callback:
                progress_callback("Writing import metadata...", 9, total_steps)
            with timer.measure("import_data"):
                package = ImportDataBuilder(self.context, self.app_version).write_import_data_sheet(
                    writer,
                    metadata,
                    result_sheets,
                )
            with timer.measure("readme"):
                write_readme_sheet(writer, metadata, self.app_version, package)
            if progress_callback:
                progress_callback("Applying formatting...", 10, total_steps)
            with timer.measure("formatting"):
                apply_excel_formatting(writer.book)

        sidecar_path = options.output_path.with_suffix(".result-package.json")
        if progress_callback:
            progress_callback("Writing result package sidecar...", 10, total_steps)
        sidecar_text = json.dumps(package, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        previous_sidecar = sidecar_path.read_bytes() if sidecar_path.exists() else None
        workbook_published = False
        try:
            with timer.measure("sidecar"):
                sidecar_path.write_text(sidecar_text, encoding="utf-8")
            # Publish only a complete workbook. On failure the old workbook is
            # untouched and its old sidecar can be restored without losing data.
            with timer.measure("workbook"):
                with TemporaryDirectory(
                    prefix=".rps-export-", dir=options.output_path.parent
                ) as staging:
                    staged_workbook = Path(staging) / options.output_path.name
                    staged_workbook.write_bytes(workbook_buffer.getvalue())
                    staged_workbook.replace(options.output_path)
                    workbook_published = True
        except Exception:
            # A staging-directory cleanup failure after publication must not
            # undo the sidecar of an already-complete pair.
            if not workbook_published:
                if previous_sidecar is None:
                    sidecar_path.unlink(missing_ok=True)
                else:
                    sidecar_path.write_bytes(previous_sidecar)
            raise
        finally:
            workbook_buffer.close()

        if progress_callback:
            progress_callback("Export complete!", total_steps, total_steps)

        logger.info(
            "export_project_excel.complete",
            extra={
                "output_path": str(options.output_path),
                "sidecar_path": str(sidecar_path),
                "timings": timer.as_list(),
            },
        )

    def _write_result_data_sheets(
        self,
        writer,
        metadata: dict,
        options: "ProjectExportExcelOptions",
        progress_callback: Optional[Callable] = None,
    ) -> dict:
        if options.result_set_ids:
            result_sets = [rs for rs in metadata["result_sets"] if rs.id in options.result_set_ids]
        else:
            result_sets = metadata["result_sets"]

        if not result_sets:
            return {"global": [], "element": [], "joint": []}

        discovery = ExportDiscovery(self.context.session, self.context)
        result_sheets = {"global": [], "element": [], "joint": []}
        for result_set in result_sets:
            discovered = discovery.discover_and_write(
                writer,
                result_set.id,
                result_sets,
                progress_callback,
            )
            for scope in result_sheets:
                result_sheets[scope].extend(discovered.get(scope, []))
        return result_sheets

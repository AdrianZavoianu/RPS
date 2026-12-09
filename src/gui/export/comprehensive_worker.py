"""Comprehensive export worker."""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

import pandas as pd
from PyQt6.QtCore import QThread, pyqtSignal

from services.export.service import ExportService
from services.export.utils import export_display_name, unique_excel_sheet_name
from services.data_access import DataAccessService
from utils.error_handling import handle_worker_error, log_exception

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Table:
    """One exported table: a result type's, or one pushover curve case's."""

    name: str  # the result type's display name, or the curve's case name
    frame: pd.DataFrame
    is_curve: bool = False


class ComprehensiveExportWorker(QThread):
    """Background worker for comprehensive export operations."""

    progress = pyqtSignal(str, int, int)
    # success, message, output_path, errors (items that failed; a success with errors is partial)
    finished = pyqtSignal(bool, str, str, list)

    def __init__(
        self,
        context,
        result_service,
        result_set_ids,
        result_types,
        format_type,
        is_combined,
        output_file,
        output_folder,
        analysis_context="NLTHA",
    ):
        super().__init__()
        self.context = context
        self.result_service = result_service
        self.result_set_ids = result_set_ids
        self.result_types = result_types
        self.format_type = format_type
        self.is_combined = is_combined
        self.output_file = output_file
        self.output_folder = output_folder
        self.analysis_context = analysis_context

    def run(self):
        """Execute comprehensive export."""
        self.errors: list = []
        try:
            if self.is_combined:
                self._export_combined()
            else:
                self._export_per_file()
        except Exception as e:
            error_msg = handle_worker_error(e, "Export failed")
            self.finished.emit(False, error_msg, "", self.errors)

    def _record_error(self, item: str, exc: Exception) -> None:
        """Log a failed item; the export goes on and reports it at the end."""
        log_exception(exc, f"Error exporting {item}")
        self.errors.append(f"{item}: {exc}")

    def _tables(
        self, export_service: ExportService, result_set_id: int, set_name: str, result_type: str
    ) -> Optional[List[_Table]]:
        """The tables of one result type of one result set: [] without data, None on failure."""
        try:
            if result_type == "Curves":
                return [
                    _Table(case_name, frame, is_curve=True)
                    for case_name, frame in export_service.get_curve_frames(result_set_id)
                ]
            frame = export_service.get_export_frame(
                result_set_id, result_type, self.analysis_context == "Pushover"
            )
        except Exception as e:
            self._record_error(f"{set_name} - {result_type}", e)
            return None
        return [] if frame is None else [_Table(export_display_name(result_type), frame)]

    def _result_set_names(self) -> dict:
        names = DataAccessService(self.context.session).get_result_set_names(self.result_set_ids)
        return {rs_id: names.get(rs_id, f"RS{rs_id}") for rs_id in self.result_set_ids}

    @staticmethod
    def _skipped_note(skipped: List[str], what: str) -> str:
        note = f"\n\nSkipped {len(skipped)} {what} (no data): {', '.join(skipped[:5])}"
        if len(skipped) > 5:
            note += f" and {len(skipped) - 5} more..."
        return note

    def _export_combined(self):
        """Export all result types from all result sets to single Excel file."""
        total_operations = len(self.result_types) * len(self.result_set_ids)
        current_operation = 0
        self.progress.emit("Preparing combined export...", 0, total_operations)

        export_service = ExportService(self.context, self.result_service)
        exported_count = 0
        skipped = []

        with pd.ExcelWriter(self.output_file, engine="openpyxl") as writer:
            for result_set_id, set_name in self._result_set_names().items():
                for result_type in self.result_types:
                    current_operation += 1
                    self.progress.emit(
                        f"Exporting {set_name} - {result_type}...",
                        current_operation,
                        total_operations,
                    )
                    tables = self._tables(export_service, result_set_id, set_name, result_type)
                    if tables is None:
                        continue
                    if not tables:
                        skipped.append(f"{set_name}_{result_type}")
                    for table in tables:
                        sheet_name = unique_excel_sheet_name(writer, f"{set_name}_{table.name}")
                        table.frame.to_excel(writer, sheet_name=sheet_name, index=False)
                        exported_count += 1

            # openpyxl drops its default sheet on open; a workbook with zero sheets
            # is written as a corrupt file. Guarantee at least one valid sheet.
            if exported_count == 0:
                pd.DataFrame(
                    {"Message": ["No data available for the selected result types / result sets."]}
                ).to_excel(writer, sheet_name="No Data", index=False)

        if exported_count == 0:
            if self.output_file.exists():
                try:
                    self.output_file.unlink()
                except Exception:
                    pass
            error_msg = "No data available for the selected result types / result sets."
            if skipped:
                error_msg += f"\nSkipped: {', '.join(skipped)}"
            self.finished.emit(False, error_msg, "", self.errors)
            return

        message = f"Successfully exported {exported_count} sheets ({len(self.result_set_ids)} result sets × {len(self.result_types)} result types)!"
        if skipped:
            message += self._skipped_note(skipped, "items")
        self.finished.emit(True, message, str(self.output_file), self.errors)

    def _export_per_file(self):
        """Export results to files.

        For Excel format: Creates one Excel file per result set (all types as sheets).
        For CSV format: Creates one CSV file per result type per result set.
        """
        self.output_folder.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        if self.format_type == "excel":
            self._export_excel_per_result_set(timestamp)
        else:
            self._export_csv_per_file(timestamp)

    def _export_excel_per_result_set(self, timestamp):
        """Export one Excel file per result set with all result types as sheets."""
        export_service = ExportService(self.context, self.result_service)
        total_operations = len(self.result_set_ids)
        current_operation = 0
        exported_count = 0
        skipped = []

        self.progress.emit("Preparing export...", 0, total_operations)

        for result_set_id, set_name in self._result_set_names().items():
            current_operation += 1
            self.progress.emit(f"Exporting {set_name}...", current_operation, total_operations)

            filename = f"{set_name}_{self.analysis_context}_Results_{timestamp}.xlsx"
            output_path = self.output_folder / filename
            sheets_written = 0

            try:
                with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
                    for result_type in self.result_types:
                        for table in (
                            self._tables(export_service, result_set_id, set_name, result_type) or []
                        ):
                            name = f"Curve_{table.name}" if table.is_curve else table.name
                            sheet_name = unique_excel_sheet_name(writer, name)
                            table.frame.to_excel(writer, sheet_name=sheet_name, index=False)
                            sheets_written += 1

                    if sheets_written == 0:
                        # Guarantee at least one sheet so openpyxl doesn't crash on save
                        pd.DataFrame(
                            {"Message": ["No data available for the selected result types."]}
                        ).to_excel(writer, sheet_name="No Data", index=False)

                if sheets_written > 0:
                    exported_count += 1
                else:
                    skipped.append(set_name)
                    if output_path.exists():
                        try:
                            output_path.unlink()
                        except Exception:
                            pass

            except Exception as e:
                self._record_error(f"{set_name} workbook", e)
                if output_path.exists():
                    try:
                        output_path.unlink()
                    except Exception:
                        pass

        if exported_count == 0:
            error_msg = "No data available for the selected result types / result sets."
            if skipped:
                error_msg += f"\nSkipped: {', '.join(skipped)}"
            self.finished.emit(False, error_msg, "", self.errors)
            return

        message = f"Successfully exported {exported_count} Excel file(s) with {len(self.result_types)} result type(s) each!"
        if skipped:
            message += self._skipped_note(skipped, "result set(s)")
        self.finished.emit(True, message, str(self.output_folder), self.errors)

    def _export_csv_per_file(self, timestamp):
        """Export one CSV file per result type per result set (one per case for curves)."""
        export_service = ExportService(self.context, self.result_service)
        total_operations = len(self.result_types) * len(self.result_set_ids)
        current_operation = 0
        exported_count = 0
        skipped = []

        self.progress.emit("Preparing export folder...", 0, total_operations)

        for result_set_id, set_name in self._result_set_names().items():
            for result_type in self.result_types:
                current_operation += 1
                self.progress.emit(
                    f"Exporting {set_name} - {result_type}...",
                    current_operation,
                    total_operations,
                )
                tables = self._tables(export_service, result_set_id, set_name, result_type)
                if tables is None:
                    continue
                if not tables:
                    skipped.append(f"{set_name}_{result_type}")
                for table in tables:
                    name = f"Curve_{table.name}" if table.is_curve else table.name
                    path = self.output_folder / (
                        f"{set_name}_{self.analysis_context}_{name}_{timestamp}.csv"
                    )
                    try:
                        table.frame.to_csv(path, index=False)
                    except Exception as e:
                        self._record_error(f"{set_name} - {result_type}", e)
                        continue
                    exported_count += 1

        message = f"Successfully exported {exported_count} CSV file(s)!"
        if skipped:
            message += self._skipped_note(skipped, "items")
        self.finished.emit(True, message, str(self.output_folder), self.errors)

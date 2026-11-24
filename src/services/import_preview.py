"""Preview helpers for Excel import workflow."""

from __future__ import annotations

import json
import logging
from io import BytesIO
from pathlib import Path

import pandas as pd

from services.import_models import ImportPreview
from services.result_package import LEGACY_WARNING, digest, is_legacy, validate

logger = logging.getLogger(__name__)


def workbook_document(workbook: bytes) -> dict:
    """Read the metadata from the same immutable bytes shown in a launch review."""
    frame = pd.read_excel(BytesIO(workbook), sheet_name="IMPORT_DATA")
    document = json.loads("".join(str(x) for x in frame["import_metadata"] if pd.notna(x)))
    if not isinstance(document, dict):
        raise ValueError("IMPORT_DATA must contain a JSON object")
    return document


def workbook_rows(document: dict) -> dict[str, int]:
    """Count input rows, never inferred engineering entities or imported rows."""
    rows = {}
    for group in ("normalized_data", "cache_data"):
        for category, values in document.get(group, {}).items():
            if not isinstance(values, list):
                raise ValueError(f"{group}.{category} must contain workbook rows")
            rows[f"{group}.{category}"] = len(values)
    return rows


def preview_import(excel_path: Path | bytes) -> ImportPreview:
    """Preview Excel file before importing.

    Validates file structure and returns summary without creating project.
    """
    warnings = []
    can_import = True

    try:
        if isinstance(excel_path, bytes):
            excel_path = BytesIO(excel_path)
        # Read IMPORT_DATA sheet (may be split across multiple rows)
        import_data_df = pd.read_excel(excel_path, sheet_name="IMPORT_DATA")

        # Concatenate all rows to reassemble the JSON
        json_chunks = import_data_df["import_metadata"].tolist()
        json_str = "".join(str(chunk) for chunk in json_chunks if pd.notna(chunk))

        import_metadata = json.loads(json_str)

        legacy = is_legacy(import_metadata)
        package_version = "legacy" if legacy else str(import_metadata["schema_version"])
        refusals = validate(import_metadata)
        warnings.extend(refusals)
        can_import = not refusals
        producer = ""
        digest_state = "absent"
        if legacy:
            warnings.append(LEGACY_WARNING)
        else:
            producer_info = import_metadata.get("producer")
            if isinstance(producer_info, dict):
                producer = " ".join(
                    str(producer_info[key])
                    for key in ("software", "version")
                    if producer_info.get(key)
                )
            if "digest" in import_metadata:
                try:
                    verified = import_metadata["digest"] == digest(import_metadata)
                except (TypeError, ValueError):
                    verified = False
                digest_state = "verified" if verified else "mismatch"

        project_info = import_metadata.get("project", {})
        result_sheets = import_metadata.get("result_sheet_mapping", {})

        logger.debug("Preview result_sheet_mapping: %s", result_sheets)

        # A versioned package is its IMPORT_DATA document; other sheets are the
        # producer's presentation. Legacy workbooks keep the original layout check.
        if isinstance(excel_path, BytesIO):
            excel_path.seek(0)
        with pd.ExcelFile(excel_path) as xl_file:
            sheet_names = xl_file.sheet_names
        logger.debug("Preview Excel sheets: %s", sheet_names)
        if legacy:
            required_sheets = ["README", "Result Sets", "Load Cases", "Stories", "IMPORT_DATA"]
        else:
            required_sheets = ["IMPORT_DATA"]
        missing_sheets = [s for s in required_sheets if s not in sheet_names]

        if missing_sheets:
            warnings.append(f"Missing required sheets: {', '.join(missing_sheets)}")
            can_import = False

        # Validate result data sheets exist
        all_result_types = (
            result_sheets.get("global", [])
            + result_sheets.get("element", [])
            + result_sheets.get("joint", [])
        )
        missing_data = [rt for rt in all_result_types if rt[:31] not in sheet_names]

        if missing_data:
            warnings.append(f"Missing result data sheets: {', '.join(missing_data)}")

        return ImportPreview(
            project_name=project_info.get("name", "Unknown"),
            description=project_info.get("description", ""),
            created_at=project_info.get("created_at", ""),
            exported_at=import_metadata.get("export_timestamp", ""),
            result_sets_count=len(import_metadata.get("result_sets", [])),
            load_cases_count=len(import_metadata.get("load_cases", [])),
            stories_count=len(import_metadata.get("stories", [])),
            elements_count=len(import_metadata.get("elements", [])),
            result_types=all_result_types,
            warnings=warnings,
            can_import=can_import,
            package_version=package_version,
            producer=producer,
            digest_state=digest_state,
        )

    except Exception as exc:
        logger.exception("Failed to preview import for %s", excel_path)
        return ImportPreview(
            project_name="Error",
            description="",
            created_at="",
            exported_at="",
            result_sets_count=0,
            load_cases_count=0,
            stories_count=0,
            elements_count=0,
            result_types=[],
            warnings=[f"Failed to read Excel file: {str(exc)}"],
            can_import=False,
        )


__all__ = ["preview_import"]

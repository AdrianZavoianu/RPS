"""Real DES folder -> application export -> workbook import -> export parity."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import pandas as pd
from sqlalchemy import select

from database.base import Base
from processing.folder_importer import EnhancedFolderImporter
from services.export.service import ExportService, ProjectExportExcelOptions
from services.import_models import ImportProjectExcelOptions
from services.import_service import ImportService
from services.project_runtime import build_project_runtime
from services.project_service import ensure_project_context
from services.result_package import digest, validate

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "test_input" / "Typical NLTHA DES"
FIXTURE = ROOT / "tests" / "resources" / "result_package" / "typical-des-v0.xlsx"
COMMAND = (
    "pipenv run pytest tests/integration/test_result_package_round_trip.py "
    "-q --write-result-package-fixture"
)
PACKAGE_TABLES = (
    "story_drifts",
    "story_accelerations",
    "story_forces",
    "story_displacements",
    "absolute_maxmin_drifts",
    "quad_rotations",
    "wall_shears",
    "global_results_cache",
    "element_results_cache",
    "joint_results_cache",
)


def document_bytes(document: dict) -> bytes:
    """Compare types and list order too; do not canonicalize integral floats."""
    return json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def masked_document_bytes(document: dict) -> bytes:
    """Mask only producer and the three explicitly named timestamp locations."""
    assert validate(document) == []
    masked = deepcopy(document)
    masked["producer"] = "<producer>"
    masked["export_timestamp"] = "<timestamp>"
    masked["project"]["created_at"] = "<timestamp>"
    for result_set in masked["result_sets"]:
        result_set["created_at"] = "<timestamp>"
    # Original digests are verified above. Recompute the derived checksum after
    # masking, rather than ignoring arbitrary differences in the digest field.
    masked["digest"] = digest(masked)
    return document_bytes(masked)


def read_pair(workbook: Path, sidecar: Path) -> dict:
    chunks = pd.read_excel(workbook, sheet_name="IMPORT_DATA")["import_metadata"]
    document = json.loads("".join(str(chunk) for chunk in chunks if pd.notna(chunk)))
    assert document_bytes(document) == document_bytes(json.loads(sidecar.read_text("utf-8")))
    assert validate(document) == []
    return document


def export_project(context, path: Path) -> dict:
    runtime = build_project_runtime(context)
    try:
        ExportService(context, runtime.result_service).export_project_excel(
            ProjectExportExcelOptions(path)
        )
    finally:
        runtime.dispose()
    return read_pair(path, path.with_suffix(".result-package.json"))


def database_rows(context) -> dict:
    """Compare every represented table column, resolving database-local IDs by name."""
    with context.session() as session:
        names = {}
        for table_name in ("projects", "result_sets", "stories", "load_cases", "elements"):
            table = Base.metadata.tables[table_name]
            names[table_name] = dict(session.execute(select(table.c.id, table.c.name)).all())
        category_table = Base.metadata.tables["result_categories"]
        names["result_categories"] = {
            row.id: (names["result_sets"][row.result_set_id], row.category_name, row.category_type)
            for row in session.execute(select(category_table))
        }
        result = {}
        for table_name in PACKAGE_TABLES:
            table = Base.metadata.tables[table_name]
            rows = []
            for record in session.execute(select(table).order_by(table.c.id)).mappings():
                row = {}
                for column in table.columns:
                    if column.name in {"id", "created_at", "last_updated"}:
                        continue
                    value = record[column.name]
                    if column.foreign_keys and value is not None:
                        target = next(iter(column.foreign_keys)).column.table.name
                        value = names[target][value]
                    row[column.name] = value
                rows.append(row)
            result[table_name] = rows
        return result


def test_typical_des_round_trip(isolated_application_storage, tmp_path, request):
    isolated_application_storage("source")
    context_a = ensure_project_context("Typical NLTHA DES", "Typical NLTHA DES reference input")
    importer = EnhancedFolderImporter(
        folder_path=str(INPUT),
        project_name=context_a.name,
        result_set_name="DES",
        session_factory=context_a.session_factory(),
    )
    # Folder import in the desktop is deliberately nonrecursive.
    assert [path.name for path in importer.excel_files] == ["711Vic_DES180_all.xlsx"]
    stats = importer.import_all()
    assert stats.errors == []
    assert stats.files_processed == stats.files_total == 1
    assert stats.project_stories > 0
    assert stats.project_load_cases > 0
    rows_a = database_rows(context_a)
    workbook_a = tmp_path / "source.xlsx"
    document_a = export_project(context_a, workbook_a)
    repeated = export_project(context_a, tmp_path / "repeated.xlsx")
    assert masked_document_bytes(document_a) == masked_document_bytes(repeated)

    # A fresh catalog permits the original name/slug; neither is masked.
    isolated_application_storage("restored")
    service = ImportService()
    preview = service.preview_import(workbook_a)
    assert preview.can_import
    assert preview.digest_state == "verified"
    context_b = service.import_project_excel(ImportProjectExcelOptions(workbook_a))
    assert context_a.db_path != context_b.db_path
    rows_b = database_rows(context_b)
    for table_name in PACKAGE_TABLES:
        assert document_bytes(rows_a[table_name]) == document_bytes(rows_b[table_name]), table_name
    document_b = export_project(context_b, tmp_path / "restored.xlsx")
    for section in ("normalized_data", "cache_data"):
        assert document_bytes(document_a[section]) == document_bytes(document_b[section]), section
    assert masked_document_bytes(document_a) == masked_document_bytes(document_b), (
        "Round-trip documents differ; result_sheet_mapping before/after: "
        f"{document_a['result_sheet_mapping']} / {document_b['result_sheet_mapping']}"
    )

    if request.config.getoption("--write-result-package-fixture"):
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(workbook_a, FIXTURE)
        shutil.copyfile(
            workbook_a.with_suffix(".result-package.json"), FIXTURE.with_suffix(".json")
        )
        commit = subprocess.check_output(
            ["git", "-c", f"safe.directory={ROOT.as_posix()}", "rev-parse", "HEAD"],
            cwd=ROOT,
            text=True,
        ).strip()
        input_file = importer.excel_files[0]
        FIXTURE.with_suffix(".source").write_text(
            f"Input: {INPUT.relative_to(ROOT).as_posix()}\n"
            f"Workbook: {input_file.name} (nonrecursive application folder import)\n"
            f"Input SHA256: {hashlib.sha256(input_file.read_bytes()).hexdigest()}\n"
            f"Application commit: {commit}\n"
            f"Command: {COMMAND}\n"
            "Fixture JSON is the unchanged application sidecar, named typical-des-v0.json.\n",
            encoding="utf-8",
        )

    fixture_document = read_pair(FIXTURE, FIXTURE.with_suffix(".json"))
    assert masked_document_bytes(document_a) == masked_document_bytes(fixture_document)

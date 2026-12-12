"""DES folder -> application export -> workbook import -> export parity.

CI runs the round trip on committed fixtures; the Typical DES reference (a real project
workbook under RPS_LOCAL_DATA) also runs it and pins the committed package fixture.
"""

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

from tests.conftest import RPS_LOCAL_DATA

ROOT = Path(__file__).resolve().parents[2]
RESOURCES = ROOT / "tests" / "resources"
TYPICAL_WORKBOOK = "test_input/Typical NLTHA DES/711Vic_DES180_all.xlsx"  # under RPS_LOCAL_DATA
CI_WORKBOOKS = (
    RESOURCES / "nltha" / "global_trimmed.xlsx",
    RESOURCES / "nltha" / "braces_trimmed.xlsx",
    RESOURCES / "nltha" / "joint_results_trimmed.xlsx",
)
FIXTURE = RESOURCES / "result_package" / "typical-des-v0.xlsx"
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


def round_trip(storage, folder: Path, tmp_path: Path):
    """Import `folder`, export it, import the export into a fresh catalog, export again.

    Returns the first export's document, its workbook and the folder importer.
    """
    storage("source")
    context_a = ensure_project_context("Typical NLTHA DES", "Typical NLTHA DES reference input")
    importer = EnhancedFolderImporter(
        folder_path=str(folder),
        project_name=context_a.name,
        result_set_name="DES",
        session_factory=context_a.session_factory(),
    )
    stats = importer.import_all()
    assert stats.errors == []
    assert stats.files_processed == stats.files_total == len(importer.excel_files)
    assert stats.project_stories > 0
    assert stats.project_load_cases > 0
    rows_a = database_rows(context_a)
    workbook_a = tmp_path / "source.xlsx"
    document_a = export_project(context_a, workbook_a)
    repeated = export_project(context_a, tmp_path / "repeated.xlsx")
    assert masked_document_bytes(document_a) == masked_document_bytes(repeated)

    # A fresh catalog permits the original name/slug; neither is masked.
    storage("restored")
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
    return document_a, workbook_a, importer, rows_a


def test_round_trip_on_committed_fixtures(isolated_application_storage, tmp_path):
    folder = tmp_path / "input"
    folder.mkdir()
    for workbook in CI_WORKBOOKS:
        shutil.copy(workbook, folder)

    _, _, _, rows = round_trip(isolated_application_storage, folder, tmp_path)

    for table_name in (
        "story_drifts",
        "global_results_cache",
        "element_results_cache",
        "joint_results_cache",
    ):
        assert rows[table_name], table_name


def test_typical_des_round_trip(isolated_application_storage, tmp_path, request, project_workbook):
    input_dir = Path(project_workbook(TYPICAL_WORKBOOK)).parent
    document_a, workbook_a, importer, _ = round_trip(
        isolated_application_storage, input_dir, tmp_path
    )
    # Folder import in the desktop is deliberately nonrecursive.
    assert [path.name for path in importer.excel_files] == ["711Vic_DES180_all.xlsx"]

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
            f"Input: {input_dir.relative_to(RPS_LOCAL_DATA).as_posix()}\n"
            f"Workbook: {input_file.name} (nonrecursive application folder import)\n"
            f"Input SHA256: {hashlib.sha256(input_file.read_bytes()).hexdigest()}\n"
            f"Application commit: {commit}\n"
            f"Command: {COMMAND}\n"
            "Fixture JSON is the unchanged application sidecar, named typical-des-v0.json.\n",
            encoding="utf-8",
        )

    fixture_document = read_pair(FIXTURE, FIXTURE.with_suffix(".json"))
    assert masked_document_bytes(document_a) == masked_document_bytes(fixture_document)

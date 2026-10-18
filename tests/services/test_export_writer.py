from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
from openpyxl import load_workbook
import pytest

from services.export.excel_writer import ProjectExcelExporter
from services.export.import_data import ImportDataBuilder
from services.export.service import ProjectExportExcelOptions
from services.export.writer import ExportWriter
from services.result_package import digest, validate


def test_export_writer_writes_excel_and_csv(tmp_path):
    df = pd.DataFrame([{"a": 1, "b": "x"}])
    writer = ExportWriter()

    excel_path = tmp_path / "out.xlsx"
    csv_path = tmp_path / "out.csv"

    writer.write_dataset(df, excel_path, "excel")
    writer.write_dataset(df, csv_path, "csv")

    # Files should exist and be non-empty
    assert excel_path.exists() and excel_path.stat().st_size > 0
    assert csv_path.exists() and csv_path.stat().st_size > 0


@pytest.fixture
def project_export(monkeypatch, tmp_path):
    """Isolate database access; exercise the real package and workbook writers."""
    metadata = {
        "catalog_project": SimpleNamespace(
            name="Synthetic export 雪",
            slug="synthetic-export",
            description="Test only",
            created_at=datetime(2024, 1, 1),
        ),
        "summary": SimpleNamespace(result_sets=1, load_cases=1, stories=1),
        "result_sets": [
            SimpleNamespace(id=1, name="DES", description="", created_at=datetime(2024, 1, 2))
        ],
        "result_categories": [
            SimpleNamespace(result_set_id=1, category_name="Envelopes", category_type="Global")
        ],
        "load_cases": [SimpleNamespace(name="LC1", description="")],
        "stories": [SimpleNamespace(name="Roof", sort_order=0, elevation=1.0)],
        "elements": [SimpleNamespace(name="W1", unique_name="W1", element_type="Wall")],
    }
    normalized = {
        "story_drifts": [
            {"story_name": "Roof", "load_case_name": "LC1", "direction": "X", "drift": 0.01}
        ],
        "story_accelerations": [],
        "story_forces": [],
        "story_displacements": [],
        "absolute_maxmin_drifts": [],
        "quad_rotations": [],
        "wall_shears": [],
    }
    caches = {
        "global_cache": [
            {
                "result_set_name": "DES",
                "story_name": "Roof",
                "result_type": "Drifts",
                "story_sort_order": 0,
                "results_matrix": {"LC1_X": "0.01"},
            }
        ],
        "element_cache": [],
        "joint_cache": [],
    }
    for name, rows in {**normalized, **caches}.items():
        monkeypatch.setattr(
            ImportDataBuilder,
            f"_serialize_{name}",
            lambda self, session, rows=rows: deepcopy(rows),
        )
    monkeypatch.setattr(
        "services.export.excel_writer.ExportMetadataBuilder.build_metadata", lambda self: metadata
    )
    results = pd.DataFrame([{"Story": "Roof", "LC1": 0.01}])

    def write_results(self, writer, metadata, options, progress_callback):
        results.to_excel(writer, sheet_name="Drifts_X", index=False)
        return {"global": ["Drifts_X"], "element": [], "joint": []}

    monkeypatch.setattr(ProjectExcelExporter, "_write_result_data_sheets", write_results)
    context = SimpleNamespace(slug="synthetic-export", session=lambda: nullcontext())
    exporter = ProjectExcelExporter(context, None, "test-version")
    options = ProjectExportExcelOptions(output_path=tmp_path / "project.v0.xlsx")
    return exporter, options, metadata, normalized, caches, results


@pytest.mark.parametrize(
    "description, expected_multichunk",
    [("Test only", False), ("Unicode 雪 and café. " * 1200, True)],
    ids=["single-chunk", "multi-chunk"],
)
def test_project_export_writes_one_v0_document_to_workbook_and_sidecar(
    project_export, description, expected_multichunk
):
    exporter, options, metadata, normalized, caches, results = project_export
    metadata["catalog_project"].description = description
    progress = []
    exporter.export_project_excel(options, lambda message, current, total: progress.append(message))

    chunks = pd.read_excel(options.output_path, sheet_name="IMPORT_DATA")["import_metadata"]
    assert all(len(chunk) <= 30000 for chunk in chunks)
    assert (len(chunks) > 1) is expected_multichunk
    document = json.loads("".join(chunks))
    sidecar = options.output_path.with_suffix(".result-package.json")
    text = sidecar.read_text(encoding="utf-8")
    assert text.startswith('{\n  "version":')
    assert text.endswith("\n")
    assert "雪" in text
    assert json.loads(text) == document
    assert validate(document) == []
    assert digest(document) == document["digest"]
    assert document["version"] == "test-version"
    assert datetime.fromisoformat(document["export_timestamp"]).tzinfo is None
    assert document["producer"]["software"] == "RPS"
    assert document["producer"]["version"] == "test-version"
    assert document["producer"]["connector_id"] == "rps.export.excel"
    assert datetime.fromisoformat(document["producer"]["exported_at"]).utcoffset() == timedelta(0)
    assert document["project"]["description"] == description
    assert document["stories"] == [{"name": "Roof", "sort_order": 0, "elevation": 1.0}]
    assert isinstance(document["stories"][0]["elevation"], float)
    assert document["normalized_data"] == normalized
    assert document["cache_data"]["global_results_cache"] == caches["global_cache"]
    assert document["result_sheet_mapping"] == {"global": ["Drifts_X"], "element": [], "joint": []}
    pd.testing.assert_frame_equal(
        pd.read_excel(options.output_path, sheet_name="Drifts_X"), results
    )
    readme = pd.read_excel(options.output_path, sheet_name="README", header=None).dropna()
    readme_values = dict(readme.itertuples(index=False, name=None))
    assert readme_values["Package:"] == document["schema_version"]
    assert readme_values["Digest:"] == document["digest"][:12]
    workbook = load_workbook(options.output_path, read_only=True)
    try:
        assert workbook.sheetnames[0] == "README"
        assert workbook["IMPORT_DATA"].sheet_state == "hidden"
    finally:
        workbook.close()
    assert progress[-1] == "Export complete!"
    assert "Writing result package sidecar..." in progress


def test_sidecar_failure_does_not_report_success(project_export, monkeypatch):
    exporter, options, *_ = project_export
    sidecar = options.output_path.with_suffix(".result-package.json")
    original_write = Path.write_text

    def fail_sidecar(path, *args, **kwargs):
        if path == sidecar:
            assert not options.output_path.exists()
            original_write(path, "partial sidecar", encoding="utf-8")
            raise PermissionError("sidecar write denied")
        return original_write(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_sidecar)
    progress = []
    with pytest.raises(PermissionError, match="sidecar write denied"):
        exporter.export_project_excel(
            options, lambda message, current, total: progress.append(message)
        )
    assert not options.output_path.exists()
    assert not sidecar.exists()
    assert list(options.output_path.parent.iterdir()) == []
    assert "Export complete!" not in progress


@pytest.mark.parametrize("existing_pair", [False, True])
def test_workbook_failure_removes_new_sidecar_and_preserves_existing_files(
    project_export, monkeypatch, existing_pair
):
    exporter, options, *_ = project_export
    sidecar = options.output_path.with_suffix(".result-package.json")
    if existing_pair:
        options.output_path.write_bytes(b"previous workbook")
        sidecar.write_bytes(b"previous sidecar")
    original_write = Path.write_bytes

    def fail_workbook(path, data):
        if path.name == options.output_path.name and path != options.output_path:
            assert validate(json.loads(sidecar.read_text(encoding="utf-8"))) == []
            original_write(path, b"partial workbook")
            raise OSError("workbook write failed")
        return original_write(path, data)

    monkeypatch.setattr(Path, "write_bytes", fail_workbook)
    with pytest.raises(OSError, match="workbook write failed"):
        exporter.export_project_excel(options)
    if existing_pair:
        assert options.output_path.read_bytes() == b"previous workbook"
        assert sidecar.read_bytes() == b"previous sidecar"
        assert set(options.output_path.parent.iterdir()) == {options.output_path, sidecar}
    else:
        assert list(options.output_path.parent.iterdir()) == []


def test_nonfinite_export_value_is_rejected(project_export):
    exporter, options, metadata, *_ = project_export
    metadata["stories"][0].elevation = float("nan")
    with pytest.raises(ValueError, match="Out of range float"):
        exporter.export_project_excel(options)
    assert not options.output_path.with_suffix(".result-package.json").exists()

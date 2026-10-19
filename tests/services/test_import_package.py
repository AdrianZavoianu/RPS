"""Workbook/service contract checks using synthetic data and disposable SQLite."""

from copy import deepcopy
import json
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from database.base import Base
from database.models import (
    GlobalResultsCache,
    Project,
    StoryAcceleration,
    StoryDisplacement,
    StoryDrift,
    StoryForce,
)
from services.import_models import ImportProjectExcelOptions
from services.import_service import ImportService
from services.result_package import LEGACY_WARNING, attach_v0_fields, digest


@pytest.fixture
def package():
    """Explicit synthetic engineering values, used only by this test module."""
    return attach_v0_fields(
        {
            "version": "test-version",
            "export_timestamp": "2026-10-19T00:00:00",
            "project": {
                "name": "Synthetic import",
                "slug": "synthetic-import",
                "description": "Test only",
                "created_at": "2026-10-18T00:00:00",
            },
            "result_sets": [
                {"name": "DES", "description": "Test only", "created_at": "2026-10-18T00:00:00"}
            ],
            "result_categories": [
                {"category_name": "Envelopes", "result_set_name": "DES", "category_type": "Global"}
            ],
            "load_cases": [{"name": "LC1", "description": "Test only"}],
            "stories": [{"name": "Roof", "sort_order": 0, "elevation": 1.0}],
            "elements": [],
            "result_sheet_mapping": {"global": ["Drifts_X"], "element": [], "joint": []},
            "normalized_data": {
                "story_drifts": [
                    {
                        "story_name": "Roof",
                        "load_case_name": "LC1",
                        "direction": "X",
                        "drift": 0.01,
                        "story_sort_order": 0,
                    }
                ],
                "story_accelerations": [
                    {
                        "story_name": "Roof",
                        "load_case_name": "LC1",
                        "result_set_name": "DES",
                        "result_category_name": "Envelopes",
                        "direction": "UX",
                        "acceleration": 0.125,
                        "story_sort_order": 0,
                    }
                ],
                "story_forces": [],
                "story_displacements": [],
                "absolute_maxmin_drifts": [],
                "quad_rotations": [],
                "wall_shears": [],
            },
            "cache_data": {
                "global_results_cache": [
                    {
                        "result_set_name": "DES",
                        "story_name": "Roof",
                        "result_type": "Drifts",
                        "story_sort_order": 0,
                        "results_matrix": {"LC1_X": "0.01"},
                    }
                ],
                "element_results_cache": [],
                "joint_results_cache": [],
            },
        },
        {
            "software": "RPS",
            "version": "test-version",
            "connector_id": "rps.export.excel",
            "exported_at": "2026-10-19T00:00:00Z",
        },
    )


@pytest.fixture
def import_database(monkeypatch, tmp_path):
    """Replace catalog creation; exercise the real metadata/result importers."""
    engine = create_engine(f"sqlite:///{tmp_path / 'import.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    creations = []
    writes = []

    @event.listens_for(engine, "before_cursor_execute")
    def record_write(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")):
            writes.append(statement)

    def create_context(name, description):
        creations.append(name)
        with factory() as session:
            session.add(Project(name=name, description=description))
            session.commit()
        return SimpleNamespace(name=name, session=factory)

    monkeypatch.setattr("services.import_service.ensure_project_context", create_context)
    try:
        yield SimpleNamespace(session=factory, creations=creations, writes=writes)
    finally:
        engine.dispose()


LEGACY_SHEETS = ("README", "Result Sets", "Load Cases", "Stories")


def write_workbook(path, document, omit=()):
    payload = json.dumps(document, separators=(",", ":"))
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        # The service restores from JSON; legacy previews require these sheet names.
        for name in LEGACY_SHEETS:
            if name not in omit:
                pd.DataFrame({"fixture": [name]}).to_excel(writer, sheet_name=name, index=False)
        if "Drifts_X" not in omit:
            pd.DataFrame([{"Story": "Roof", "LC1": 0.01}]).to_excel(
                writer, sheet_name="Drifts_X", index=False
            )
        pd.DataFrame(
            {"import_metadata": [payload[i : i + 30000] for i in range(0, len(payload), 30000)]}
        ).to_excel(writer, sheet_name="IMPORT_DATA", index=False)


def assert_imported(database):
    with database.session() as session:
        assert session.query(Project).count() == 1
        assert session.query(StoryDrift).one().drift == 0.01
        assert session.query(StoryAcceleration).one().acceleration == 0.125
        assert session.query(GlobalResultsCache).one().results_matrix == {"LC1_X": "0.01"}


def test_v0_previews_verified_and_imports(package, import_database, tmp_path):
    path = tmp_path / "valid.xlsx"
    write_workbook(path, package)
    service = ImportService()
    preview = service.preview_import(path)
    assert preview.can_import
    assert preview.package_version == "rps.result-package.v0"
    assert preview.producer == "RPS test-version"
    assert preview.digest_state == "verified"
    assert preview.warnings == []
    context = service.import_project_excel(
        ImportProjectExcelOptions(path, new_project_name="Imported test")
    )
    assert context.name == "Imported test"
    assert import_database.creations == ["Imported test"]
    assert_imported(import_database)


@pytest.mark.parametrize("extra_fields", [False, True], ids=["plain", "unversioned-new-fields"])
def test_legacy_imports_with_warning_even_with_invalid_new_fields(
    package, import_database, tmp_path, caplog, extra_fields
):
    del package["schema_version"]
    if extra_fields:
        package["units"] = {"acceleration": "invalid"}
        package["digest"] = "invalid"
    else:
        for field in ("producer", "units", "conventions", "provenance", "rights", "digest"):
            del package[field]
    # Exercise the existing multi-row reassembly for legacy documents too.
    package["project"]["description"] = "Synthetic Unicode 雪 " * 2000
    path = tmp_path / "legacy.xlsx"
    write_workbook(path, package)
    service = ImportService()
    preview = service.preview_import(path)
    assert preview.can_import
    assert preview.package_version == "legacy"
    assert preview.producer == ""
    assert preview.digest_state == "absent"
    assert preview.warnings == [LEGACY_WARNING]
    service.import_project_excel(ImportProjectExcelOptions(path))
    assert [r.getMessage() for r in caplog.records].count(LEGACY_WARNING) == 1
    assert_imported(import_database)


REFUSALS = [
    ("version", "Unsupported result package version: rps.result-package.v1"),
    *[
        (f"missing:{field}", f"v0 package missing {field}")
        for field in ("producer", "units", "conventions", "provenance", "rights", "digest")
    ],
    ("unit:length", "Unit m for length is not the storage unit mm; convert before export"),
    ("unit:force", "Unit N for force is not the storage unit kN; convert before export"),
    (
        "unit:acceleration",
        "Unit mm/s2 for acceleration is not the storage unit g; convert before export",
    ),
    ("unit:drift", "Unit % for drift is not the storage unit ratio; convert before export"),
    ("digest", "Package digest mismatch"),
]


@pytest.mark.parametrize("fault, message", REFUSALS, ids=[fault for fault, _ in REFUSALS])
def test_service_refuses_before_any_project_or_result_write(
    package, import_database, tmp_path, fault, message
):
    if fault == "version":
        package["schema_version"] = "rps.result-package.v1"
        package["digest"] = digest(package)
    elif fault.startswith("missing:"):
        del package[fault.split(":")[1]]
    elif fault.startswith("unit:"):
        quantity = fault.split(":")[1]
        package["units"][quantity] = {
            "length": "m",
            "force": "N",
            "acceleration": "mm/s2",
            "drift": "%",
        }[quantity]
        package["digest"] = digest(package)
    else:
        package["normalized_data"]["story_drifts"][0]["drift"] = 0.02
    path = tmp_path / "refused.xlsx"
    write_workbook(path, package)
    service = ImportService()
    preview = service.preview_import(path)
    assert not preview.can_import
    assert preview.warnings[0] == message
    expected_digest_state = (
        "absent"
        if fault == "missing:digest"
        else "verified" if fault == "version" or fault.startswith("unit:") else "mismatch"
    )
    assert preview.digest_state == expected_digest_state
    with import_database.session() as session:
        before = session.query(Project).count()
    with pytest.raises(ValueError) as error:
        service.import_project_excel(ImportProjectExcelOptions(path))
    assert str(error.value) == message
    with import_database.session() as session:
        assert session.query(Project).count() == before == 0
    assert import_database.creations == []
    assert import_database.writes == []


def test_import_revalidates_after_successful_preview(package, import_database, tmp_path):
    path = tmp_path / "changed.xlsx"
    write_workbook(path, package)
    service = ImportService()
    assert service.preview_import(path).can_import
    changed = deepcopy(package)
    changed["project"]["description"] = "Changed after preview"
    write_workbook(path, changed)
    with pytest.raises(ValueError, match="^Package digest mismatch$"):
        service.import_project_excel(ImportProjectExcelOptions(path))
    assert import_database.creations == []
    assert import_database.writes == []


def test_null_provenance_imports(package, import_database, tmp_path):
    package["provenance"] = None
    package["digest"] = digest(package)
    path = tmp_path / "null-provenance.xlsx"
    write_workbook(path, package)
    ImportService().import_project_excel(ImportProjectExcelOptions(path))
    assert_imported(import_database)


@pytest.mark.parametrize(
    "field, warning",
    [("story_name", "Missing story_id"), ("load_case_name", "Missing load_case_id")],
)
def test_unknown_names_keep_existing_skip_warning(
    package, import_database, tmp_path, caplog, field, warning
):
    package["normalized_data"]["story_accelerations"][0][field] = "Unknown test name"
    package["digest"] = digest(package)
    path = tmp_path / "unknown-name.xlsx"
    write_workbook(path, package)
    service = ImportService()
    assert service.preview_import(path).can_import
    service.import_project_excel(ImportProjectExcelOptions(path))
    assert warning in caplog.text
    with import_database.session() as session:
        assert session.query(Project).count() == 1
        assert session.query(StoryAcceleration).count() == 0


def test_unreadable_workbook_preview_has_safe_defaults(tmp_path):
    preview = ImportService().preview_import(tmp_path / "missing.xlsx")
    assert not preview.can_import
    assert preview.digest_state == "absent"
    assert preview.producer == ""
    assert preview.warnings[0].startswith("Failed to read Excel file:")


def test_versioned_package_needs_only_import_data_sheet(package, tmp_path):
    # Like the OPS pilot workbook: no presentation sheets, and none named.
    package["result_sheet_mapping"] = {}
    package["digest"] = digest(package)
    path = tmp_path / "import-data-only.xlsx"
    write_workbook(path, package, omit=(*LEGACY_SHEETS, "Drifts_X"))
    with pd.ExcelFile(path) as workbook:
        assert workbook.sheet_names == ["IMPORT_DATA"]
    preview = ImportService().preview_import(path)
    assert preview.can_import
    assert preview.warnings == []
    assert preview.digest_state == "verified"


@pytest.mark.parametrize("missing", LEGACY_SHEETS)
def test_legacy_workbook_missing_a_sheet_is_still_refused(package, tmp_path, missing):
    del package["schema_version"]
    path = tmp_path / "legacy-missing-sheet.xlsx"
    write_workbook(path, package, omit=(missing,))
    preview = ImportService().preview_import(path)
    assert not preview.can_import
    assert preview.warnings == [LEGACY_WARNING, f"Missing required sheets: {missing}"]


def maxmin_row(result_set_name: str = "DES") -> dict:
    """Synthetic evidence linking the test drift to a result set."""
    return {
        "story_name": "Roof",
        "load_case_name": "LC1",
        "result_set_name": result_set_name,
        "direction": "X",
        "absolute_max_drift": 0.01,
        "sign": "positive",
        "original_max": 0.01,
        "original_min": -0.005,
    }


def test_import_recovers_drift_set_and_keeps_category_types_distinct(
    package, import_database, tmp_path
):
    package["result_sets"].append({"name": "MCE"})
    package["result_categories"].extend(
        [
            {"category_name": "Envelopes", "result_set_name": "DES", "category_type": "Joints"},
            {"category_name": "Envelopes", "result_set_name": "MCE", "category_type": "Global"},
        ]
    )
    package["normalized_data"]["absolute_maxmin_drifts"] = [maxmin_row()]
    common = {
        "story_name": "Roof",
        "load_case_name": "LC1",
        "result_set_name": "DES",
        "result_category_name": "Envelopes",
        "story_sort_order": 0,
    }
    package["normalized_data"]["story_forces"] = [dict(common, direction="VX", force=1.25)]
    package["normalized_data"]["story_displacements"] = [
        dict(common, direction="UX", displacement=2.5)
    ]
    package["digest"] = digest(package)
    path = tmp_path / "categories.xlsx"
    write_workbook(path, package)
    ImportService().import_project_excel(ImportProjectExcelOptions(path))
    with import_database.session() as session:
        for model in (StoryDrift, StoryAcceleration, StoryForce, StoryDisplacement):
            category = session.query(model).one().result_category
            assert category.category_name == "Envelopes"
            assert category.category_type == "Global"
            assert category.result_set.name == "DES"


@pytest.mark.parametrize("legacy", [False, True], ids=["v0", "legacy"])
@pytest.mark.parametrize("ambiguity", ["no-evidence", "unknown-set", "multiple-sets", "categories"])
def test_import_preserves_unresolved_drift_without_guessing_or_refusing(
    package, import_database, tmp_path, caplog, ambiguity, legacy
):
    if ambiguity == "unknown-set":
        package["normalized_data"]["absolute_maxmin_drifts"] = [maxmin_row("Unknown")]
    elif ambiguity != "no-evidence":
        package["normalized_data"]["absolute_maxmin_drifts"] = [maxmin_row()]
        if ambiguity == "multiple-sets":
            package["result_sets"].append({"name": "MCE"})
            package["result_categories"].append(
                {"category_name": "Envelopes", "result_set_name": "MCE", "category_type": "Global"}
            )
            package["normalized_data"]["absolute_maxmin_drifts"].append(maxmin_row("MCE"))
        else:
            package["result_categories"].append(
                {"category_name": "Other", "result_set_name": "DES", "category_type": "Global"}
            )
    if legacy:
        del package["schema_version"]
    package["digest"] = digest(package)
    path = tmp_path / "unresolved.xlsx"
    write_workbook(path, package)
    service = ImportService()
    assert service.preview_import(path).can_import
    service.import_project_excel(ImportProjectExcelOptions(path))
    with import_database.session() as session:
        drift = session.query(StoryDrift).one()
        assert drift.drift == 0.01
        assert drift.result_category_id is None
    assert "1 drift rows have no unambiguous Global category" in caplog.text

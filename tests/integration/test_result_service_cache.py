"""Result service caches after a re-import, and comparisons in the requested order (plan R4).

Two result sets are imported from synthetic Story Drifts workbooks through the real folder
importer, and the comparisons go through the project runtime the window uses.
"""

from __future__ import annotations

import pytest

from database.models import ResultSet
from services.project_runtime import build_project_runtime
from services.project_service import ensure_project_context
from tests.integration.test_folder_import_transaction import _folder
from processing.folder_importer import EnhancedFolderImporter


def _import(context, folder, result_set_name, resolution=None):
    stats = EnhancedFolderImporter(
        folder_path=str(folder),
        project_name=context.name,
        result_set_name=result_set_name,
        session_factory=context.session_factory(),
        existing_data_resolution=resolution,
    ).import_all()
    assert stats["errors"] == []
    return stats


@pytest.fixture
def project(isolated_application_storage, tmp_path):
    isolated_application_storage("cache")
    context = ensure_project_context("Cache")
    _import(context, _folder(tmp_path, "des", {"D.xlsx": {"LC1": 0.001}}), "DES")
    _import(context, _folder(tmp_path, "mce", {"M.xlsx": {"LC1": 0.003}}), "MCE")
    runtime = build_project_runtime(context)
    ids = {rs.name: rs.id for rs in runtime.session.query(ResultSet)}
    yield context, runtime, ids
    runtime.dispose()


def _ratio_header(dataset):
    return [column for column in dataset.data.columns if "/" in str(column)]


def test_reversed_selection_gives_the_reversed_ratio(project):
    _, runtime, ids = project
    service = runtime.result_service

    forward = service.get_comparison_dataset("Drifts", "X", [ids["DES"], ids["MCE"]])
    reverse = service.get_comparison_dataset("Drifts", "X", [ids["MCE"], ids["DES"]])

    assert _ratio_header(forward) == ["MCE/DES"]
    assert _ratio_header(reverse) == ["DES/MCE"]
    assert [series.result_set_name for series in reverse.series] == ["MCE", "DES"]


def _load_case_values(dataset):
    """{result set: sorted values} across every load-case panel."""
    values = {}
    for panel in dataset.panels:
        for name, series in panel.values.items():
            values.setdefault(name, []).extend(v for v in series if v is not None)
    return {name: sorted(series) for name, series in values.items()}


@pytest.mark.parametrize("invalidate", ["result_set", "all"])
def test_reimport_refreshes_the_load_case_comparison(project, tmp_path, invalidate):
    context, runtime, ids = project
    service = runtime.result_service
    selection = [ids["DES"], ids["MCE"]]
    before = _load_case_values(service.get_load_case_comparison("Drifts", "X", selection))

    replace = {"LC1": {"Story Drifts": "replace"}}
    _import(context, _folder(tmp_path, "des2", {"D2.xlsx": {"LC1": 0.002}}), "DES", replace)
    runtime.session.expire_all()
    if invalidate == "result_set":
        service.invalidate_result_set(ids["DES"])
    else:
        service.invalidate_all()
    after = _load_case_values(service.get_load_case_comparison("Drifts", "X", selection))

    assert after["MCE"] == pytest.approx(before["MCE"])
    assert after["DES"] == pytest.approx([value * 2 for value in before["DES"]])


def test_invalidation_reloads_stories(project, tmp_path):
    context, runtime, ids = project
    service = runtime.result_service
    assert len(service.get_standard_dataset("Drifts", "X", ids["DES"]).data) == 2

    folder = tmp_path / "taller"
    folder.mkdir()
    from tests.integration import test_folder_import_transaction as helpers

    original = helpers.STORIES
    helpers.STORIES = ["L3", "L2", "L1"]
    try:
        helpers._write_drifts(folder / "T.xlsx", {"LC9": 0.004})
    finally:
        helpers.STORIES = original
    _import(context, folder, "SLE")
    runtime.session.expire_all()
    sle = next(rs.id for rs in runtime.session.query(ResultSet) if rs.name == "SLE")
    service.invalidate_result_set(sle)

    # Stories the service loaded before the import would label L3 "Story <id>"
    assert sorted(service.get_standard_dataset("Drifts", "X", sle).data["Story"]) == [
        "L1",
        "L2",
        "L3",
    ]


def test_invalidating_one_set_keeps_unrelated_comparisons(project):
    _, runtime, ids = project
    service = runtime.result_service
    pair = service.get_comparison_dataset("Drifts", "X", [ids["DES"], ids["MCE"]])
    mce_only = service.get_comparison_dataset("Drifts", "X", [ids["MCE"]])

    service.invalidate_result_set(ids["DES"])

    assert service.get_comparison_dataset("Drifts", "X", [ids["MCE"]]) is mce_only
    assert service.get_comparison_dataset("Drifts", "X", [ids["DES"], ids["MCE"]]) is not pair

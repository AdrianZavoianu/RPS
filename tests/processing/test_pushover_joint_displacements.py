"""Pushover joint displacements: direction detection, and the story-scoped joint cache rows."""

import openpyxl
import pytest

from database.models import JointResultsCache
from database.repositories import (
    CacheRepository,
    JointCacheRepository,
    LoadCaseRepository,
    StoryRepository,
)
from processing.pushover.pushover_joint_importer import PushoverJointImporter
from processing.pushover.pushover_joint_parser import PushoverJointParser
from services.result_service import ResultDataService

HEADER = [
    "Story",
    "Label",
    "Unique Name",
    "Output Case",
    "Case Type",
    "Step Type",
    "Ux",
    "Uy",
    "Uz",
]
UNITS = ["", "", "", "", "", "", "mm", "mm", "mm"]
# (story, label, unique name, case, step, Ux, Uy, Uz), ETABS 711Vic naming plus the
# underscore naming of other projects
ROWS = [
    ("PLR", 1, 171, "Push Modal X", "Max", 260.777, 3.513, -38.201),
    ("PLR", 1, 171, "Push Modal X", "Min", -30.421, -2.911, -43.906),
    ("PLR", 1, 171, "Push Modal Y", "Max", -30.421, 389.451, -43.906),
    ("PLR", 1, 171, "Push Modal Y", "Min", -31.0, -5.0, -44.5),
    ("PLR", 1, 171, "Push_Mod_X+Ecc+", "Max", 120.0, 1.0, -10.0),
    ("PLR", 1, 171, "Push_Mod_X+Ecc+", "Min", -125.5, -1.5, -12.0),
    ("L07", 4, 288, "Push Modal X", "Max", 200.0, 2.0, -3.0),
    ("L07", 4, 288, "Push Modal X", "Min", -10.0, -2.5, -3.5),
    ("L07", 4, 288, "Push Modal Y", "Max", 5.0, 300.0, -3.0),
    ("L07", 4, 288, "Push Modal Y", "Min", -6.0, -1.0, -3.25),
    ("L07", 4, 288, "Push_Mod_X+Ecc+", "Max", 90.0, 1.0, -1.0),
    ("L07", 4, 288, "Push_Mod_X+Ecc+", "Min", -95.0, -1.0, -1.0),
]


@pytest.fixture
def workbook(tmp_path):
    """ETABS layout: a title row, a header row, a units row, then data."""
    path = tmp_path / "push.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Joint Displacements"
    sheet.append(["TABLE:  Joint Displacements"])
    sheet.append(HEADER)
    sheet.append(UNITS)
    for story, label, unique, case, step, ux, uy, uz in ROWS:
        sheet.append([story, label, unique, case, "NonStatic", step, ux, uy, uz])
    book.save(path)
    return path


def test_spaced_and_underscored_case_names_are_found_by_direction(workbook):
    parser = PushoverJointParser(workbook)

    assert parser.get_output_cases("X") == ["Push Modal X", "Push_Mod_X+Ecc+"]
    assert parser.get_output_cases("Y") == ["Push Modal Y"]

    ux = parser.parse("X").displacements_ux
    assert list(ux.columns) == [
        "Story",
        "Label",
        "Unique Name",
        "Push Modal X",
        "Push_Mod_X+Ecc+",
    ]
    # Larger magnitude of the Max and Min step rows, joints in workbook order
    assert ux["Push Modal X"].tolist() == [260.777, 200.0]
    assert ux["Push_Mod_X+Ecc+"].tolist() == [125.5, 95.0]

    uy = parser.parse("Y").displacements_uy
    assert list(uy.columns) == ["Story", "Label", "Unique Name", "Push Modal Y"]
    assert uy["Push Modal Y"].tolist() == [389.451, 300.0]


def test_import_caches_each_component_per_story_and_joint(
    workbook, db_session, sample_project, sample_result_set
):
    stats = PushoverJointImporter(
        project_id=sample_project.id,
        session=db_session,
        result_set_id=sample_result_set.id,
        file_path=workbook,
        selected_load_cases_x=["Push Modal X"],
        selected_load_cases_y=["Push Modal Y"],
    ).import_all()

    assert stats["x_ux_displacements"] == 2
    assert stats["y_uy_displacements"] == 2

    rows = {
        (row.result_type, row.shell_object, row.unique_name): row.results_matrix
        for row in db_session.query(JointResultsCache).all()
    }
    # Same "Story - Label" form as the NLTHA story-scoped joint caches, which the joint
    # dataset provider splits into Story and Label
    assert rows[("JointDisplacements_Ux", "PLR - 1", "171")] == {
        "Push Modal X": 260.777,
        "Push Modal Y": 31.0,
    }
    assert rows[("JointDisplacements_Uy", "L07 - 4", "288")] == {
        "Push Modal X": 2.5,
        "Push Modal Y": 300.0,
    }
    assert rows[("JointDisplacements_Uz", "L07 - 4", "288")] == {
        "Push Modal X": 3.5,
        "Push Modal Y": 3.25,
    }
    assert len(rows) == 6


@pytest.mark.parametrize("component", ["Ux", "Uy", "Uz"])
def test_imported_components_read_back_as_story_scoped_datasets(
    workbook, db_session, sample_project, sample_result_set, component
):
    PushoverJointImporter(
        project_id=sample_project.id,
        session=db_session,
        result_set_id=sample_result_set.id,
        file_path=workbook,
        selected_load_cases_x=["Push Modal X"],
        selected_load_cases_y=["Push Modal Y"],
    ).import_all()
    service = ResultDataService(
        project_id=sample_project.id,
        cache_repo=CacheRepository(db_session),
        story_repo=StoryRepository(db_session),
        load_case_repo=LoadCaseRepository(db_session),
        joint_cache_repo=JointCacheRepository(db_session),
        session=db_session,
    )

    dataset = service.get_joint_dataset(
        f"JointDisplacements_{component}", sample_result_set.id, is_pushover=True
    )

    assert sorted(dataset.data["Story"]) == ["L07", "PLR"]
    assert sorted(dataset.data["Label"]) == ["1", "4"]
    assert dataset.load_case_columns == ["Push Modal X", "Push Modal Y"]
    assert dataset.summary_columns == []
    # The workbook's units row says mm, which the importer stores unconverted
    assert dataset.config.unit == "mm"
    assert dataset.config.decimal_places == 1
    assert dataset.meta.display_name == f"Joint Displacements - {component} [mm]"

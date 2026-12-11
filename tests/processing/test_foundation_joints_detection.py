"""Tests for automatic foundation joint detection.

Validates the :func:`detect_foundation_joints` helper and the fallback
behaviour of :meth:`ExcelParser.get_foundation_joints` when the ``Fou``
sheet is absent.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from processing.excel_parser import (
    ExcelParser,
    detect_foundation_joints,
    FOUNDATION_LATERAL_TOLERANCE_MM,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_jd_df(
    joints: dict[str, dict],
    story: str = "Base",
) -> pd.DataFrame:
    """Build a minimal Joint Displacements DataFrame.

    Args:
        joints: Mapping of ``{unique_name: {"Ux": ..., "Uy": ..., "Uz": ...}}``.
                Missing keys default to 0.0.
        story: Story value assigned to every row.

    Returns:
        DataFrame with columns Story, Label, Unique Name, Output Case,
        Step Type, Ux, Uy, Uz — one row per joint.
    """
    rows = []
    for idx, (name, vals) in enumerate(joints.items(), start=1):
        rows.append(
            {
                "Story": story,
                "Label": idx,
                "Unique Name": name,
                "Output Case": "EQ1",
                "Step Type": "Max",
                "Ux": vals.get("Ux", 0.0),
                "Uy": vals.get("Uy", 0.0),
                "Uz": vals.get("Uz", 0.0),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# detect_foundation_joints — unit tests
# ---------------------------------------------------------------------------


class TestDetectFoundationJoints:
    """Unit tests for the :func:`detect_foundation_joints` function."""

    def test_empty_dataframe_returns_empty(self):
        df = pd.DataFrame(columns=["Story", "Unique Name", "Ux", "Uy", "Uz"])
        assert detect_foundation_joints(df) == []

    def test_base_story_restrained_joints_detected(self):
        """Joints on 'Base' with Ux=0, Uy=0, Uz≠0 should be detected."""
        df = _make_jd_df(
            {
                "101": {"Ux": 0.0, "Uy": 0.0, "Uz": -5.0},
                "102": {"Ux": 0.0, "Uy": 0.0, "Uz": -3.2},
            },
            story="Base",
        )
        result = detect_foundation_joints(df)
        assert result == ["101", "102"]

    def test_base_story_case_insensitive(self):
        """Story name matching should be case-insensitive."""
        df = _make_jd_df(
            {"201": {"Ux": 0.0, "Uy": 0.0, "Uz": -1.0}},
            story="base",
        )
        assert detect_foundation_joints(df) == ["201"]

    def test_rejects_superstructure_joints(self):
        """Joints with significant lateral displacement should be excluded."""
        df = _make_jd_df(
            {
                "101": {"Ux": 0.0, "Uy": 0.0, "Uz": -5.0},
                "301": {"Ux": 50.0, "Uy": 30.0, "Uz": -2.0},
            },
            story="Base",
        )
        result = detect_foundation_joints(df)
        assert "101" in result
        assert "301" not in result

    def test_rejects_fixed_supports_with_zero_uz(self):
        """Joints with Uz == 0 (rigid supports) should be excluded."""
        df = _make_jd_df(
            {
                "101": {"Ux": 0.0, "Uy": 0.0, "Uz": -5.0},
                "999": {"Ux": 0.0, "Uy": 0.0, "Uz": 0.0},
            },
            story="Base",
        )
        result = detect_foundation_joints(df)
        assert "101" in result
        assert "999" not in result

    def test_tolerates_solver_noise(self):
        """Small Ux/Uy values within solver noise should still pass."""
        tiny = FOUNDATION_LATERAL_TOLERANCE_MM / 10  # well below threshold
        df = _make_jd_df(
            {"101": {"Ux": tiny, "Uy": -tiny, "Uz": -2.0}},
            story="Base",
        )
        assert detect_foundation_joints(df) == ["101"]

    def test_rejects_above_tolerance(self):
        """Ux/Uy values above the tolerance should be rejected."""
        over = FOUNDATION_LATERAL_TOLERANCE_MM * 10  # clearly above threshold
        df = _make_jd_df(
            {"101": {"Ux": over, "Uy": 0.0, "Uz": -2.0}},
            story="Base",
        )
        assert detect_foundation_joints(df) == []

    def test_gfl_story_when_no_base(self):
        """When 'Base' is absent, stories with restrained joints are used."""
        foundation = _make_jd_df(
            {"101": {"Ux": 0.0, "Uy": 0.0, "Uz": -5.0}},
            story="GFL",
        )
        upper = _make_jd_df(
            {"301": {"Ux": 50.0, "Uy": 30.0, "Uz": -2.0}},
            story="L01",
        )
        df = pd.concat([foundation, upper], ignore_index=True)
        result = detect_foundation_joints(df)
        assert result == ["101"]
        assert "301" not in result

    def test_preserves_first_appearance_order(self):
        """Returned joints should match the order they first appear in the df."""
        joints = {
            "C": {"Ux": 0.0, "Uy": 0.0, "Uz": -1.0},
            "A": {"Ux": 0.0, "Uy": 0.0, "Uz": -2.0},
            "B": {"Ux": 0.0, "Uy": 0.0, "Uz": -3.0},
        }
        df = _make_jd_df(joints, story="Base")
        result = detect_foundation_joints(df)
        assert result == ["C", "A", "B"]

    def test_handles_decimal_unique_names(self):
        """Unique Name values like '101.0' should be normalised to '101'."""
        df = _make_jd_df(
            {"101.0": {"Ux": 0.0, "Uy": 0.0, "Uz": -5.0}},
            story="Base",
        )
        result = detect_foundation_joints(df)
        assert result == ["101"]

    def test_multiple_load_cases(self):
        """A joint restrained across all load cases should be detected."""
        rows = []
        for lc in ["EQ1", "EQ2", "EQ3"]:
            rows.append(
                {
                    "Story": "Base",
                    "Label": 1,
                    "Unique Name": "101",
                    "Output Case": lc,
                    "Step Type": "Max",
                    "Ux": 0.0,
                    "Uy": 0.0,
                    "Uz": -5.0,
                }
            )
        df = pd.DataFrame(rows)
        assert detect_foundation_joints(df) == ["101"]

    def test_joint_unrestrained_in_one_case_rejected(self):
        """A joint that moves laterally in any one case should be excluded."""
        rows = [
            {
                "Story": "Base",
                "Label": 1,
                "Unique Name": "101",
                "Output Case": "EQ1",
                "Step Type": "Max",
                "Ux": 0.0,
                "Uy": 0.0,
                "Uz": -5.0,
            },
            {
                "Story": "Base",
                "Label": 1,
                "Unique Name": "101",
                "Output Case": "EQ2",
                "Step Type": "Max",
                "Ux": 10.0,  # lateral movement in this case
                "Uy": 0.0,
                "Uz": -5.0,
            },
        ]
        df = pd.DataFrame(rows)
        assert detect_foundation_joints(df) == []


# ---------------------------------------------------------------------------
# Integration tests with real Excel files
# ---------------------------------------------------------------------------


class TestIntegrationWithRealFiles:
    """Integration tests using actual ETABS Excel outputs from test_input/."""

    PUSHOVER_FILE = "test_input/Typical Pushover Results/711Vic_Push_DES_All.xlsx"
    FOUNDATION_ONLY_FILE = "test_input/Typical NLTHA DES/160/160Will_Foundation Displacements.xlsx"
    TALLER_FILE = "test_input/Typical NLTHA DES/Taller/141Ter_Results_DES.xlsx"

    @pytest.fixture()
    def pushover_parser(self):
        from processing.excel_parser import ExcelParser

        path = Path(__file__).resolve().parents[2] / self.PUSHOVER_FILE
        if not path.exists():
            pytest.skip(f"Reference workbook unavailable: {path}")
        parser = ExcelParser(str(path))
        try:
            yield parser
        finally:
            parser.close()

    @pytest.fixture()
    def foundation_only_parser(self):
        from processing.excel_parser import ExcelParser

        path = Path(__file__).resolve().parents[2] / self.FOUNDATION_ONLY_FILE
        if not path.exists():
            pytest.skip(f"Reference workbook unavailable: {path}")
        parser = ExcelParser(str(path))
        try:
            yield parser
        finally:
            parser.close()

    @pytest.fixture()
    def taller_parser(self):
        from processing.excel_parser import ExcelParser

        path = Path(__file__).resolve().parents[2] / self.TALLER_FILE
        if not path.exists():
            pytest.skip(f"Reference workbook unavailable: {path}")
        parser = ExcelParser(str(path))
        try:
            yield parser
        finally:
            parser.close()

    def test_pushover_prefers_fou_sheet(self, pushover_parser):
        """When Fou sheet is present, it takes priority."""
        joints = pushover_parser.get_foundation_joints()
        assert len(joints) == 953
        # All should be on the Base story
        jd = pushover_parser._load_joint_displacements_full()
        jd["Unique Name"] = jd["Unique Name"].astype(str)
        base_joints = set(jd[jd["Story"] == "Base"]["Unique Name"].unique())
        assert set(joints).issubset(base_joints)

    def test_auto_detect_matches_fou_on_pushover(self, pushover_parser):
        """Auto-detection should match the Fou sheet for pushover data."""
        jd = pushover_parser._load_joint_displacements_full()
        auto = detect_foundation_joints(jd)
        assert len(auto) == 953
        assert set(auto) == set(pushover_parser.get_foundation_joints())

    def test_foundation_only_file_auto_detects(self, foundation_only_parser):
        """File with no Fou sheet should still detect foundation joints."""
        joints = foundation_only_parser.get_foundation_joints()
        assert len(joints) > 0
        # All detected joints should have near-zero Ux, Uy
        jd = foundation_only_parser._load_joint_displacements_full()
        jd["Unique Name"] = jd["Unique Name"].astype(str)
        for col in ("Ux", "Uy"):
            jd[col] = pd.to_numeric(jd[col], errors="coerce")
        for j in joints:
            subset = jd[jd["Unique Name"] == j]
            assert subset["Ux"].abs().max() <= FOUNDATION_LATERAL_TOLERANCE_MM
            assert subset["Uy"].abs().max() <= FOUNDATION_LATERAL_TOLERANCE_MM

    def test_taller_file_auto_detects(self, taller_parser):
        """Taller building with no Fou and no 'Base' story should auto-detect."""
        joints = taller_parser.get_foundation_joints()
        assert len(joints) == 124  # All GFL restrained joints


@pytest.mark.parametrize("column", ["Ux", "Uy", "Uz"])
@pytest.mark.parametrize("invalid", [None, "not numeric", float("inf")])
def test_invalid_displacement_in_any_case_rejects_joint(column, invalid):
    valid = _make_jd_df({"101": {"Uz": -5.0}})
    invalid_case = valid.copy().astype(object)
    invalid_case.loc[0, column] = invalid
    df = pd.concat([valid, invalid_case], ignore_index=True)
    assert detect_foundation_joints(df) == []


@pytest.mark.parametrize("missing", ["Story", "Unique Name", "Ux", "Uy", "Uz"])
def test_missing_detection_column_returns_no_joints(missing):
    df = _make_jd_df({"101": {"Uz": -5.0}}).drop(columns=[missing])
    assert detect_foundation_joints(df) == []


def test_tolerance_is_inclusive_and_absolute_and_input_is_unchanged():
    df = _make_jd_df(
        {
            "101": {"Ux": 0.001, "Uy": -0.001, "Uz": -1e-12},
            "102": {"Ux": -0.001001, "Uz": -2.0},
            "103": {"Uy": 0.001001, "Uz": -2.0},
        }
    )
    original = df.copy(deep=True)
    assert detect_foundation_joints(df) == ["101"]
    pd.testing.assert_frame_equal(df, original)


@pytest.mark.parametrize("base_uz, expected", [(-5.0, ["101"]), (0.0, [])])
def test_base_takes_precedence_even_if_only_fixed_joints(base_uz, expected):
    df = pd.concat(
        [
            _make_jd_df({"201": {"Uz": -4.0}}, story="GFL"),
            _make_jd_df({"101": {"Uz": base_uz}}, story=" Base "),
        ],
        ignore_index=True,
    )
    assert detect_foundation_joints(df) == expected


def test_base_case_variants_are_evaluated_together():
    df = pd.concat(
        [
            _make_jd_df({"101": {"Uz": -5.0}}, story="Base"),
            _make_jd_df({"101": {"Ux": 0.1, "Uz": -5.0}}, story="BASE"),
            _make_jd_df({"102": {"Uz": -2.0}}, story=" base "),
        ],
        ignore_index=True,
    )
    assert detect_foundation_joints(df) == ["102"]


def test_missing_identifiers_are_not_detected():
    df = _make_jd_df({"101": {"Uz": -5.0}})
    df.loc[0, "Unique Name"] = None
    assert detect_foundation_joints(df) == []


def _write_foundation_workbook(path, fou_rows=None, fou_sheet="Fou", joints=True):
    """Small ETABS-layout workbook matching the reference export's columns."""
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Joint Displacements" if joints else "Other"
    if joints:
        sheet.append(["TABLE: Joint Displacements"])
        sheet.append(
            [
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
        )
        sheet.append([None] * 6 + ["mm", "mm", "mm"])
        for unique_name, ux, uz in [(101, 0.000014, -5.0), (102, 2.0, -3.0), (999, 0, 0)]:
            sheet.append(["Base", unique_name, unique_name, "EQ_X", "NonStatic", "Min", ux, 0, uz])
    if fou_rows is not None:
        fou = workbook.create_sheet(fou_sheet)
        for row in fou_rows:
            fou.append(row)
    workbook.save(path)
    workbook.close()
    return path


@pytest.fixture(params=["nltha", "pushover"])
def workbook_parser(request, tmp_path):
    from processing.pushover.pushover_vert_displacement_parser import (
        PushoverVertDisplacementParser,
    )

    parsers = []

    def create(**kwargs):
        path = _write_foundation_workbook(tmp_path / f"foundation{len(parsers)}.xlsx", **kwargs)
        cls = ExcelParser if request.param == "nltha" else PushoverVertDisplacementParser
        parser = cls(path)
        parsers.append(parser)
        return parser

    yield create
    for parser in parsers:
        if isinstance(parser, ExcelParser):
            parser.close()
        else:
            parser.excel_data.close()


@pytest.mark.parametrize("sheet_name", ["Fou", "FOU", "fOu"])
@pytest.mark.parametrize(
    "rows",
    [
        [["Unique Name"], [102.0], [101.0], [102.0], [" "]],
        [["TABLE: Fou"], ["Unique Name"], [None], [102.0], [101.0], [102.0]],
        [[None], ["Unique Name"], [102], [101], [102]],
        [["Joint"], [102], [101], [102]],
    ],
)
def test_manual_list_precedes_detection_and_preserves_every_joint(
    workbook_parser, sheet_name, rows
):
    parser = workbook_parser(fou_rows=rows, fou_sheet=sheet_name)
    assert parser.get_foundation_joints() == ["102", "101"]


@pytest.mark.parametrize("rows", [None, [], [["Unique Name"]], [["Unique Name"], [" "]]])
def test_absent_or_empty_fou_detects_and_extracts_vertical_results(workbook_parser, rows):
    parser = workbook_parser(fou_rows=rows)
    assert parser.get_foundation_joints() == ["101"]
    if isinstance(parser, ExcelParser):
        df, cases, joints = parser.get_vertical_displacements()
        assert cases == ["EQ_X"]
        assert joints == ["101"]
        assert df["Min Uz"].tolist() == [-5.0]
    else:
        df = parser.parse("X").vert_displacements
        assert df["Unique Name"].tolist() == ["101"]
        assert df["EQ_X"].tolist() == [-5.0]


def test_no_displacements_or_manual_list_resolves_no_joints(workbook_parser):
    assert workbook_parser(joints=False).get_foundation_joints() == []


def test_prescan_detects_without_fou_and_reads_uppercase_manual_only_file(tmp_path):
    from processing.import_tasks import TARGET_SHEETS
    from processing.import_preparation import ImportPreparationService

    detected = _write_foundation_workbook(tmp_path / "detected.xlsx")
    manual = _write_foundation_workbook(
        tmp_path / "manual.xlsx", fou_rows=[["Unique Name"], [102]], fou_sheet="FOU", joints=False
    )
    result = ImportPreparationService(TARGET_SHEETS).prescan_files(
        [detected, manual], result_types={"vertical displacements"}
    )
    assert result.errors == []
    assert result.file_summaries[detected.name].foundation_joints == ["101"]
    assert result.file_summaries[manual.name].foundation_joints == ["102"]
    assert set(result.foundation_joints) == {"101", "102"}
    assert result.file_load_cases[detected.name]["Vertical Displacements"] == ["EQ_X"]


def test_folder_imports_vertical_displacements_when_only_requested_type(tmp_path, in_memory_engine):
    from sqlalchemy.orm import sessionmaker
    from database.models import VerticalDisplacement
    from processing.folder_importer import EnhancedFolderImporter

    _write_foundation_workbook(tmp_path / "foundation.xlsx")
    sessions = sessionmaker(bind=in_memory_engine)
    importer = EnhancedFolderImporter(
        folder_path=str(tmp_path),
        project_name="Foundation",
        result_set_name="DES",
        result_types=["Vertical Displacements"],
        session_factory=sessions,
        selected_load_cases={"EQ_X"},
    )
    stats = importer.import_all()
    assert stats.errors == []
    assert stats.files_processed == 1
    assert stats.record_counts["vertical_displacements"] == 1
    with sessions() as session:
        rows = session.query(VerticalDisplacement).all()
        assert [(row.unique_name, row.min_displacement) for row in rows] == [("101", -5.0)]


@pytest.mark.parametrize(
    "manual, shared, expected",
    [
        (None, None, {"101"}),
        (None, ["101", "102"], {"101", "102"}),
        ([["Unique Name"], [102]], ["101", "102"], {"102"}),
    ],
)
def test_selective_import_resolves_foundation_joints_and_imports_once(
    tmp_path, in_memory_engine, manual, shared, expected
):
    from sqlalchemy.orm import sessionmaker
    from database.models import VerticalDisplacement
    from processing.data_importer import DataImporter

    path = _write_foundation_workbook(
        tmp_path / "foundation.xlsx", fou_rows=manual, fou_sheet="FOU"
    )
    sessions = sessionmaker(bind=in_memory_engine)
    importer = DataImporter(
        file_path=str(path),
        project_name="Foundation",
        result_set_name="DES",
        result_types=["Vertical Displacements"],
        session_factory=sessions,
        allowed_load_cases_by_task={"Vertical Displacements": {"EQ_X"}},
        foundation_joints=shared,
        generate_cache=False,
    )
    try:
        stats = importer.import_all()
        assert stats["errors"] == []
        assert stats["vertical_displacements"] == len(expected)
        with sessions() as session:
            rows = session.query(VerticalDisplacement).all()
            assert len(rows) == len(expected)
            assert {row.unique_name for row in rows} == expected
    finally:
        importer.parser.close()


def test_reimporting_vertical_displacements_replaces_the_load_case(tmp_path, in_memory_engine):
    """Like soil pressures and the joint tables, a re-imported load case replaces its rows."""
    from sqlalchemy.orm import sessionmaker
    from database.models import VerticalDisplacement
    from processing.data_importer import DataImporter

    path = _write_foundation_workbook(tmp_path / "foundation.xlsx")
    sessions = sessionmaker(bind=in_memory_engine)
    for _ in range(2):
        importer = DataImporter(
            file_path=str(path),
            project_name="Foundation",
            result_set_name="DES",
            result_types=["Vertical Displacements"],
            session_factory=sessions,
            allowed_load_cases_by_task={"Vertical Displacements": {"EQ_X"}},
            generate_cache=False,
        )
        try:
            assert importer.import_all()["errors"] == []
        finally:
            importer.parser.close()

    with sessions() as session:
        assert session.query(VerticalDisplacement).count() == 1


def test_pushover_imports_detected_joints_without_fou(
    tmp_path, db_session, sample_project, sample_result_set
):
    from database.models import JointResultsCache
    from processing.pushover.pushover_vert_displacement_importer import (
        PushoverVertDisplacementImporter,
    )

    path = _write_foundation_workbook(tmp_path / "foundation.xlsx")
    importer = PushoverVertDisplacementImporter(
        project_id=sample_project.id,
        session=db_session,
        result_set_id=sample_result_set.id,
        file_path=path,
        selected_load_cases_x=["EQ_X"],
        selected_load_cases_y=[],
    )
    stats = importer.import_all()
    assert stats["errors"] == []
    assert stats["x_vert_displacements"] == 1
    rows = (
        db_session.query(JointResultsCache).filter_by(result_type="VerticalDisplacements_Min").all()
    )
    assert len(rows) == 1
    assert rows[0].unique_name == "101"
    assert rows[0].results_matrix == {"EQ_X": -5.0}


@pytest.mark.parametrize("has_displacements, joints", [(False, ["101"]), (True, [])])
def test_pushover_validation_requires_displacements_and_resolvable_joints(
    monkeypatch, has_displacements, joints
):
    from types import SimpleNamespace
    from processing.pushover.pushover_vert_displacement_importer import (
        PushoverVertDisplacementImporter,
    )

    importer = PushoverVertDisplacementImporter.__new__(PushoverVertDisplacementImporter)
    parser = SimpleNamespace(
        validate_sheet_exists=lambda sheet: has_displacements,
        get_foundation_joints=lambda: joints,
    )
    monkeypatch.setattr(importer, "_create_parser", lambda: parser)
    assert importer._validate_required_sheets() is False

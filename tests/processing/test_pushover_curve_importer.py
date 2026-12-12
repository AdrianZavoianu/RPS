"""Tests for PushoverImporter - imports pushover curve data from Excel files."""

import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from processing.pushover.pushover_curve_importer import PushoverImporter
from processing.pushover.pushover_curve_parser import PushoverCurveData


@pytest.fixture
def recorded_events(monkeypatch):
    """MockSession has no database: capture provenance events instead of writing them.

    Events written to a database are tested in tests/processing/test_pushover_provenance.py."""
    recorder = MagicMock()
    monkeypatch.setattr(
        "processing.pushover.pushover_curve_importer.MaterializationRepository",
        lambda session: recorder,
    )
    monkeypatch.setattr(
        "processing.pushover.pushover_curve_importer.file_source",
        lambda path: {"name": Path(path).name, "sha256": "0" * 64},
    )
    return recorder.record


class MockSession:
    """Mock SQLAlchemy session for testing."""

    def __init__(self):
        self.committed = False
        self.rolled_back = False

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


class MockResultSet:
    """Mock ResultSet model for testing."""

    def __init__(self, id: int = 1, name: str = "Push_Test", analysis_type: str = None):
        self.id = id
        self.name = name
        self.analysis_type = analysis_type
        self.description = None


class TestPushoverImporterInit:
    """Tests for PushoverImporter initialization."""

    def test_creates_repositories(self):
        """Test that importer creates necessary repositories."""
        session = MockSession()

        with patch("processing.pushover.pushover_curve_importer.ProjectRepository"):
            with patch("processing.pushover.pushover_curve_importer.ResultSetRepository"):
                importer = PushoverImporter(session)

                assert importer.session == session
                assert importer.project_repo is not None
                assert importer.result_set_repo is not None


class TestGetOrCreateResultSet:
    """Tests for _get_or_create_result_set method."""

    def test_creates_new_result_set(self):
        """Test creating a new result set."""
        session = MockSession()
        mock_result_set = MockResultSet()

        with patch("processing.pushover.pushover_curve_importer.ProjectRepository"):
            with patch(
                "processing.pushover.pushover_curve_importer.ResultSetRepository"
            ) as MockRepo:
                mock_repo = MockRepo.return_value
                mock_repo.check_duplicate.return_value = False
                mock_repo.get_or_create.return_value = mock_result_set

                importer = PushoverImporter(session)
                result = importer._get_or_create_result_set(
                    project_id=1, result_set_name="Push_Test", overwrite=False
                )

                assert result == mock_result_set
                assert result.analysis_type == "Pushover"
                assert result.description == "Pushover analysis results"
                # The import commits once at its end, never the result set on its own
                assert not session.committed

    def test_raises_error_when_exists_and_no_overwrite(self):
        """Test that error is raised when result set exists and overwrite is False."""
        session = MockSession()

        with patch("processing.pushover.pushover_curve_importer.ProjectRepository"):
            with patch(
                "processing.pushover.pushover_curve_importer.ResultSetRepository"
            ) as MockRepo:
                mock_repo = MockRepo.return_value
                mock_repo.check_duplicate.return_value = True

                importer = PushoverImporter(session)

                with pytest.raises(ValueError) as exc_info:
                    importer._get_or_create_result_set(
                        project_id=1, result_set_name="Push_Existing", overwrite=False
                    )

                assert "already exists" in str(exc_info.value)
                assert "overwrite=True" in str(exc_info.value)

    def test_overwrites_existing_result_set(self):
        """Test that existing result set is overwritten when overwrite=True."""
        session = MockSession()
        mock_result_set = MockResultSet()

        with patch("processing.pushover.pushover_curve_importer.ProjectRepository"):
            with patch(
                "processing.pushover.pushover_curve_importer.ResultSetRepository"
            ) as MockRepo:
                mock_repo = MockRepo.return_value
                mock_repo.check_duplicate.return_value = True
                mock_repo.get_or_create.return_value = mock_result_set

                importer = PushoverImporter(session)
                result = importer._get_or_create_result_set(
                    project_id=1, result_set_name="Push_Existing", overwrite=True
                )

                # Should succeed without raising error
                assert result == mock_result_set


@pytest.mark.usefixtures("recorded_events")
class TestImportPushoverFile:
    """Tests for import_pushover_file method."""

    def test_raises_file_not_found(self):
        """Test that FileNotFoundError is raised for missing file."""
        session = MockSession()

        with patch("processing.pushover.pushover_curve_importer.ProjectRepository"):
            with patch("processing.pushover.pushover_curve_importer.ResultSetRepository"):
                importer = PushoverImporter(session)

                with pytest.raises(FileNotFoundError) as exc_info:
                    importer.import_pushover_file(
                        file_path="nonexistent.xlsx",
                        project_id=1,
                        result_set_name="Push_Test",
                        base_story="Base",
                    )

                assert "nonexistent.xlsx" in str(exc_info.value)

    def test_filters_by_direction(self):
        """Test that curves are filtered by direction when specified."""
        session = MockSession()
        mock_result_set = MockResultSet()

        # Create mock curves with different directions
        curve_x = PushoverCurveData("Push_X+", "X")
        curve_x.add_point(0, 0.0, 0.0)
        curve_x.add_point(1, 10.0, 500.0)

        curve_y = PushoverCurveData("Push_Y+", "Y")
        curve_y.add_point(0, 0.0, 0.0)
        curve_y.add_point(1, 15.0, 600.0)

        all_curves = {"Push_X+": curve_x, "Push_Y+": curve_y}

        with patch("processing.pushover.pushover_curve_importer.ProjectRepository"):
            with patch(
                "processing.pushover.pushover_curve_importer.ResultSetRepository"
            ) as MockRepo:
                mock_repo = MockRepo.return_value
                mock_repo.check_duplicate.return_value = False
                mock_repo.get_or_create.return_value = mock_result_set

                with patch(
                    "processing.pushover.pushover_curve_importer.PushoverParser"
                ) as MockParser:
                    mock_parser = MockParser.return_value
                    mock_parser.parse_curves.return_value = all_curves

                    with patch(
                        "processing.pushover.pushover_curve_importer.PushoverTransformer"
                    ) as MockTransformer:
                        mock_transformer = MockTransformer.return_value
                        mock_transformer.transform_curves.return_value = []

                        with patch.object(Path, "exists", return_value=True):
                            importer = PushoverImporter(session)
                            importer.import_pushover_file(
                                file_path="test.xlsx",
                                project_id=1,
                                result_set_name="Push_Test",
                                base_story="Base",
                                direction="X",  # Filter to X only
                            )

                            # Verify only X direction curves were transformed
                            transform_call_args = mock_transformer.transform_curves.call_args[0]
                            filtered_curves = transform_call_args[0]
                            assert len(filtered_curves) == 1
                            assert "Push_X+" in filtered_curves

    def test_raises_error_when_no_curves_for_direction(self):
        """Test that ValueError is raised when no curves match direction."""
        session = MockSession()
        mock_result_set = MockResultSet()

        # Create mock curves only for X direction
        curve_x = PushoverCurveData("Push_X+", "X")
        all_curves = {"Push_X+": curve_x}

        with patch("processing.pushover.pushover_curve_importer.ProjectRepository"):
            with patch(
                "processing.pushover.pushover_curve_importer.ResultSetRepository"
            ) as MockRepo:
                mock_repo = MockRepo.return_value
                mock_repo.check_duplicate.return_value = False
                mock_repo.get_or_create.return_value = mock_result_set

                with patch(
                    "processing.pushover.pushover_curve_importer.PushoverParser"
                ) as MockParser:
                    mock_parser = MockParser.return_value
                    mock_parser.parse_curves.return_value = all_curves

                    with patch.object(Path, "exists", return_value=True):
                        importer = PushoverImporter(session)

                        with pytest.raises(ValueError) as exc_info:
                            importer.import_pushover_file(
                                file_path="test.xlsx",
                                project_id=1,
                                result_set_name="Push_Test",
                                base_story="Base",
                                direction="Y",  # Request Y but only X exists
                            )

                        assert "No curves found for direction 'Y'" in str(exc_info.value)

    def test_returns_correct_stats(self, recorded_events):
        """Test that import returns correct statistics."""
        session = MockSession()
        mock_result_set = MockResultSet(id=5, name="Push_Test")

        # Create mock curves
        curve_x = PushoverCurveData("Push_X+", "X")
        curve_x.add_point(0, 0.0, 0.0)
        curve_x.add_point(1, 10.0, 500.0)
        curve_x.add_point(2, 20.0, 1000.0)

        all_curves = {"Push_X+": curve_x}

        # Create mock pushover case with curve points
        mock_case = MagicMock()
        mock_case.curve_points = [MagicMock(), MagicMock(), MagicMock()]  # 3 points

        with patch("processing.pushover.pushover_curve_importer.ProjectRepository"):
            with patch(
                "processing.pushover.pushover_curve_importer.ResultSetRepository"
            ) as MockRepo:
                mock_repo = MockRepo.return_value
                mock_repo.check_duplicate.return_value = False
                mock_repo.get_or_create.return_value = mock_result_set

                with patch(
                    "processing.pushover.pushover_curve_importer.PushoverParser"
                ) as MockParser:
                    mock_parser = MockParser.return_value
                    mock_parser.parse_curves.return_value = all_curves

                    with patch(
                        "processing.pushover.pushover_curve_importer.PushoverTransformer"
                    ) as MockTransformer:
                        mock_transformer = MockTransformer.return_value
                        mock_transformer.transform_curves.return_value = [mock_case]

                        with patch.object(Path, "exists", return_value=True):
                            importer = PushoverImporter(session)
                            stats = importer.import_pushover_file(
                                file_path="test.xlsx",
                                project_id=1,
                                result_set_name="Push_Test",
                                base_story="Base",
                            )

                            assert stats["result_set_id"] == 5
                            assert stats["result_set_name"] == "Push_Test"
                            assert stats["curves_imported"] == 1
                            assert stats["total_points"] == 3
                            recorded_events.assert_called_once()
                            event = recorded_events.call_args.kwargs
                            assert event["result_set"] is mock_result_set
                            assert event["operation"] == "pushover_curve_import"
                            assert event["scope"]["load_cases"] == ["Push_X+"]
                            assert event["sources"] == [{"name": "test.xlsx", "sha256": "0" * 64}]
                            assert event["outcome"] == "complete"


def _curves(displacement: float, shear: float) -> dict:
    curve = PushoverCurveData("Push_X+", "X")
    curve.add_point(1, displacement, shear)
    return {"Push_X+": curve}


def _import(session, workbook: Path, curves: dict, direction: str | None = None) -> dict:
    with patch("processing.pushover.pushover_curve_importer.PushoverParser") as MockParser:
        MockParser.return_value.parse_curves.return_value = curves
        return PushoverImporter(session).import_pushover_file(
            file_path=workbook,
            project_id=1,
            result_set_name="PUSH",
            base_story="Base",
            direction=direction,
            overwrite=True,
        )


def _committed_curves(session) -> list:
    """Discard anything uncommitted, then read the cases, every stored curve point and the
    provenance events (one per committed import)."""
    from database.models import (
        PushoverCase,
        PushoverCurvePoint,
        ResultMaterialization,
        ResultSet,
    )

    session.rollback()
    return [
        session.query(ResultSet).filter_by(name="PUSH").count(),
        session.query(ResultMaterialization).count(),
        [(case.name, case.result_set_id) for case in session.query(PushoverCase).all()],
        [
            (point.pushover_case_id, point.displacement, point.base_shear)
            for point in session.query(PushoverCurvePoint).all()
        ],
    ]


class TestCurveImportTransaction:
    """A curve import commits once: all of it, or nothing (real SQLite, parser mocked)."""

    @pytest.fixture
    def workbook(self, tmp_path, sample_project):
        path = tmp_path / "curves.xlsx"
        path.write_bytes(b"")
        return path

    def test_reimport_replaces_the_curve_points(self, db_session, workbook):
        _import(db_session, workbook, _curves(10.0, 500.0))
        _import(db_session, workbook, _curves(20.0, 600.0))

        result_sets, events, cases, points = _committed_curves(db_session)

        assert result_sets == 1
        assert events == 2  # each committed import has its event
        assert len(cases) == 1
        assert [(displacement, shear) for _, displacement, shear in points] == [(20.0, 600.0)]

    def test_import_without_matching_curves_leaves_nothing(self, db_session, workbook):
        with pytest.raises(ValueError, match="No curves found for direction 'Y'"):
            _import(db_session, workbook, _curves(10.0, 500.0), direction="Y")

        assert _committed_curves(db_session) == [0, 0, [], []]

    def test_failed_reimport_keeps_the_previous_curves(self, db_session, workbook):
        _import(db_session, workbook, _curves(10.0, 500.0))
        before = _committed_curves(db_session)

        with patch(
            "processing.pushover.pushover_curve_importer.PushoverTransformer.transform_curves",
            side_effect=RuntimeError("transform failed"),
        ):
            with pytest.raises(RuntimeError, match="transform failed"):
                _import(db_session, workbook, _curves(20.0, 600.0))

        assert _committed_curves(db_session) == before


class TestGetAvailableStories:
    """Tests for get_available_stories method."""

    def test_delegates_to_parser(self):
        """Test that get_available_stories delegates to parser."""
        session = MockSession()

        with patch("processing.pushover.pushover_curve_importer.ProjectRepository"):
            with patch("processing.pushover.pushover_curve_importer.ResultSetRepository"):
                with patch(
                    "processing.pushover.pushover_curve_importer.PushoverParser"
                ) as MockParser:
                    mock_parser = MockParser.return_value
                    mock_parser.get_available_stories.return_value = ["Base", "L1", "L2"]

                    importer = PushoverImporter(session)
                    stories = importer.get_available_stories("test.xlsx")

                    assert stories == ["Base", "L1", "L2"]
                    MockParser.assert_called_with("test.xlsx")

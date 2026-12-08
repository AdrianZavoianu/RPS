import pandas as pd

from services.export.service import ExportService, ExportOptions


class _Dataset:
    def __init__(self, df: pd.DataFrame):
        self.data = df


class _ResultServiceStub:
    def __init__(self, df: pd.DataFrame):
        self._df = df

    def get_standard_dataset(
        self, result_type: str, direction: str, result_set_id: int, is_pushover: bool = False
    ):
        # Return static dataset regardless of params for the test
        return _Dataset(self._df)


class _ContextStub:
    def session(self):
        raise RuntimeError("session should not be called in export_result_type test")

    def session_factory(self):
        return self.session


def test_export_result_type_writes_file(tmp_path):
    df = pd.DataFrame([{"Story": "S1", "LC1": 0.1}])
    result_service = _ResultServiceStub(df)
    ctx = _ContextStub()
    svc = ExportService(ctx, result_service)

    output = tmp_path / "out.xlsx"
    opts = ExportOptions(
        result_set_id=1,
        result_type="Drifts_X",
        output_path=output,
        format="excel",
    )

    svc.export_result_type(opts)

    assert output.exists() and output.stat().st_size > 0


def test_export_result_type_routes_element_and_joint_results(tmp_path, monkeypatch):
    df = pd.DataFrame([{"Story": "S1", "LC1": 1.0}])

    class RoutedResultService:
        def get_standard_dataset(self, **kwargs):
            raise AssertionError("element/joint results must not use the global provider")

        def get_joint_dataset(self, result_type, result_set_id, is_pushover=False):
            assert result_type == "JointReactions_Max"
            assert is_pushover is False
            assert result_set_id == 1
            return _Dataset(df)

    svc = ExportService(_ContextStub(), RoutedResultService())
    monkeypatch.setattr(
        svc,
        "get_element_export_dataframe",
        lambda result_type, result_set_id, is_pushover=False: (
            df if result_type == "WallShearHinges_Displacement" and result_set_id == 1 else None
        ),
    )

    element_output = tmp_path / "wall_hinges.csv"
    joint_output = tmp_path / "joint_reactions.csv"
    svc.export_result_type(
        ExportOptions(
            result_set_id=1,
            result_type="WallShearHinges_Displacement",
            output_path=element_output,
            format="csv",
        )
    )
    svc.export_result_type(
        ExportOptions(
            result_set_id=1,
            result_type="JointReactions_Max",
            output_path=joint_output,
            format="csv",
        )
    )

    assert element_output.exists()
    assert joint_output.exists()


def test_get_beam_rotations_wide_dataframe_pushover(db_session, sample_project):
    from database.models import (
        ResultSet,
        PushoverCase,
        LoadCase,
        Story,
        Element,
        BeamRotation,
    )
    from contextlib import contextmanager

    rs = ResultSet(project_id=sample_project.id, name="Push", analysis_type="Pushover")
    db_session.add(rs)
    db_session.flush()

    pc = PushoverCase(
        project_id=sample_project.id,
        result_set_id=rs.id,
        name="Push_X",
        direction="X",
    )
    db_session.add(pc)

    lc = LoadCase(
        project_id=sample_project.id,
        name="Push_X",
        case_type="Pushover",
    )
    db_session.add(lc)

    story = Story(
        project_id=sample_project.id,
        name="L01",
        sort_order=1,
    )
    db_session.add(story)

    elem = Element(
        project_id=sample_project.id,
        name="B1",
        element_type="Beam",
    )
    db_session.add(elem)
    db_session.flush()

    br = BeamRotation(
        element_id=elem.id,
        story_id=story.id,
        load_case_id=lc.id,
        result_category_id=None,
        r3_plastic=0.0025,
        story_sort_order=1,
    )
    db_session.add(br)
    db_session.commit()

    class _DBContextStub:
        def __init__(self, session):
            self._session = session

        @contextmanager
        def session(self):
            yield self._session

    ctx = _DBContextStub(db_session)
    svc = ExportService(ctx, None)

    df = svc.get_element_export_dataframe("BeamRotations", rs.id)
    assert df is not None
    assert len(df) == 1
    assert "Push_X" in df.columns
    assert df.iloc[0]["Push_X"] == 0.0025
    assert df.iloc[0]["Story"] == "L01"
    assert df.iloc[0]["Frame/Wall"] == "B1"
    # Summary columns should be omitted for pushover
    assert "Avg" not in df.columns


def test_get_element_export_dataframe_fallback_to_cache(db_session, sample_project):
    from database.models import (
        ResultSet,
        Story,
        Element,
        ElementResultsCache,
    )
    from contextlib import contextmanager

    rs = ResultSet(project_id=sample_project.id, name="NLTHA", analysis_type="NLTHA")
    db_session.add(rs)
    db_session.flush()

    story = Story(project_id=sample_project.id, name="L02", sort_order=2)
    elem = Element(project_id=sample_project.id, name="B2", element_type="Beam")
    db_session.add_all([story, elem])
    db_session.flush()

    cache = ElementResultsCache(
        project_id=sample_project.id,
        result_set_id=rs.id,
        result_type="BeamRotations",
        element_id=elem.id,
        story_id=story.id,
        results_matrix={"TH01": 0.003},
        story_sort_order=2,
    )
    db_session.add(cache)
    db_session.commit()

    class _DBContextStub:
        def __init__(self, session):
            self._session = session

        @contextmanager
        def session(self):
            yield self._session

    ctx = _DBContextStub(db_session)
    svc = ExportService(ctx, None)

    df = svc.get_element_export_dataframe("BeamRotations", rs.id)
    assert df is not None
    assert len(df) == 1
    assert "TH01" in df.columns
    assert df.iloc[0]["TH01"] == 0.003
    assert df.iloc[0]["Story"] == "L02"
    assert df.iloc[0]["Element"] == "B2"

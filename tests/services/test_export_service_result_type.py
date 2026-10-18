import pandas as pd

from services.export.service import ExportService, ExportOptions


class _Dataset:
    def __init__(self, df: pd.DataFrame):
        self.data = df


class _ResultServiceStub:
    def __init__(self, df: pd.DataFrame):
        self._df = df

    def get_standard_dataset(self, result_type: str, direction: str, result_set_id: int):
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

        def get_joint_dataset(self, result_type, result_set_id):
            assert result_type == "JointReactions_Max"
            assert result_set_id == 1
            return _Dataset(df)

    svc = ExportService(_ContextStub(), RoutedResultService())
    monkeypatch.setattr(
        svc,
        "get_element_export_dataframe",
        lambda result_type, result_set_id: (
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

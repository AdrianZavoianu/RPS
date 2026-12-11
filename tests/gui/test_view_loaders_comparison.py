import pandas as pd
import pytest

from config.analysis_types import AnalysisType
from config.result_config import RESULT_CONFIGS
from gui.project_detail import view_loaders
from services.result_service.models import ResultDataset, ResultDatasetMeta


class DummyWidget:
    def __init__(self):
        self.loaded = False
        self.datasets = None
        self.result_type = None
        self.cleared = False
        self.x_label = None

    def load_comparison_datasets(self, datasets, result_type=None):
        self.loaded = True
        self.datasets = datasets
        self.result_type = result_type

    def set_x_label(self, label):
        self.x_label = label

    def clear_data(self):
        self.cleared = True


class DummyTitle:
    def __init__(self):
        self.text = ""

    def setText(self, text):
        self.text = text


class DummyArea:
    def __init__(self):
        self.comparison_joint_scatter_widget = DummyWidget()
        self.comparison_all_rotations_widget = DummyWidget()
        self.content_title = DummyTitle()
        self.show_called = False
        self.messages = []

    def show_message(self, text, error=False):
        self.messages.append((text, error))

    def show_comparison_scatter(self):
        self.show_called = True

    def show_comparison_rotations(self):
        self.show_called = True


class DummyComparisonSet:
    def __init__(self, result_set_ids):
        self.result_set_ids = result_set_ids


class DummyWindow:
    def __init__(self):
        self.session = object()
        self.data_service = None


class RepoStub:
    def __init__(self, _session=None):
        pass

    def get_result_set_by_id(self, result_set_id):
        return type("ResultSet", (), {"id": result_set_id, "name": f"RS{result_set_id}"})()


def test_load_comparison_joint_scatter_shows_view(monkeypatch):
    """Ensure comparison joint scatter view is shown and fed datasets."""
    area = DummyArea()
    window = DummyWindow()
    comparison_set = DummyComparisonSet([1, 2])
    window.data_service = RepoStub()

    df = pd.DataFrame({"Shell Object": ["F1"], "Unique Name": ["F1"], "TH01": [-10.0]})
    datasets = [("DES", df, ["TH01"]), ("MCE", df, ["TH01"])]

    import services.result_service.comparison_builder as comparison_builder

    monkeypatch.setattr(comparison_builder, "build_all_joints_comparison", lambda **_: datasets)

    view_loaders.load_comparison_joint_scatter(window, comparison_set, "SoilPressures", area)

    assert area.show_called
    assert area.comparison_joint_scatter_widget.loaded
    assert area.comparison_joint_scatter_widget.datasets == datasets
    assert "Comparison" in area.content_title.text


def test_load_comparison_all_beam_rotations(monkeypatch):
    """Ensure beam rotation comparison loads all beams across sets."""
    area = DummyArea()
    window = DummyWindow()
    comparison_set = DummyComparisonSet([1, 2])
    window.data_service = RepoStub()

    df = pd.DataFrame({"Element": ["B1"], "Story": ["L1"], "Rotation": [0.5]})

    window.result_service = type(
        "RS",
        (),
        {"get_all_beam_rotations_dataset": staticmethod(lambda _rs_id, _mm=None: df)},
    )

    view_loaders.load_comparison_point_view(window, comparison_set, area, "AllBeamRotations")

    assert area.show_called
    assert area.comparison_all_rotations_widget.loaded
    assert len(area.comparison_all_rotations_widget.datasets) == 2


def test_load_comparison_all_wall_shear_hinges_keeps_both_signs():
    area = DummyArea()
    window = DummyWindow()
    comparison_set = DummyComparisonSet([1, 2])
    window.data_service = RepoStub()

    def get_displacements(result_set_id, max_min):
        value = result_set_id if max_min == "Max" else -result_set_id
        return pd.DataFrame(
            {
                "Element": ["W1"],
                "Story": ["L1"],
                "Rotation": [value],
            }
        )

    window.result_service = type(
        "RS",
        (),
        {"get_all_wall_shear_hinge_displacements_dataset": staticmethod(get_displacements)},
    )

    view_loaders.load_comparison_point_view(
        window, comparison_set, area, "AllWallShearHingeDisplacements"
    )

    assert area.show_called
    assert area.comparison_all_rotations_widget.x_label.endswith("(mm)")
    assert len(area.comparison_all_rotations_widget.datasets) == 2
    assert list(area.comparison_all_rotations_widget.datasets[0][1]["Rotation"]) == [
        1,
        -1,
    ]


def test_load_comparison_all_brace_axial_hinges_keeps_both_signs():
    area = DummyArea()
    window = DummyWindow()
    comparison_set = DummyComparisonSet([1, 2])
    window.data_service = RepoStub()

    def get_displacements(result_set_id, max_min):
        value = 10 * result_set_id if max_min == "Max" else -11 * result_set_id
        return pd.DataFrame(
            {
                "Element": ["D2"],
                "Story": ["L1"],
                "Rotation": [value],
            }
        )

    window.result_service = type(
        "RS",
        (),
        {"get_all_brace_axial_hinge_displacements_dataset": staticmethod(get_displacements)},
    )

    view_loaders.load_comparison_point_view(
        window, comparison_set, area, "AllBraceAxialHingeDisplacements"
    )

    assert area.show_called
    assert "U1" in area.comparison_all_rotations_widget.x_label
    assert len(area.comparison_all_rotations_widget.datasets) == 2
    assert list(area.comparison_all_rotations_widget.datasets[0][1]["Rotation"]) == [
        10,
        -11,
    ]


# What each result set's joint cache holds: pushover joint displacements are cached per
# component, NLTHA ones per direction (59-boulcott holds both kinds)
JOINT_CACHES = {
    1: ("PUSH A", "Pushover", {"JointDisplacements_Ux": {"Push X+": 112.9}}),
    2: ("PUSH B", "Pushover", {"JointDisplacements_Ux": {"Push X+": 138.2}}),
    3: ("DES", "NLTHA", {"JointDisplacements_X": {"TH01": 13.2}, "JointDrifts_X": {"TH01": 0.8}}),
    4: ("MCE", "NLTHA", {"JointDisplacements_X": {"TH01": 21.5}, "JointDrifts_X": {"TH01": 1.3}}),
}


class JointCacheWindow(DummyWindow):
    """A window whose services read JOINT_CACHES; records what each set was asked for."""

    def __init__(self):
        super().__init__()
        self.requests = []
        window = self

        class DataService:
            def get_result_set_by_id(self, result_set_id):
                name, analysis_type, _ = JOINT_CACHES[result_set_id]
                return type(
                    "ResultSetInfo",
                    (),
                    {"id": result_set_id, "name": name, "analysis_type": analysis_type},
                )()

        class ResultService:
            def get_joint_dataset(self, result_type, result_set_id, is_pushover=False):
                window.requests.append((result_set_id, result_type, is_pushover))
                values = JOINT_CACHES[result_set_id][2].get(result_type)
                if values is None:
                    return None
                data = pd.DataFrame([{"Story": "L09", "Label": "3", **values}])
                return ResultDataset(
                    meta=ResultDatasetMeta(result_type, "", result_set_id, result_type),
                    data=data,
                    config=RESULT_CONFIGS[result_type],
                    load_case_columns=list(values),
                )

        self.data_service = DataService()
        self.result_service = ResultService()
        # Comparison sets sit under the tree's NLTHA section
        self.controller = type(
            "Controller", (), {"get_active_context": staticmethod(lambda: AnalysisType.NLTHA)}
        )()


@pytest.mark.parametrize(
    "result_type, result_set_ids, expected",
    [
        (
            "JointDisplacements",
            [1, 2],
            [("PUSH A", {"Push X+": 112.9}), ("PUSH B", {"Push X+": 138.2})],
        ),
        ("JointDisplacements", [3, 1], [("DES", {"TH01": 13.2}), ("PUSH A", {"Push X+": 112.9})]),
        ("JointDisplacements", [3, 4], [("DES", {"TH01": 13.2}), ("MCE", {"TH01": 21.5})]),
        ("JointDrifts", [3, 4], [("DES", {"TH01": 0.8}), ("MCE", {"TH01": 1.3})]),
    ],
)
def test_story_joint_comparison_reads_each_sets_own_cache(result_type, result_set_ids, expected):
    """A story-scoped joint type compares X (NLTHA) or Ux (pushover displacements)."""
    area = DummyArea()
    window = JointCacheWindow()

    view_loaders.load_comparison_joint_scatter(
        window, DummyComparisonSet(result_set_ids), result_type, area
    )

    assert area.messages == []
    datasets = area.comparison_joint_scatter_widget.datasets
    assert [(name, data.iloc[0][cases].to_dict()) for name, data, cases in datasets] == expected
    for result_set_id, _, is_pushover in window.requests:
        assert is_pushover == (JOINT_CACHES[result_set_id][1] == "Pushover")

"""DataAccessService.get_available_types reads the three caches of the given result sets (R17)."""

from database.models import (
    Element,
    ElementResultsCache,
    GlobalResultsCache,
    JointResultsCache,
    ResultSet,
    Story,
)
from services.data_access import DataAccessService


def test_available_types_are_distinct_and_limited_to_the_sets(db_session, sample_project):
    project_id = sample_project.id
    sets = [ResultSet(project_id=project_id, name=name) for name in ("DES", "MCE", "SLE")]
    story = Story(project_id=project_id, name="L1")
    element = Element(project_id=project_id, name="W1", element_type="Wall")
    db_session.add_all([*sets, story, element])
    db_session.flush()
    des, mce, sle = (result_set.id for result_set in sets)

    def global_row(result_set_id, result_type):
        return GlobalResultsCache(
            project_id=project_id,
            result_set_id=result_set_id,
            result_type=result_type,
            story_id=story.id,
            results_matrix={},
        )

    def element_row(result_set_id, result_type):
        return ElementResultsCache(
            project_id=project_id,
            result_set_id=result_set_id,
            result_type=result_type,
            element_id=element.id,
            story_id=story.id,
            results_matrix={},
        )

    def joint_row(result_set_id, result_type):
        return JointResultsCache(
            project_id=project_id,
            result_set_id=result_set_id,
            result_type=result_type,
            shell_object="F1",
            unique_name="1",
            results_matrix={},
        )

    db_session.add_all(
        [
            global_row(des, "Drifts"),
            global_row(des, "Drifts"),
            global_row(mce, "Forces"),
            global_row(sle, "Accelerations"),
            element_row(des, "WallShears_V2"),
            element_row(mce, "WallShears_V2"),
            element_row(sle, "QuadRotations"),
            joint_row(mce, "SoilPressures_Min"),
            joint_row(sle, "JointDrifts_X"),
        ]
    )
    db_session.commit()

    available = DataAccessService(lambda: db_session).get_available_types([des, mce])

    assert sorted(available.global_types) == ["Drifts", "Forces"]
    assert available.element_types == ["WallShears_V2"]
    assert available.joint_types == ["SoilPressures_Min"]
    assert DataAccessService(lambda: db_session).get_available_types([]).global_types == []

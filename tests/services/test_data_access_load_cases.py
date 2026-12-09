"""Project window load cases come from DataAccessService, on a session of their own (R10)."""

from sqlalchemy.orm import sessionmaker

from database.repositories import CacheRepository, StoryRepository
from services.data_access import DataAccessService


def test_global_load_cases_are_the_set_cache_keys(
    db_session, in_memory_engine, sample_project, sample_result_set
):
    story = StoryRepository(db_session).create(
        project_id=sample_project.id, name="L1", sort_order=1
    )
    CacheRepository(db_session).replace_cache_entries(
        project_id=sample_project.id,
        result_set_id=sample_result_set.id,
        result_type="Drifts",
        entries=[
            {
                "project_id": sample_project.id,
                "result_set_id": sample_result_set.id,
                "result_type": "Drifts",
                "story_id": story.id,
                "results_matrix": {"Push_X+_X": 0.1, "Push_Y-_Y": 0.2},
            }
        ],
    )
    db_session.commit()

    sessions = []
    factory = sessionmaker(bind=in_memory_engine)

    def open_session():
        sessions.append(factory())
        return sessions[-1]

    service = DataAccessService(open_session)

    assert sorted(service.get_global_load_cases(sample_project.id, sample_result_set.id)) == [
        "Push_X+_X",
        "Push_Y-_Y",
    ]
    assert service.get_global_load_cases(sample_project.id, sample_result_set.id + 1) == []
    assert len(sessions) == 2
    assert all(not session.in_transaction() for session in sessions)

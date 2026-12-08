"""Project databases retain old results when adding source beam identifiers."""

from sqlalchemy import create_engine, inspect, text

from database.base import dispose_project_engine, get_project_session


def test_existing_project_adds_nullable_beam_identity_once(tmp_path):
    path = tmp_path / "old_project.db"
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE beam_rotations (id INTEGER PRIMARY KEY, r3_plastic FLOAT)")
        )
        connection.execute(text("INSERT INTO beam_rotations VALUES (1, -0.02)"))
    engine.dispose()
    try:
        for _ in range(2):
            with get_project_session(path) as session:
                columns = inspect(session.bind).get_columns("beam_rotations")
                assert [column["name"] for column in columns].count("frame_unique_name") == 1
                assert session.execute(
                    text("SELECT id, r3_plastic, frame_unique_name FROM beam_rotations")
                ).one() == (1, -0.02, None)
            dispose_project_engine(path)
    finally:
        dispose_project_engine(path)

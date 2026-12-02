"""Database factory tests use a temporary SQLite file, never the user database."""
from sqlalchemy.orm import Session

from app.database import create_database_engine, create_session_factory


def test_database_factories_bind_sessions_to_temporary_database(tmp_path):
    database_path = tmp_path / "isolated-test.sqlite3"
    test_engine = create_database_engine(f"sqlite:///{database_path.as_posix()}")
    session_factory = create_session_factory(test_engine)

    with session_factory() as session:
        assert isinstance(session, Session)
        assert session.bind is test_engine

    test_engine.dispose()

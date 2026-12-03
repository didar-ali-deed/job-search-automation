"""Database connection and session handling using SQLite and SQLAlchemy."""
from sqlalchemy import Engine, create_engine
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker
from app.config import DATABASE_URL

def create_database_engine(database_url: str) -> Engine:
    """Create an engine for the configured store or an isolated test database."""
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args)


def create_session_factory(database_engine: Engine) -> sessionmaker[Session]:
    """Bind sessions to a supplied engine, keeping tests independent of jobs.db."""
    return sessionmaker(autocommit=False, autoflush=False, bind=database_engine)


engine = create_database_engine(DATABASE_URL)
SessionLocal = create_session_factory(engine)

Base = declarative_base()


def get_db():
    """FastAPI Dependency for database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Initialize database tables."""
    import app.models  # Ensure models are loaded
    Base.metadata.create_all(bind=engine)
    # Idempotent additive migration for existing personal databases.
    inspector = inspect(engine)
    if "jobs" in inspector.get_table_names():
        existing = {column["name"] for column in inspector.get_columns("jobs")}
        additions = {
            "relevance_score": "INTEGER NOT NULL DEFAULT 0",
            "score_breakdown": "TEXT NOT NULL DEFAULT '{}'",
            "job_track": "VARCHAR(40) NOT NULL DEFAULT 'other'",
            "tracking_status": "VARCHAR(20) NOT NULL DEFAULT 'new'",
            "application_notes": "TEXT",
            "last_shown_at": "DATETIME",
            "experience_level": "VARCHAR(50)",
            "salary_min": "INTEGER",
            "salary_max": "INTEGER",
            "salary_currency": "VARCHAR(10)",
            "required_skills": "TEXT",
        }
        with engine.begin() as connection:
            for name, definition in additions.items():
                if name not in existing:
                    connection.execute(text(f"ALTER TABLE jobs ADD COLUMN {name} {definition}"))
    if "search_tasks" in inspector.get_table_names():
        existing_task_columns = {column["name"] for column in inspector.get_columns("search_tasks")}
        with engine.begin() as connection:
            if "query_text" not in existing_task_columns:
                connection.execute(text("ALTER TABLE search_tasks ADD COLUMN query_text TEXT"))
            if "filters_json" not in existing_task_columns:
                connection.execute(text("ALTER TABLE search_tasks ADD COLUMN filters_json TEXT"))
            if "ai_used" not in existing_task_columns:
                connection.execute(text("ALTER TABLE search_tasks ADD COLUMN ai_used BOOLEAN NOT NULL DEFAULT 0"))

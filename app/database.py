"""Database connection and session handling using SQLite and SQLAlchemy."""
from sqlalchemy import Engine, create_engine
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

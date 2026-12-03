"""Search relevance and result ordering tests use temporary SQLite data."""
from fastapi.testclient import TestClient

from app.database import Base, create_database_engine, create_session_factory, get_db
from app.main import app
from app.models import Job, SearchTask
from app.services.scoring import score_job


def test_requested_title_matches_without_personal_profile_keyword():
    result = score_job(
        "Backend Engineer", "Example Systems", "Lahore, Pakistan", "Build Python services",
        target_title="Backend Engineer",
    )
    assert result["eligible"] is True
    assert result["breakdown"]["target_title_match"] is True


def test_related_title_matches_but_company_name_does_not_make_a_job_relevant():
    related = score_job(
        "Machine Learning Engineer", "Example", "Remote", "Build models",
        target_title="AI Engineer",
    )
    unrelated = score_job(
        "Accountant", "Data Analyst Staffing", "Lahore", "Finance role",
        target_title="Data Analyst",
    )
    assert related["eligible"] is True
    assert unrelated["eligible"] is False


def test_jobs_endpoint_applies_mode_sorting_and_pagination(tmp_path):
    db_path = tmp_path / "search-results.sqlite3"
    engine = create_database_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    db = session_factory()
    try:
        db.add_all([
            SearchTask(id="pk-task", job_titles="Analyst", mode="pakistan_all"),
            SearchTask(id="remote-task", job_titles="Analyst", mode="remote_pakistan"),
        ])
        db.flush()
        db.add_all([
            Job(
                fingerprint="pk-job", job_title="Analyst", company="Pakistan Co",
                location="Lahore", country="Pakistan", original_vacancy_url="https://example.test/pk",
                search_task_id="pk-task", relevance_score=90, vacancy_status="VERIFIED OPEN",
            ),
            Job(
                fingerprint="remote-z", job_title="Z Analyst", company="Remote Z",
                location="Remote", country="Remote (Pakistan Eligible)",
                original_vacancy_url="https://example.test/z", search_task_id="remote-task",
                relevance_score=70, vacancy_status="VERIFIED OPEN",
            ),
            Job(
                fingerprint="remote-a", job_title="A Analyst", company="Remote A",
                location="Remote", country="Remote (Pakistan Eligible)",
                original_vacancy_url="https://example.test/a", search_task_id="remote-task",
                relevance_score=60, vacancy_status="VERIFIED OPEN",
            ),
        ])
        db.commit()

        client = TestClient(app)
        response = client.get(
            "/api/jobs", params={"mode": "remote_pakistan", "sort_by": "title", "sort_order": "asc", "limit": 1}
        )
        assert response.status_code == 200
        assert len(response.json()) == 1
        assert response.json()[0]["job_title"] == "A Analyst"

        second_page = client.get(
            "/api/jobs", params={"mode": "remote_pakistan", "sort_by": "title", "sort_order": "asc", "limit": 1, "offset": 1}
        )
        assert second_page.json()[0]["job_title"] == "Z Analyst"
    finally:
        db.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

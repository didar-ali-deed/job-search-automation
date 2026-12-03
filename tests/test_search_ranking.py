"""Search relevance and result ordering tests use temporary SQLite data."""
from fastapi.testclient import TestClient

from app.database import Base, create_database_engine, create_session_factory, get_db
from app.main import app
from app.models import Job, SearchTask
from app.services.scoring import score_job
from app.services.job_parser import JobParser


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


def test_job_parser_extracts_search_filter_metadata():
    text = "Mid-level Python Engineer, full-time. PKR 80,000 - 120,000. Python and SQL required."
    assert JobParser.extract_experience_level(text) == "Mid"
    assert JobParser.extract_employment_type(text) == "Full-time"
    assert JobParser.extract_salary(text) == (80000, 120000, "PKR")
    assert JobParser.extract_required_skills(text) == ["python", "sql"]


def test_jobs_endpoint_applies_mode_sorting_and_pagination(tmp_path, monkeypatch):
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
                location="Lahore, Pakistan", country="Remote (Pakistan Eligible)",
                original_vacancy_url="https://example.test/a", search_task_id="remote-task",
                relevance_score=60, vacancy_status="VERIFIED OPEN",
                score_breakdown='{"target_title_match": true, "role_matches": ["data analyst"]}',
                is_bookmarked=True,
                experience_level="Mid", employment_type="Full-time", salary_min=80000,
                salary_max=120000, salary_currency="PKR", publication_date="2026-01-01",
                required_skills='["python", "sql"]',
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
        assert response.json()[0]["match_reasons"] == [
            "Matches the requested job title or a related title", "Role keywords: data analyst"
        ]

        second_page = client.get(
            "/api/jobs", params={"mode": "remote_pakistan", "sort_by": "title", "sort_order": "asc", "limit": 1, "offset": 1}
        )
        assert second_page.json()[0]["job_title"] == "Z Analyst"

        combined = client.get("/api/jobs", params={
            "mode": "remote_pakistan", "location": "Lahore", "city": "Lahore",
            "experience_level": "Mid", "employment_type": "Full-time",
            "minimum_salary": 80000, "maximum_salary": 120000, "salary_currency": "PKR",
            "posted_after": "2025-12-01", "posted_before": "2026-01-31",
            "required_skills": ["python", "sql"], "company": "Remote A", "active_only": "true",
        })
        assert combined.status_code == 200
        assert [job["company"] for job in combined.json()] == ["Remote A"]

        saved = client.get("/api/jobs", params={"bookmarked_only": "true", "mode": "remote_pakistan"})
        assert [job["company"] for job in saved.json()] == ["Remote A"]

        job_id = response.json()[0]["id"]
        detail = client.get(f"/api/jobs/{job_id}")
        assert detail.status_code == 200
        assert detail.json()["job_title"] == "A Analyst"
        tracking = client.patch(f"/api/jobs/{job_id}/tracking", json={"tracking_status": "applied"})
        assert tracking.status_code == 200
        assert tracking.json()["tracking_status"] == "applied"
        assert client.post(f"/api/jobs/{job_id}/shown").status_code == 200
        assert client.post(f"/api/jobs/{job_id}/bookmark").json()["is_bookmarked"] is False

        class FakeVerificationService:
            async def verify_url(self, url):
                from datetime import datetime
                return {
                    "vacancy_status": "APPLICATION PAGE AVAILABLE",
                    "direct_apply_url": url,
                    "verification_notes": "Smoke test response",
                    "verified_at": datetime.utcnow(),
                    "http_status": 200,
                }

            async def close(self):
                return None

        monkeypatch.setattr("app.api.jobs.VerificationService", FakeVerificationService)
        verified = client.post(f"/api/jobs/{job_id}/verify")
        assert verified.status_code == 200
        assert verified.json()["vacancy_status"] == "APPLICATION PAGE AVAILABLE"

        missing_currency = client.get("/api/jobs", params={"minimum_salary": 50000})
        assert missing_currency.status_code == 422
    finally:
        db.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

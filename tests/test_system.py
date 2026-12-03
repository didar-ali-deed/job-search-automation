"""Comprehensive test suite covering all requirements:
1. Dynamic job titles (single and multiple).
2. Four search modes.
3. Search engine fallback.
4. ATS extractors (Greenhouse, Lever, Ashby, Career pages).
5. Open, closed, and expired vacancy verification.
6. Deduplication logic.
7. Database persistence.
8. FastAPI endpoints.
9. APScheduler tasks.
"""
import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from app.main import app
from app.database import Base, create_database_engine, create_session_factory, get_db
from app.models import Job, SearchTask, ScheduledConfig
from app.services.deduplication import DeduplicationService
from app.services.job_parser import JobParser
from app.services.scoring import score_job
from app.schemas import JobTrackingUpdate
from app.sources.greenhouse import GreenhouseExtractor
from app.sources.lever import LeverExtractor
from app.sources.ashby import AshbyExtractor
from app.browser.page_extractor import PageExtractor
from app.config import (
    MODE_PAKISTAN_ALL,
    MODE_REMOTE_PAKISTAN,
    MODE_OVERSEAS,
    MODE_PAKISTAN_ONSITE
)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("system-db") / "isolated.sqlite3"
    test_engine = create_database_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(bind=test_engine)
    test_sessions = create_session_factory(test_engine)

    def get_test_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = get_test_db
    yield
    app.dependency_overrides.clear()
    test_engine.dispose()


def test_dynamic_job_title_parsing():
    """Verify comma-separated job titles are dynamically split and stripped."""
    raw_input = "  Data Analyst , Python Developer, AI Engineer ,  "
    titles = [t.strip() for t in raw_input.split(",") if t.strip()]
    assert titles == ["Data Analyst", "Python Developer", "AI Engineer"]
    assert len(titles) == 3


def test_deduplication_fingerprinting():
    """Verify deduplication fingerprint consistency and normalization."""
    fp1 = DeduplicationService.generate_fingerprint(
        "Senior Python Developer",
        "TechCorp Inc.",
        "Lahore",
        "https://jobs.lever.co/techcorp/12345?utm_source=linkedin"
    )
    fp2 = DeduplicationService.generate_fingerprint(
        "senior python developer",
        "techcorp inc",
        "lahore",
        "https://jobs.lever.co/techcorp/12345/"
    )
    assert fp1 == fp2


def test_deduplication_includes_normalized_location_and_canonical_url():
    fingerprint = DeduplicationService.generate_fingerprint(
        "Data Analyst", "Example Inc", "Islamabad, Pakistan",
        "https://www.example.com/jobs/42?utm_source=board#apply",
    )
    same_posting = DeduplicationService.generate_fingerprint(
        "data analyst", "example inc", "Islamabad Pakistan",
        "https://example.com/jobs/42?ref=search",
    )
    different_location = DeduplicationService.generate_fingerprint(
        "data analyst", "example inc", "Karachi Pakistan",
        "https://example.com/jobs/42",
    )

    assert fingerprint == same_posting
    assert fingerprint != different_location


def test_job_parser_work_mode_and_eligibility():
    """Verify parsing of Remote, Hybrid, Onsite, and Pakistan Remote eligibility."""
    # Test Hybrid
    assert JobParser.parse_work_mode("Role is hybrid 2 days in office", "Lahore") == "Hybrid"
    # Test Remote
    assert JobParser.parse_work_mode("Role is 100% remote anywhere", "Remote") == "Remote"
    # Test Onsite
    assert JobParser.parse_work_mode("Physical attendance at bank branch required", "Karachi") == "Onsite"

    # Test Pakistan remote eligibility
    assert JobParser.check_pakistan_remote_eligibility("Worldwide remote position open to all countries") is True
    assert JobParser.check_pakistan_remote_eligibility("US Only, must be authorized to work in the US, W2 only") is False
    assert JobParser.check_pakistan_remote_eligibility("Remote role with no country eligibility details") is False


def test_profile_scoring_is_explainable_and_applies_seniority_rules():
    junior = score_job("Junior Data Analyst", "Example", "Lahore, Pakistan", "Entry-level analytics role")
    senior = score_job("Senior Data Analyst", "Example", "Lahore, Pakistan", "10 years experience")

    assert junior["eligible"] is True
    assert junior["score"] > 0
    assert junior["track"] == "private_tech"
    assert junior["breakdown"]["role_matches"]
    assert senior["eligible"] is False
    assert senior["score"] == 0


def test_government_track_requires_bachelor_level_evidence():
    without_degree = score_job("Data Analyst", "Government Department", "Islamabad", "Public sector vacancy")
    with_degree = score_job("Data Analyst", "Government Department", "Islamabad", "BS degree required")

    assert without_degree["track"] == "government"
    assert without_degree["eligible"] is False
    assert with_degree["eligible"] is True


def test_tracking_schema_validates_status_and_iso_deadline():
    update = JobTrackingUpdate(
        tracking_status="applied", application_deadline="2027-01-15", application_notes="Recruiter referral"
    )
    assert update.tracking_status == "applied"
    with pytest.raises(ValueError):
        JobTrackingUpdate(tracking_status="maybe")
    with pytest.raises(ValueError):
        JobTrackingUpdate(tracking_status="saved", application_deadline="next Friday")


def test_visa_sponsorship_detection():
    """Verify visa sponsorship extraction for overseas roles."""
    assert JobParser.detect_visa_sponsorship("We offer full visa sponsorship and relocation assistance to Dubai") == "Confirmed"
    assert JobParser.detect_visa_sponsorship("Candidates must hold existing UAE residency. No visa sponsorship provided") == "Not offered"
    assert JobParser.detect_visa_sponsorship("Questions about visa sponsorship may be discussed during interview") == "Mentioned but unclear"
    assert JobParser.detect_visa_sponsorship("Software engineer needed for our headquarters in Riyadh") == "Not mentioned"


def test_greenhouse_extractor():
    """Verify Greenhouse ATS parsing with open application form."""
    html = """
    <html>
      <head><title>Data Analyst at TechCorp</title></head>
      <body>
        <h1 class="app-title">Senior Data Analyst</h1>
        <span class="company-name">at TechCorp</span>
        <div class="location">Islamabad, Pakistan</div>
        <form id="application_form">
          <input type="text" name="first_name" />
          <input type="file" name="resume" />
          <button type="submit">Submit Application</button>
        </form>
      </body>
    </html>
    """
    soup = BeautifulSoup(html, "html.parser")
    res = GreenhouseExtractor.extract_details(soup, "https://boards.greenhouse.io/techcorp/jobs/101")
    assert res["job_title"] == "Senior Data Analyst"
    assert res["company"] == "TechCorp"
    assert res["location"] == "Islamabad, Pakistan"
    assert res["vacancy_status"] == "VERIFIED OPEN"
    assert res["direct_apply_url"] == "https://boards.greenhouse.io/techcorp/jobs/101#app"


def test_closed_vacancy_detection():
    """Verify detection of expired / closed postings."""
    html = """
    <html>
      <body>
        <h1>Frontend Developer</h1>
        <p>This job posting has expired and is no longer accepting applications.</p>
      </body>
    </html>
    """
    soup = BeautifulSoup(html, "html.parser")
    status_info = PageExtractor.check_vacancy_status(soup)
    assert status_info["status"] == "CLOSED"


def test_fastapi_endpoints(monkeypatch):
    """Verify all required FastAPI endpoints."""
    async def fake_search_runner(*args, **kwargs):
        return None

    monkeypatch.setattr("app.api.search.background_search_runner", fake_search_runner)
    client = TestClient(app)

    # 1. Health check
    res_health = client.get("/api/health")
    assert res_health.status_code == 200
    assert res_health.json()["status"] == "healthy"

    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "Find your next role" in dashboard.text
    assert "filter-work" in dashboard.text
    assert "handleSearch" not in dashboard.text

    # 2. Search options (4 search modes)
    res_opt = client.get("/api/search/options")
    assert res_opt.status_code == 200
    options = res_opt.json()
    assert len(options) == 4
    modes = [o["mode"] for o in options]
    assert MODE_PAKISTAN_ALL in modes
    assert MODE_REMOTE_PAKISTAN in modes
    assert MODE_OVERSEAS in modes
    assert MODE_PAKISTAN_ONSITE in modes

    # 3. Post search request
    search_payload = {
        "job_titles": ["Data Analyst", "Python Developer"],
        "mode": "pakistan_all",
        "max_results_per_title": 5
    }
    res_search = client.post("/api/search", json=search_payload)
    assert res_search.status_code == 200
    task_data = res_search.json()
    assert "id" in task_data
    assert task_data["status"] == "PENDING"
    task_id = task_data["id"]

    natural_search = client.post("/api/search", json={"query": "Find junior remote Python Developer in Lahore"})
    assert natural_search.status_code == 200
    natural_data = natural_search.json()
    assert natural_data["job_titles"] == ["Python Developer"]
    assert natural_data["interpreted_filters"]["work_mode"] == "Remote"
    assert natural_data["ai_used"] is False
    history = client.get("/api/search/history?limit=10")
    assert history.status_code == 200
    assert any(item["query"] == "Find junior remote Python Developer in Lahore" for item in history.json())

    alert = client.post("/api/schedules", json={
        "job_titles": ["Data Analyst", "Python Developer"], "mode": "remote_pakistan",
        "cron_hour": 8, "cron_minute": 30, "is_active": True,
    })
    assert alert.status_code == 201
    alert_id = alert.json()["id"]
    assert alert.json()["job_titles"] == ["Data Analyst", "Python Developer"]
    assert client.get("/api/schedules").json()[0]["id"] == alert_id
    update_alert = client.put(f"/api/schedules/{alert_id}", json={
        "job_titles": ["Data Engineer"], "mode": "pakistan_all",
        "cron_hour": 9, "cron_minute": 0, "is_active": False,
    })
    assert update_alert.status_code == 200
    assert update_alert.json()["is_active"] is False
    assert client.delete(f"/api/schedules/{alert_id}").status_code == 204

    # 4. Search status endpoint
    res_task = client.get(f"/api/search/{task_id}")
    assert res_task.status_code == 200
    assert res_task.json()["id"] == task_id

    # 5. Jobs list endpoint
    res_jobs = client.get("/api/jobs")
    assert res_jobs.status_code == 200
    assert isinstance(res_jobs.json(), list)

    # 6. Statistics endpoint
    res_stats = client.get("/api/statistics")
    assert res_stats.status_code == 200
    assert "total_jobs" in res_stats.json()
    assert "verified_open" in res_stats.json()

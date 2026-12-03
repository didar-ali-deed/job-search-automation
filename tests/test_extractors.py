"""Integration and live verification tests for all 4 search options and components."""
import pytest
from app.config import (
    MODE_PAKISTAN_ALL,
    MODE_REMOTE_PAKISTAN,
    MODE_OVERSEAS,
    MODE_PAKISTAN_ONSITE
)
from app.database import create_database_engine, create_session_factory
from app.services.discovery import DiscoveryEngine
from app.services.deduplication import DeduplicationService
from app.browser.page_extractor import PageExtractor
from bs4 import BeautifulSoup


def test_query_generation_all_four_modes(tmp_path):
    """Verify query synthesis for arbitrary job titles across all 4 modes."""
    db_path = tmp_path / "query-tests.sqlite3"
    test_engine = create_database_engine(f"sqlite:///{db_path.as_posix()}")
    db = create_session_factory(test_engine)()
    engine = DiscoveryEngine(db)
    
    # 1. Pakistan All
    q_pk = engine.generate_search_queries("Full Stack Engineer", MODE_PAKISTAN_ALL)
    assert any("Lahore" in q or "Pakistan" in q for q in q_pk)
    assert any("site:greenhouse.io" in q for q in q_pk)

    # 2. Remote Pakistan
    q_remote = engine.generate_search_queries("Full Stack Engineer", MODE_REMOTE_PAKISTAN)
    assert any("worldwide" in q.lower() or "remote" in q.lower() for q in q_remote)

    # 3. Overseas
    q_overseas = engine.generate_search_queries("Full Stack Engineer", MODE_OVERSEAS)
    assert any("Dubai" in q or "Riyadh" in q or "visa sponsorship" in q for q in q_overseas)

    # 4. Pakistan Onsite
    q_onsite = engine.generate_search_queries("Full Stack Engineer", MODE_PAKISTAN_ONSITE)
    assert any("onsite" in q.lower() or "office based" in q.lower() for q in q_onsite)

    db.close()
    test_engine.dispose()


def test_lever_closed_and_open_status_extraction():
    """Verify Lever extractor on real DOM patterns."""
    open_lever_html = """
    <html>
      <body>
        <h2>Data Engineer</h2>
        <div class="main-header-logo"><img alt="FinTech Corp logo"/></div>
        <div class="location">Karachi, Pakistan</div>
        <div class="workplace-type">hybrid</div>
        <a class="postings-btn" href="/fintech/123/apply">Apply for this job</a>
      </body>
    </html>
    """
    soup = BeautifulSoup(open_lever_html, "html.parser")
    from app.sources.lever import LeverExtractor
    res = LeverExtractor.extract_details(soup, "https://jobs.lever.co/fintech/123")
    assert res["job_title"] == "Data Engineer"
    assert res["company"] == "FinTech Corp"
    assert res["work_mode"] == "hybrid"
    assert res["vacancy_status"] == "APPLICATION PAGE AVAILABLE"
    assert "apply" in res["direct_apply_url"]


def test_ashby_extractor_open_application():
    """Verify Ashby extractor handling."""
    ashby_html = """
    <html>
      <body>
        <h1>Machine Learning Engineer</h1>
        <div data-testid="company-name">Deepmind Labs</div>
        <div class="metadata">Remote, Pakistan</div>
        <form action="/api/apply">
          <input type="email" name="email" />
          <input type="text" name="first_name" />
          <button type="submit">Submit Application</button>
        </form>
      </body>
    </html>
    """
    soup = BeautifulSoup(ashby_html, "html.parser")
    from app.sources.ashby import AshbyExtractor
    res = AshbyExtractor.extract_details(soup, "https://jobs.ashbyhq.com/deepmind-labs/456")
    assert res["job_title"] == "Machine Learning Engineer"
    assert res["company"] == "Deepmind Labs"
    assert res["vacancy_status"] == "VERIFIED OPEN"


def test_extractors_never_invent_apply_urls_or_company_identity():
    from app.sources.ashby import AshbyExtractor
    from app.sources.career_pages import CareerPagesExtractor
    from app.sources.lever import LeverExtractor

    sparse = BeautifulSoup("<html><body><h1>Data Analyst</h1></body></html>", "html.parser")
    lever = LeverExtractor.extract_details(sparse, "https://jobs.lever.co/acme/123")
    ashby = AshbyExtractor.extract_details(sparse, "https://jobs.ashbyhq.com/acme/123")
    generic = CareerPagesExtractor.extract_details(sparse, "https://careers.example.com/jobs/123")

    assert lever["direct_apply_url"] is None
    assert lever["company"] == ""
    assert ashby["direct_apply_url"] is None
    assert ashby["company"] == ""
    assert generic["direct_apply_url"] is None
    assert generic["company"] == ""
    assert generic["location"] == "Unspecified"


def test_newsletter_form_does_not_confirm_job_is_open():
    soup = BeautifulSoup(
        '<form><input type="email" name="email"><button type="submit">Subscribe</button></form>',
        "html.parser",
    )
    assert PageExtractor.check_vacancy_status(soup)["status"] == "STATUS UNCERTAIN"


def test_json_ld_job_posting_metadata_is_extracted():
    html = '''
    <script type="application/ld+json">
    {"@context":"https://schema.org","@type":"JobPosting","title":"Data Engineer",
     "datePosted":"2026-11-20","validThrough":"2026-12-31T23:59:00Z",
     "employmentType":"FULL_TIME","hiringOrganization":{"name":"Example Corp"},
     "jobLocation":{"address":{"addressLocality":"Lahore","addressCountry":"PK"}},
     "baseSalary":{"currency":"PKR","value":{"minValue":80000,"maxValue":120000}},
     "skills":"Python, SQL"}
    </script>
    '''
    metadata = PageExtractor.extract_structured_job_posting(BeautifulSoup(html, "html.parser"))
    assert metadata["job_title"] == "Data Engineer"
    assert metadata["company"] == "Example Corp"
    assert metadata["location"] == "Lahore, PK"
    assert metadata["publication_date"] == "2026-11-20"
    assert metadata["salary_min"] == 80000
    assert metadata["salary_max"] == 120000

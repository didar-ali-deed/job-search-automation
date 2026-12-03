"""FastAPI Main Application and minimal responsive web dashboard."""
import logging
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import init_db, get_db
from app.models import Job, SearchTask
from app.schemas import StatisticsResponse
from app.api import search, jobs, schedules
from app.scheduler import start_scheduler, stop_scheduler
from app.browser.browser_manager import BrowserManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("job-search-automation")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize SQLite tables & start local APScheduler
    init_db()
    start_scheduler()
    logger.info("Application initialized.")
    yield
    # Shutdown: Stop scheduler and Playwright browser instances
    stop_scheduler()
    try:
        bm = await BrowserManager.get_instance()
        await bm.close()
    except Exception:
        pass
    logger.info("Application shut down cleanly.")

app = FastAPI(
    title="Zero-Cost Job Search Automation",
    description="Intelligent, free job discovery engine browsing directly for verified vacancies.",
    version="1.0.0",
    lifespan=lifespan
)

# Register API Routers
app.include_router(search.router)
app.include_router(jobs.router)
app.include_router(schedules.router)

@app.get("/api/health")
def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "job-search-automation", "version": "1.0.0"}

@app.get("/api/statistics", response_model=StatisticsResponse)
def get_statistics(db: Session = Depends(get_db)):
    """Return comprehensive search and verification metrics."""
    total_jobs = db.query(Job).count()
    verified_open = db.query(Job).filter(Job.vacancy_status == "VERIFIED OPEN").count()
    app_page_avail = db.query(Job).filter(Job.vacancy_status == "APPLICATION PAGE AVAILABLE").count()
    uncertain = db.query(Job).filter(Job.vacancy_status == "STATUS UNCERTAIN").count()
    closed_expired = db.query(Job).filter(Job.vacancy_status.in_(["CLOSED", "EXPIRED"])).count()
    unverified = db.query(Job).filter(Job.vacancy_status == "UNVERIFIED").count()

    # Work mode breakdown
    modes = db.query(Job.work_mode, func.count(Job.id)).group_by(Job.work_mode).all()
    by_work_mode = {m[0] or "Onsite": m[1] for m in modes}

    # Country breakdown
    countries = db.query(Job.country, func.count(Job.id)).group_by(Job.country).all()
    by_country = {c[0] or "Unknown": c[1] for c in countries}

    total_searches = db.query(SearchTask).count()

    return StatisticsResponse(
        total_jobs=total_jobs,
        verified_open=verified_open,
        application_page_available=app_page_avail,
        status_uncertain=uncertain,
        closed_or_expired=closed_expired,
        unverified=unverified,
        by_work_mode=by_work_mode,
        by_country=by_country,
        total_searches_run=total_searches
    )

@app.get("/", response_class=HTMLResponse)
def get_dashboard():
    """Serve the responsive job-search dashboard."""
    template = Path(__file__).parent / "templates" / "dashboard.html"
    return HTMLResponse(content=template.read_text(encoding="utf-8"))

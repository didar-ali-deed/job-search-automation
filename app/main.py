"""FastAPI Main Application and minimal responsive web dashboard."""
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import init_db, get_db
from app.models import Job, SearchTask
from app.schemas import StatisticsResponse
from app.api import search, jobs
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
    """Minimal, responsive, zero-cost web dashboard for searching and viewing verified jobs."""
    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8">
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <title>Zero-Cost Job Search Automation</title>
      <style>
        :root {
          --primary: #1e40af;
          --primary-hover: #1d4ed8;
          --bg: #f8fafc;
          --card: #ffffff;
          --border: #e2e8f0;
          --text: #0f172a;
          --text-muted: #64748b;
          --success: #15803d;
          --warning: #b45309;
          --danger: #b91c1c;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
        body { background: var(--bg); color: var(--text); padding: 24px; line-height: 1.5; }
        .container { max-width: 1200px; margin: 0 auto; }
        header { margin-bottom: 24px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); padding-bottom: 16px; }
        h1 { font-size: 1.5rem; font-weight: 700; color: var(--primary); }
        .badge { font-size: 0.75rem; padding: 4px 8px; border-radius: 9999px; font-weight: 600; text-transform: uppercase; }
        .badge-open { background: #dcfce7; color: var(--success); }
        .badge-avail { background: #fef3c7; color: var(--warning); }
        .badge-closed { background: #fee2e2; color: var(--danger); }
        .badge-uncertain { background: #f1f5f9; color: var(--text-muted); }
        .search-card { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 20px; margin-bottom: 24px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }
        .form-group { margin-bottom: 16px; }
        label { display: block; font-weight: 600; font-size: 0.875rem; margin-bottom: 6px; }
        input[type="text"], select { width: 100%; padding: 10px 14px; border: 1px solid var(--border); border-radius: 6px; font-size: 0.95rem; }
        .btn { background: var(--primary); color: white; border: none; padding: 10px 20px; border-radius: 6px; font-weight: 600; cursor: pointer; transition: background 0.15s; }
        .btn:hover { background: var(--primary-hover); }
        .stats-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 24px; }
        .stat-card { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 16px; text-align: center; }
        .stat-val { font-size: 1.8rem; font-weight: 700; color: var(--primary); }
        .stat-lbl { font-size: 0.85rem; color: var(--text-muted); }
        table { width: 100%; border-collapse: collapse; background: var(--card); border-radius: 8px; overflow: hidden; border: 1px solid var(--border); }
        th, td { padding: 12px 16px; text-align: left; border-bottom: 1px solid var(--border); font-size: 0.9rem; }
        th { background: #f1f5f9; font-weight: 600; color: var(--text-muted); }
        tr:hover { background: #f8fafc; }
        a { color: var(--primary); text-decoration: none; font-weight: 500; }
        a:hover { text-decoration: underline; }
        .actions-btn { font-size: 0.75rem; padding: 4px 8px; background: #e2e8f0; border-radius: 4px; cursor: pointer; border: none; }
        #status-bar { padding: 10px; margin-bottom: 16px; border-radius: 6px; display: none; }
      </style>
    </head>
    <body>
      <div class="container">
        <header>
          <div>
            <h1>Intelligent Job Search Automation</h1>
            <p style="color: var(--text-muted); font-size: 0.875rem;">100% Zero-Cost • Direct Career Discovery • Playwright & BS4 Verification</p>
          </div>
          <div><a href="/docs" target="_blank" style="font-size: 0.875rem;">FastAPI Swagger Docs &rarr;</a></div>
        </header>

        <div id="status-bar"></div>

        <div class="stats-grid">
          <div class="stat-card">
            <div class="stat-val" id="stat-total">0</div>
            <div class="stat-lbl">Total Discovered</div>
          </div>
          <div class="stat-card">
            <div class="stat-val" id="stat-open" style="color: var(--success);">0</div>
            <div class="stat-lbl">Verified Open</div>
          </div>
          <div class="stat-card">
            <div class="stat-val" id="stat-avail" style="color: var(--warning);">0</div>
            <div class="stat-lbl">Application Available</div>
          </div>
          <div class="stat-card">
            <div class="stat-val" id="stat-searches">0</div>
            <div class="stat-lbl">Searches Executed</div>
          </div>
        </div>

        <div class="search-card">
          <form id="search-form" onsubmit="handleSearch(event)">
            <div class="form-group">
              <label for="job_titles">Dynamic Job Title(s) (comma separated)</label>
              <input type="text" id="job_titles" placeholder="e.g. Data Analyst, Python Developer, AI Engineer" required />
            </div>
            <div style="display: grid; grid-template-columns: 2fr 1fr; gap: 16px;">
              <div class="form-group">
                <label for="search_mode">Search Mode</label>
                <select id="search_mode">
                  <option value="pakistan_all">OPTION 1: Pakistan — All Cities (Punjab, Sindh, KPK, Balochistan, GB, AJK)</option>
                  <option value="remote_pakistan">OPTION 2: Remote — Pakistan-Eligible Only (Worldwide/EMEA/Asia)</option>
                  <option value="overseas">OPTION 3: Overseas — Relocation & Visa Sponsorship (UAE, Saudi, Qatar, Kuwait)</option>
                  <option value="pakistan_onsite">OPTION 4: Pakistan — Strictly Onsite (No Remote / Hybrid)</option>
                </select>
              </div>
              <div class="form-group" style="display: flex; align-items: flex-end;">
                <button type="submit" class="btn" style="width: 100%; height: 42px;" id="submit-btn">Discover Jobs</button>
              </div>
            </div>
          </form>
        </div>

        <div style="margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center;">
          <h2 style="font-size: 1.15rem; font-weight: 600;">Discovered Vacancies</h2>
          <button class="actions-btn" onclick="loadJobs()">Refresh Table</button>
        </div>

        <table id="jobs-table">
          <thead>
            <tr>
              <th>Job Title</th>
              <th>Company</th>
              <th>Location</th>
              <th>Work Mode</th>
              <th>Status</th>
              <th>Visa / Relocation</th>
              <th>Source & Direct Apply</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="jobs-body">
            <tr><td colspan="8" style="text-align:center; color: var(--text-muted);">Loading jobs...</td></tr>
          </tbody>
        </table>
      </div>

      <script>
        async function loadStats() {
          try {
            const res = await fetch('/api/statistics');
            const data = await res.json();
            document.getElementById('stat-total').innerText = data.total_jobs;
            document.getElementById('stat-open').innerText = data.verified_open;
            document.getElementById('stat-avail').innerText = data.application_page_available;
            document.getElementById('stat-searches').innerText = data.total_searches_run;
          } catch(e) { console.error(e); }
        }

        async function loadJobs() {
          try {
            const res = await fetch('/api/jobs?limit=100');
            const data = await res.json();
            const tbody = document.getElementById('jobs-body');
            tbody.innerHTML = '';
            if (data.length === 0) {
              tbody.innerHTML = '<tr><td colspan="8" style="text-align:center; padding: 20px;">No vacancies discovered yet. Submit a search above!</td></tr>';
              return;
            }
            data.forEach(job => {
              const tr = document.createElement('tr');
              let badgeClass = 'badge-uncertain';
              if (job.vacancy_status === 'VERIFIED OPEN') badgeClass = 'badge-open';
              else if (job.vacancy_status === 'APPLICATION PAGE AVAILABLE') badgeClass = 'badge-avail';
              else if (['CLOSED', 'EXPIRED'].includes(job.vacancy_status)) badgeClass = 'badge-closed';

              const applyLink = job.direct_apply_url ? `<a href="${job.direct_apply_url}" target="_blank" style="font-weight:600; color: #15803d;">Apply Direct &rarr;</a>` : '<span style="color: var(--text-muted); font-size:0.8rem;">No direct form link</span>';
              const sourceLink = `<a href="${job.original_vacancy_url}" target="_blank" style="font-size:0.8rem; color: #64748b;">${job.source_domain || 'Official Vacancy'}</a>`;

              tr.innerHTML = `
                <td><strong>${job.job_title}</strong></td>
                <td>${job.company}</td>
                <td>${job.location}</td>
                <td>${job.work_mode}</td>
                <td><span class="badge ${badgeClass}">${job.vacancy_status}</span></td>
                <td><span style="font-size:0.85rem;">${job.visa_sponsorship || 'Not mentioned'}</span></td>
                <td>
                  <div>${applyLink}</div>
                  <div>${sourceLink}</div>
                </td>
                <td>
                  <button class="actions-btn" onclick="reverifyJob(${job.id})">Re-Verify</button>
                </td>
              `;
              tbody.appendChild(tr);
            });
          } catch(e) { console.error(e); }
        }

        async function reverifyJob(id) {
          const statusBar = document.getElementById('status-bar');
          statusBar.style.display = 'block';
          statusBar.style.background = '#e0f2fe';
          statusBar.innerText = `Re-verifying vacancy #${id}...`;
          try {
            const res = await fetch(`/api/jobs/${id}/verify`, { method: 'POST' });
            const data = await res.json();
            statusBar.innerText = `Job #${id} status: ${data.vacancy_status} (${data.verification_notes})`;
            loadJobs();
            loadStats();
          } catch(e) {
            statusBar.innerText = `Error verifying job: ${e}`;
          }
        }

        async function handleSearch(e) {
          e.preventDefault();
          const titles = document.getElementById('job_titles').value.split(',').map(s => s.trim()).filter(Boolean);
          const mode = document.getElementById('search_mode').value;
          const btn = document.getElementById('submit-btn');
          const statusBar = document.getElementById('status-bar');

          btn.disabled = true;
          btn.innerText = 'Searching...';
          statusBar.style.display = 'block';
          statusBar.style.background = '#e0f2fe';
          statusBar.innerText = `Executing search for "${titles.join(', ')}"... Browsing career pages...`;

          try {
            const res = await fetch('/api/search', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ job_titles: titles, mode: mode, max_results_per_title: 15 })
            });
            const task = await res.json();
            pollTask(task.id);
          } catch(err) {
            statusBar.innerText = `Search error: ${err}`;
            btn.disabled = false;
            btn.innerText = 'Discover Jobs';
          }
        }

        async function pollTask(taskId) {
          const statusBar = document.getElementById('status-bar');
          const btn = document.getElementById('submit-btn');
          const interval = setInterval(async () => {
            try {
              const res = await fetch(`/api/search/${taskId}`);
              const data = await res.json();
              if (data.status === 'COMPLETED') {
                clearInterval(interval);
                statusBar.style.background = '#dcfce7';
                statusBar.innerText = `Search finished! Discovered ${data.total_found} vacancies (${data.verified_open_count} verified open/available).`;
                btn.disabled = false;
                btn.innerText = 'Discover Jobs';
                loadStats();
                loadJobs();
              } else if (data.status === 'FAILED') {
                clearInterval(interval);
                statusBar.style.background = '#fee2e2';
                statusBar.innerText = `Search failed: ${data.error_message}`;
                btn.disabled = false;
                btn.innerText = 'Discover Jobs';
              }
            } catch(e) { console.error(e); }
          }, 3000);
        }

        loadStats();
        loadJobs();
      </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html)

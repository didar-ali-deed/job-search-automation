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
          --info: #64748b;
        }

        /* Contrast improvements */
        --badge-bg-open: #16a34a;
        --badge-bg-avail: #d97706;
        --badge-bg-uncertain: #6b7280;
        --badge-bg-closed: #dc2626;

        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
        body { background: var(--bg); color: var(--text); margin: 0; min-height: 100vh; line-height: 1.5; }
        .container { max-width: 1200px; margin: 0 auto; padding: 24px; }

        /* Header */
        header { margin-bottom: 24px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); padding-bottom: 16px; }
        h1 { font-size: 1.5rem; font-weight: 700; color: var(--primary); }

        /* Badges - proper contrast */
        .badge { font-size: 0.68rem; padding: 3px 6px; border-radius: 9999px; font-weight: 600; text-transform: uppercase; display: inline-flex; align-items: center; gap: 4px; }
        .badge-open { background: var(--badge-bg-open); color: #fff; }
        .badge-avail { background: #fbbf24; color: #78350f; }
        .badge-uncertain { background: #4b5563; color: #fff; }
        .badge-closed { background: var(--badge-bg-closed); color: #fff; }
        .badge-info { background: #9ca3af; color: #fff; }

        /* Job cards */
        .job-card { border: 1px solid var(--border); border-radius: 8px; padding: 16px; margin: 12px 0; background: var(--card); transition: box-shadow 0.15s ease; }
        .job-card:hover { box-shadow: 0 1px 2px rgba(0,0,0,0.05); }
        .job-card h3 { font-size: 1.1rem; font-weight: 600; margin-bottom: 8px; color: var(--text); }
        .job-card p { font-size: 0.85rem; color: var(--text-muted); margin: 4px 0; }

        /* Status tags inline */
        .status-tag { display: inline-block; padding: 2px 6px; border-radius: 4px; font-size: 0.65rem; font-weight: 500; text-transform: uppercase; margin-left: 8px; }
        .status-verified { background: #dcfce7; color: #16a34a; }
        .status-available { background: #fef3c7; color: #d97706; }
        .status-uncert { background: #e5e7eb; color: #374151; }
        .status-closed { background: #fee2e2; color: #dc2626; }

        /* Tables */
        table { width: 100%; border-collapse: collapse; }
        th, td { padding: 8px 12px; text-align: left; border-bottom: 1px solid var(--border); }
        th { font-size: 0.7rem; text-transform: uppercase; color: var(--text-muted); font-weight: 600; }
        tr:hover td { background: #f1f5f9; }

        /* Buttons */
        .btn { display: inline-block; padding: 6px 12px; border-radius: 6px; font-size: 0.85rem; font-weight: 500; cursor: pointer; border: none; transition: background 0.15s ease; }
        .btn-primary { background: var(--primary); color: #fff; }
        .btn-primary:hover { background: var(--primary-hover); }
        .btn-secondary { background: #f3f4f6; color: var(--text); }
        .btn-secondary:hover { background: #e5e7eb; }

        /* Jobs grid */
        .jobs-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 16px; }

        .empty-state { padding: 40px; text-align: center; color: var(--text-muted); }
        .loading { display: inline-block; width: 16px; height: 16px; border: 2px solid var(--border); border-top-color: var(--primary); border-radius: 50%; animation: spin 0.8s linear infinite; }
        @keyframes spin { to { transform: rotate(360deg); } }

        /* Modal overlay for verification results */
        .modal { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.4); backdrop-filter: blur(4px); justify-content: center; align-items: center; }
        .modal.active { display: flex; }
        .modal-content { background: var(--card); padding: 24px; border-radius: 8px; width: 90%; max-width: 400px; }
        .modal-close { float: right; font-size: 1.5rem; cursor: pointer; color: var(--text-muted); }

        /* Cards grid */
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
                  <option value="pakistan_onsite">OPTION 4: Pakistan — Strictly Onsite (No Remote/Hybrid)</option>
                </select>
              </div>
            </div>
          </form>
        </div>

        <!-- Jobs table (populated by JS) -->
        <div id="jobs-container"></div>

        <!-- Re-verification modal -->
        <div id="modal" class="modal-content">
          <div class="modal-close" onclick="closeModal()">✕</div>
          <div id="modal-body"></div>
        </div>

        <script>
          // --- Helpers ---
          function closeModal(){ document.getElementById('modal').classList.remove('active'); }

          // --- Load stats ---
          async function loadStats(){
            const res = await fetch('/api/statistics');
            const data = await res.json();
            const totalEl = document.getElementById('stat-total');
            const openEl = document.getElementById('stat-open');
            const availEl = document.getElementById('stat-avail');
            const searchesEl = document.getElementById('stat-searches');
            if (totalEl) totalEl.textContent = data.total_jobs || '0';
            if (openEl) openEl.textContent = data.verified_open || '0';
            if (availEl) availEl.textContent = data.application_page_available || '0';
            if (searchesEl) searchesEl.textContent = data.total_searches_run || '0';
          }

          // --- Load jobs ---
          async function loadJobs(){
            const container = document.getElementById('jobs-container');
            if (!container) return;
            try {
              const res = await fetch('/api/jobs');
              const data = await res.json();

              if (!data || data.length === 0) {
                container.innerHTML = '<div class="empty-state"><p>No jobs found yet. Run a search from the form above to discover vacancies.</p></div>';
                return;
              }

              let html = '<div class="jobs-grid">';

              data.forEach(j => {
                const statusClass = j.vacancy_status === 'VERIFIED OPEN' ? 'status-verified'
                  : j.vacancy_status === 'APPLICATION PAGE AVAILABLE' ? 'status-available'
                  : j.vacancy_status === 'STATUS UNCERTAIN' ? 'status-uncert'
                  : 'status-closed';
                const badgeClass = j.vacancy_status === 'VERIFIED OPEN' ? 'badge-open'
                  : j.vacancy_status === 'APPLICATION PAGE AVAILABLE' ? 'badge-avail'
                  : j.vacancy_status === 'STATUS UNCERTAIN' ? 'badge-uncertain'
                  : 'badge-closed';
                const lastVerified = j.last_verified_at ? new Date(j.last_verified_at).toLocaleString() : 'Never';
                const applyUrl = j.direct_apply_url || j.original_vacancy_url || '#';
                const hasApply = j.direct_apply_url ? '' : 'style="color:var(--text-muted); cursor:not-allowed;"';
                const description = j.description ? `<p style="font-size:0.8rem;color:var(--text-muted);margin-top:8px;">${escapeHtml(j.description)}</p>` : '';
                const countryBadge = j.country ? `<span class="badge badge-info">${escapeHtml(j.country)}</span>` : '';
                html += `
                  <div class="job-card">
                    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;">
                      <div style="flex:1;">
                        <div style="display:flex;align-items:baseline;gap:8px;">
                          <h3 style="font-size:1.05rem;font-weight:700;color:var(--text);">${escapeHtml(j.job_title || 'Untitled')}</h3>
                          ${countryBadge}
                        </div>
                        <p style="font-size:0.85rem;color:var(--text-muted);margin-top:2px;">
                          <strong>${escapeHtml(j.company || 'Unknown company')}</strong>
                          ${j.location ? ' • ' + escapeHtml(j.location) : ''}
                          ${j.work_mode ? ' • ' + escapeHtml(j.work_mode) : ''}
                        </p>
                        ${description}
                      </div>
                      <div style="text-align:right;">
                        <span class="badge ${badgeClass}" style="font-size:0.65rem;">${escapeHtml(j.vacancy_status || 'UNVERIFIED')}</span>
                        <span class="status-tag ${statusClass}" style="font-size:0.65rem;margin-top:4px;display:block;">${escapeHtml(j.visa_sponsorship || 'Not mentioned')}</span>
                        <div style="font-size:0.7rem;color:var(--text-muted);margin-top:4px;">Verified: ${lastVerified}</div>
                      </div>
                    </div>
                    <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap;">
                      <a href="${escapeHtml(applyUrl)}" target="_blank" class="btn btn-primary" ${hasApply}>Apply Direct &rarr;</a>
                      <a href="${escapeHtml(j.original_vacancy_url || '#')}" target="_blank" class="btn btn-secondary" style="font-size:0.75rem;padding:4px 8px;">Source</a>
                    </div>
                    <div style="margin-top:12px;border-top:1px solid var(--border);padding-top:8px;">
                      <button class="actions-btn" onclick="reverifyJob(${j.id})" style="padding:6px 10px;">Re-Verify</button>
                    </div>
                  </div>
                `;
              });
              container.innerHTML = html;
            } catch(e) {
              container.innerHTML = '<div class="empty-state" style="color:var(--danger);"><p>Failed to load jobs.</p></div>';
              console.error(e);
            }
          }

          function escapeHtml(text){
            const d = document.createElement('div');
            d.textContent = text || '';
            return d.innerHTML;
          }

          // --- Poll search task ---
          async function pollTask(taskId){
            const statusBar = document.getElementById('status-bar');
            const btn = document.getElementById('submit-btn');
            const interval = setInterval(async () => {
              try{
                const res = await fetch(`/api/search/${taskId}`);
                const data = await res.json();
                if (data.status === 'COMPLETED'){
                  clearInterval(interval);
                  statusBar.style.background='#dcfce7';
                  statusBar.innerText=`Search finished! Discovered ${data.total_found} vacancies (${data.verified_open_count} verified open/available).`;
                  btn.disabled=false;
                  btn.innerText='Discover Jobs';
                  loadStats(); loadJobs();
                } else if (data.status === 'FAILED'){
                  clearInterval(interval);
                  statusBar.style.background='#fee2e2';
                  statusBar.innerText=`Search failed: ${data.error_message}`;
                  btn.disabled=false;
                  btn.innerText='Discover Jobs';
                }
              } catch(e){ console.error(e); }
            },3000);
          }

          // --- Initial loads ---
          loadStats();
          loadJobs();

          // --- Event handlers ---
          document.getElementById('search-form').addEventListener('submit', handleSearch);
          window.closeModal = closeModal;
        </script>
      </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html)

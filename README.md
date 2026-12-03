# Zero-Cost Intelligent Job Search Automation System

A lightweight, reliable, and completely zero-cost Python and FastAPI job search automation system that browses the internet, discovers vacancies directly from employer career pages, verifies application links, and returns relevant jobs based on dynamically entered job titles.

## 1. Strict Zero-Cost Architecture

- **No Paid APIs**: Operates without Google Search API, scraping APIs, paid proxy services, or paid LLM tokens.
- **Search Interfaces**: Free, multi-engine discovery via DuckDuckGo HTML, Bing Search, and Playwright Chromium headless fallback.
- **Career Page Priority**: Discovers jobs directly from employer domains and official ATS portals:
  - Greenhouse (`boards.greenhouse.io`)
  - Lever (`jobs.lever.co`)
  - Ashby (`jobs.ashbyhq.com`)
  - Workday (`myworkdayjobs.com`)
  - SmartRecruiters, SAP SuccessFactors, and direct company careers.
- **Storage & Scheduling**: Built on SQLite with SQLAlchemy and APScheduler for automated local runs. No Redis, PostgreSQL, or Docker dependencies.

---

## 2. Four Independent Search Options

1. **OPTION 1: PAKISTAN — ALL CITIES**
   - Discovers vacancies nationwide across all provinces: Punjab, Sindh, Khyber Pakhtunkhwa, Balochistan, Gilgit-Baltistan, and Azad Jammu and Kashmir.
   - Covers onsite, hybrid, and remote jobs located in Pakistan.

2. **OPTION 2: REMOTE — PAKISTAN-ELIGIBLE ONLY**
   - Finds international and domestic remote vacancies explicitly open to candidates residing in Pakistan (Worldwide, EMEA, Asia).
   - Strictly excludes US-only, UK-only, EU-only, and authorization-restricted postings.

3. **OPTION 3: OVERSEAS — RELOCATION OPPORTUNITIES**
   - Discovers jobs outside Pakistan (Priority GCC: UAE, Saudi Arabia, Qatar, Kuwait, Oman, Bahrain).
   - Tracks visa sponsorship separately: `Confirmed`, `Mentioned but unclear`, `Not mentioned`, `Not offered`.

4. **OPTION 4: PAKISTAN — STRICTLY ONSITE**
   - Focuses strictly on physical workplace attendance positions in Pakistan (banks, hospitals, universities, IT departments, software companies).
   - Excludes hybrid and fully remote jobs.

---

## 3. Dynamic Job Title Input

Never hardcoded to predefined professions. Users can specify any title or combination of titles:
- Single: `Data Analyst`
- Multiple: `Python Developer, AI Engineer, Data Analyst`
- Specialized: `IT Support Engineer, Computer Operator, Lab Instructor`

---

## 4. Vacancy Status Verification Labels

Every vacancy is verified against actual page content:
- `VERIFIED OPEN`: Active direct application form or active submission inputs confirmed.
- `APPLICATION PAGE AVAILABLE`: Direct application link or external ATS form located.
- `STATUS UNCERTAIN`: Page loaded successfully but direct form was not unambiguously detected.
- `CLOSED` / `EXPIRED`: Page contains closure notices or HTTP 404/410.
- `UNVERIFIED`: Newly discovered link pending automated re-verification.

---

## 5. Quick Start Guide

### Installation

```bash
git clone https://github.com/your-username/job-search-automation.git
cd job-search-automation

# Install Python requirements
pip install -r requirements.txt

# Install Playwright Chromium
playwright install chromium
```

### Running the CLI

```bash
python run.py --title "Data Analyst" --mode pakistan_all --dry-run
python run.py --title "Data Analyst" --limit 10 --source duckduckgo
python run.py --stats
python run.py --since 2026-01-01 --export csv --output recent-jobs.csv
python run.py --export xlsx --output jobs.xlsx
python run.py --server
```

Repeat `--title` for multiple roles or provide a comma-separated list. Search providers
are DuckDuckGo, Bing, and Google via Playwright; `--source` restricts a run to one provider.
`--dry-run` prints the first four planned queries per title without making search requests.
`--limit` applies per title. Reports can be limited with `--since YYYY-MM-DD` and
`--unseen-only`; `--stats` reports saved-job totals. Exports include relevance breakdown
inputs, application state, and available apply links.

HTTP requests check and cache each host's `robots.txt` for up to 24 hours and fail closed
when rules deny access or cannot be fetched. `HOST_REQUEST_DELAY` sets the minimum delay
between HTTP requests to a host. Robots rules do not replace a site's terms of service;
review provider and employer terms before enabling a source.

### Optional Telegram digest

Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` to receive the daily top-match
digest. Leave either value blank to disable delivery. `DIGEST_TOP_N` controls the number
of unseen open matches delivered (1–100); successfully delivered jobs are marked shown.

### Assumptions to review

- **Assumption:** the default role, include, and exclude keywords are a starting profile; tune them in `.env` for your actual qualifications and target employers.
- **Assumption:** “closing soon” means an ISO-format deadline within seven calendar days.
- **Assumption:** location and sponsorship eligibility are inferred from posting text and configured keyword lists; ambiguous postings are excluded from strict Pakistan-remote and overseas searches.
- **Assumption:** public HTML search results may be used only where the selected search provider's terms permit it; `--source` lets you restrict runs to a provider you have reviewed.

### Running the FastAPI Server & Web Dashboard

```bash
python run.py --server
```
- Open [http://127.0.0.1:8000](http://127.0.0.1:8000) for the responsive web dashboard.
- Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) for the interactive Swagger OpenAPI docs.

---

## 6. API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/search/options` | Returns the 4 search modes |
| `POST` | `/api/search` | Initiates search task for dynamic titles |
| `GET` | `/api/search/{search_id}` | Checks search progress & discovered count |
| `GET` | `/api/jobs` | Retrieves discovered jobs with sorting/filtering |
| `GET` | `/api/jobs/{job_id}` | Retrieves detailed vacancy record |
| `POST` | `/api/jobs/{job_id}/verify` | Re-verifies live vacancy & apply link |
| `GET` | `/api/statistics` | Discovered jobs and status metrics |
| `GET` | `/api/health` | Health check endpoint |

---

## 7. Running the Test Suite

```bash
python -m pytest tests/ -v
```
All unit tests and integration tests run offline using mock DOM fixtures and local SQLite databases.

## Dashboard search and filters

Start the dashboard with `python run.py --server` and open `http://127.0.0.1:8000`.
Enter a title or a natural-language request, then refine results by location, city,
work arrangement, experience, employment type, salary and currency, posting date,
skills, company, and vacancy status. Filters combine with one another. Salary filters
require a currency because amounts in different currencies are not comparable. Posting
date filters use verified `datePosted` metadata when a source provides it; unknown dates
are excluded when a date range is selected.

Search, saved-job, tracking, history, and alert APIs are available under `/api/search`,
`/api/jobs`, and `/api/schedules`. Saved alerts run at their configured Pakistan time.
Telegram digests are optional and require `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.

## Optional local AI query interpretation

By default, query interpretation uses a deterministic offline parser. To use a local
Ollama-compatible model, install Ollama separately, download a model such as
`llama3.2:3b`, then set these values in `.env`:

```dotenv
LOCAL_LLM_URL=http://127.0.0.1:11434/api/generate
LOCAL_LLM_MODEL=llama3.2:3b
LOCAL_LLM_TIMEOUT_SECONDS=8
```

The model only interprets query intent. Search results still come from employer and ATS
pages, and explicit filters are validated and enforced by the API. If the local model is
unavailable or returns invalid output, the offline parser is used automatically.

"""Application configuration using pydantic-settings or os.environ."""
import os
from pathlib import Path
from dotenv import load_dotenv


def _csv_setting(name: str, default: str) -> tuple[str, ...]:
    return tuple(part.strip().lower() for part in os.getenv(name, default).split(",") if part.strip())

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Database
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR}/jobs.db")

# Browser / Scraping settings
BROWSER_HEADLESS = os.getenv("BROWSER_HEADLESS", "true").lower() in ("true", "1", "yes")
BROWSER_TIMEOUT_MS = int(os.getenv("BROWSER_TIMEOUT_MS", "30000"))
REQUEST_DELAY_MIN = float(os.getenv("REQUEST_DELAY_MIN", "1.0"))
REQUEST_DELAY_MAX = float(os.getenv("REQUEST_DELAY_MAX", "2.5"))
HOST_REQUEST_DELAY = float(os.getenv("HOST_REQUEST_DELAY", "2.0"))
if HOST_REQUEST_DELAY < 0:
    raise ValueError("HOST_REQUEST_DELAY cannot be negative")

# API Host & Port
APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("APP_PORT", "8000"))

# Scheduler
SCHEDULE_TIMEZONE = os.getenv("SCHEDULE_TIMEZONE", "Asia/Karachi")
SCHEDULE_HOUR = int(os.getenv("SCHEDULE_HOUR", "20"))
SCHEDULE_MINUTE = int(os.getenv("SCHEDULE_MINUTE", "0"))

# Search Mode definitions
MODE_PAKISTAN_ALL = "pakistan_all"
MODE_REMOTE_PAKISTAN = "remote_pakistan"
MODE_OVERSEAS = "overseas"
MODE_PAKISTAN_ONSITE = "pakistan_onsite"

VALID_SEARCH_MODES = [
    MODE_PAKISTAN_ALL,
    MODE_REMOTE_PAKISTAN,
    MODE_OVERSEAS,
    MODE_PAKISTAN_ONSITE,
]

SEARCH_MODE_DETAILS = {
    MODE_PAKISTAN_ALL: {
        "title": "Pakistan — All Cities",
        "description": "Find nationwide vacancies across Pakistan (Punjab, Sindh, KPK, Balochistan, GB, AJK) including onsite, hybrid, and remote jobs.",
        "country": "Pakistan",
    },
    MODE_REMOTE_PAKISTAN: {
        "title": "Remote — Pakistan-Eligible Only",
        "description": "Find worldwide, EMEA, and Asia remote jobs accepting applicants residing in Pakistan. Excludes US/UK/EU only roles.",
        "country": "Remote (Pakistan Eligible)",
    },
    MODE_OVERSEAS: {
        "title": "Overseas — Relocation Opportunities",
        "description": "Find international vacancies outside Pakistan (UAE, Saudi Arabia, Qatar, Kuwait, Oman, Bahrain, etc.) with visa sponsorship or relocation tracking.",
        "country": "Overseas",
    },
    MODE_PAKISTAN_ONSITE: {
        "title": "Pakistan — Strictly Onsite",
        "description": "Find strictly onsite physical attendance positions across Pakistan. Excludes fully remote and hybrid roles.",
        "country": "Pakistan (Onsite)",
    },
}

# Pakistan Cities list
PAKISTAN_CITIES = {
    "Punjab": [
        "Lahore", "Rawalpindi", "Islamabad", "Faisalabad", "Multan", "Gujranwala",
        "Sialkot", "Gujrat", "Sargodha", "Bahawalpur", "Rahim Yar Khan",
        "Sheikhupura", "Jhelum", "Chakwal", "Attock", "Sahiwal", "Kasur"
    ],
    "Sindh": [
        "Karachi", "Hyderabad", "Sukkur", "Larkana", "Nawabshah", "Mirpur Khas"
    ],
    "Khyber Pakhtunkhwa": [
        "Peshawar", "Mardan", "Abbottabad", "Mansehra", "Swat", "Mingora",
        "Chitral", "Kohat", "Bannu", "Dera Ismail Khan", "Swabi", "Haripur"
    ],
    "Balochistan": [
        "Quetta", "Gwadar", "Turbat", "Khuzdar"
    ],
    "Gilgit-Baltistan": [
        "Gilgit", "Skardu", "Hunza"
    ],
    "Azad Jammu and Kashmir": [
        "Muzaffarabad", "Mirpur", "Rawalakot"
    ]
}

# Overseas Priority Countries & Cities
OVERSEAS_TARGETS = {
    "UAE": ["Dubai", "Abu Dhabi", "Sharjah", "Ajman", "Ras Al Khaimah"],
    "Saudi Arabia": ["Riyadh", "Jeddah", "Dammam", "Khobar"],
    "Qatar": ["Doha"],
    "Kuwait": ["Kuwait City", "Al Ahmadi", "Hawalli"],
    "Oman": ["Muscat"],
    "Bahrain": ["Manama"]
}

# Recognizable ATS domains
SUPPORTED_ATS_DOMAINS = [
    "greenhouse.io",
    "jobs.lever.co",
    "ashbyhq.com",
    "myworkdayjobs.com",
    "smartrecruiters.com",
    "oraclecloud.com",
    "successfactors.com"
]

# Deterministic profile rules. Environment overrides accept comma-separated terms.
PROFILE_ROLE_KEYWORDS = _csv_setting(
    "PROFILE_ROLE_KEYWORDS",
    "ai engineer,ai/ml engineer,machine learning engineer,data analyst,data engineer,mis,network support,lab instructor,computer teacher",
)
PROFILE_MUST_HAVE = _csv_setting("PROFILE_MUST_HAVE", "")
PROFILE_EXCLUDE = _csv_setting("PROFILE_EXCLUDE", "principal,director,vice president,10+ years,10 years experience")
PROFILE_MAX_SENIORITY = os.getenv("PROFILE_MAX_SENIORITY", "junior").strip().lower()
PROFILE_PRIVATE_TECH_KEYWORDS = _csv_setting("PROFILE_PRIVATE_TECH_KEYWORDS", "software,data,technology,network,ai,machine learning,it support")
PROFILE_EDUCATION_KEYWORDS = _csv_setting("PROFILE_EDUCATION_KEYWORDS", "school,university,college,academy,teacher,instructor,lecturer")
PROFILE_GOVERNMENT_KEYWORDS = _csv_setting("PROFILE_GOVERNMENT_KEYWORDS", "government,public sector,ministry,department,federal,provincial")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
DIGEST_TOP_N = int(os.getenv("DIGEST_TOP_N", "10"))
if DIGEST_TOP_N < 1 or DIGEST_TOP_N > 100:
    raise ValueError("DIGEST_TOP_N must be between 1 and 100")


# Optional local Ollama-compatible model. Blank URL keeps interpretation local and rule-based.
LOCAL_LLM_URL = os.getenv("LOCAL_LLM_URL", "").strip()
LOCAL_LLM_MODEL = os.getenv("LOCAL_LLM_MODEL", "llama3.2:3b").strip()
LOCAL_LLM_TIMEOUT_SECONDS = float(os.getenv("LOCAL_LLM_TIMEOUT_SECONDS", "8"))

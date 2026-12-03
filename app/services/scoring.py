"""Deterministic, profile-driven job relevance scoring."""
import re
from typing import Any

from app.config import (
    PROFILE_EDUCATION_KEYWORDS,
    PROFILE_EXCLUDE,
    PROFILE_GOVERNMENT_KEYWORDS,
    PROFILE_MAX_SENIORITY,
    PROFILE_MUST_HAVE,
    PROFILE_PRIVATE_TECH_KEYWORDS,
    PROFILE_ROLE_KEYWORDS,
)


def _matching_terms(text: str, terms: tuple[str, ...]) -> list[str]:
    lowered = text.lower()
    return [term for term in terms if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", lowered)]


RELATED_TITLES = {
    "data analyst": ("business intelligence analyst", "bi analyst", "reporting analyst"),
    "business intelligence analyst": ("data analyst", "bi analyst", "reporting analyst"),
    "machine learning engineer": ("ml engineer", "ai engineer", "ai/ml engineer"),
    "ai engineer": ("machine learning engineer", "ml engineer", "ai/ml engineer"),
    "python developer": ("python software engineer", "python programmer"),
    "software developer": ("software engineer", "application developer"),
    "software engineer": ("software developer", "application developer"),
    "network engineer": ("network administrator", "network support engineer"),
}


def _matches_target_title(job_title: str, target_title: str) -> bool:
    """Match a requested title to a posting title, allowing known close equivalents."""
    job = " ".join(re.findall(r"[a-z0-9]+", job_title.lower()))
    target = " ".join(re.findall(r"[a-z0-9]+", target_title.lower()))
    if not job or not target:
        return False
    if re.search(rf"(?<!\w){re.escape(target)}(?!\w)", job):
        return True
    aliases = RELATED_TITLES.get(target, ())
    aliases = (*aliases, *(canonical for canonical, related in RELATED_TITLES.items() if target in related))
    return any(re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", job) for alias in aliases)


def score_job(
    title: str, company: str, location: str, description: str, target_title: str | None = None
) -> dict[str, Any]:
    """Return a 0–100 score, track, eligibility, and a human-readable score breakdown."""
    text = f"{title} {company} {location} {description}".lower()
    role_text = f"{title} {description}".lower()
    matched_roles = _matching_terms(role_text, PROFILE_ROLE_KEYWORDS)
    target_title_match = bool(target_title and _matches_target_title(title, target_title))
    excluded = _matching_terms(text, PROFILE_EXCLUDE)
    missing_must_have = [term for term in PROFILE_MUST_HAVE if term not in text]

    if _matching_terms(text, PROFILE_EDUCATION_KEYWORDS):
        track = "education"
    elif _matching_terms(text, PROFILE_GOVERNMENT_KEYWORDS):
        track = "government"
    elif _matching_terms(text, PROFILE_PRIVATE_TECH_KEYWORDS):
        track = "private_tech"
    else:
        track = "other"

    seniority_terms = ("senior", "lead", "principal", "staff", "manager", "director", "head of")
    seniority_excluded = PROFILE_MAX_SENIORITY in {"entry", "junior"} and any(term in text for term in seniority_terms)
    government_degree_missing = track == "government" and not any(
        term in text for term in ("bachelor", "bachelor's", "bachelors", "bs degree", "b.s.", "16 years of education")
    )

    breakdown = {
        "role_matches": matched_roles,
        "role_points": min(50, len(matched_roles) * 25),
        "target_title_match": target_title_match,
        "target_title_points": 50 if target_title_match else 0,
        "location_points": 20 if any(city in text for city in ("islamabad", "rawalpindi", "karachi", "lahore", "peshawar", "chitral", "gilgit")) else 0,
        "junior_points": 10 if any(term in text for term in ("junior", "entry level", "entry-level", "associate", "graduate", "trainee")) else 0,
        "must_have_matches": [term for term in PROFILE_MUST_HAVE if term in text],
        "missing_must_have": missing_must_have,
        "excluded_matches": excluded,
        "seniority_excluded": seniority_excluded,
        "government_degree_missing": government_degree_missing,
    }
    score = min(100, sum(int(breakdown[key]) for key in (
        "role_points", "target_title_points", "location_points", "junior_points"
    )))
    has_role_match = bool(matched_roles) or target_title_match
    seniority_allowed = target_title_match or not seniority_excluded
    eligible = has_role_match and not excluded and not missing_must_have and seniority_allowed and not government_degree_missing
    if not eligible:
        score = 0
    return {"score": score, "eligible": eligible, "track": track, "breakdown": breakdown}

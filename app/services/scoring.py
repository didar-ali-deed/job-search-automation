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


def score_job(title: str, company: str, location: str, description: str) -> dict[str, Any]:
    """Return a 0–100 score, track, eligibility, and a human-readable score breakdown."""
    text = f"{title} {company} {location} {description}".lower()
    matched_roles = _matching_terms(text, PROFILE_ROLE_KEYWORDS)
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
        "location_points": 20 if any(city in text for city in ("islamabad", "rawalpindi", "karachi", "lahore", "peshawar", "chitral", "gilgit")) else 0,
        "junior_points": 10 if any(term in text for term in ("junior", "entry level", "entry-level", "associate", "graduate", "trainee")) else 0,
        "must_have_matches": [term for term in PROFILE_MUST_HAVE if term in text],
        "missing_must_have": missing_must_have,
        "excluded_matches": excluded,
        "seniority_excluded": seniority_excluded,
        "government_degree_missing": government_degree_missing,
    }
    score = min(100, sum(int(breakdown[key]) for key in ("role_points", "location_points", "junior_points")))
    eligible = bool(matched_roles) and not excluded and not missing_must_have and not seniority_excluded and not government_degree_missing
    if not eligible:
        score = 0
    return {"score": score, "eligible": eligible, "track": track, "breakdown": breakdown}

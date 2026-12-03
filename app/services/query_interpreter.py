"""Interpret natural language using an optional local Ollama model and rule fallback."""
import json
import logging
import re
from datetime import date, timedelta
from typing import Any

import httpx

from app.config import LOCAL_LLM_MODEL, LOCAL_LLM_TIMEOUT_SECONDS, LOCAL_LLM_URL
from app.services.job_parser import JobParser

logger = logging.getLogger(__name__)
FILTER_KEYS = {
    "location", "city", "work_mode", "experience_level", "employment_type",
    "minimum_salary", "maximum_salary", "salary_currency", "posted_after",
    "posted_before", "required_skills", "company", "active_only",
}


def _amount(value: str) -> int:
    normalized = value.lower().replace(",", "").replace(" ", "")
    multiplier = 1_000_000 if normalized.endswith("m") else 1_000 if normalized.endswith("k") else 1
    return int(float(normalized.rstrip("km")) * multiplier)


def _rule_interpret(query: str) -> tuple[list[str], dict[str, Any]]:
    """Extract common job filters without a network or model dependency."""
    remaining = query.strip()
    filters: dict[str, Any] = {}
    for pattern, value in ((r"\b(remote|work from home|wfh)\b", "Remote"),
                           (r"\bhybrid\b", "Hybrid"),
                           (r"\b(onsite|on-site|in person)\b", "Onsite")):
        if re.search(pattern, remaining, re.I):
            filters["work_mode"] = value
            remaining = re.sub(pattern, " ", remaining, flags=re.I)
            break

    for word, level in (("internship", "Intern"), ("intern", "Intern"), ("senior", "Senior"),
                        ("lead", "Senior"), ("junior", "Entry"), ("entry-level", "Entry"),
                        ("mid-level", "Mid")):
        pattern = rf"\b{re.escape(word)}\b"
        if re.search(pattern, remaining, re.I):
            filters["experience_level"] = level
            remaining = re.sub(pattern, " ", remaining, flags=re.I)
            break

    for phrase, employment in (("full-time", "Full-time"), ("part-time", "Part-time"),
                               ("contract", "Contract"), ("internship", "Internship")):
        pattern = rf"\b{re.escape(phrase)}\b"
        if re.search(pattern, remaining, re.I):
            filters["employment_type"] = employment
            remaining = re.sub(pattern, " ", remaining, flags=re.I)
            break

    for marker, currency in (("pkr", "PKR"), ("rs", "PKR"), ("usd", "USD"), ("$", "USD"),
                             ("eur", "EUR"), ("€", "EUR"), ("gbp", "GBP"), ("£", "GBP"), ("aed", "AED")):
        if marker in remaining.lower():
            filters["salary_currency"] = currency
            break
    amount = r"\d[\d,]*(?:\.\d+)?\s*[km]?"
    salary_range = re.search(rf"(?:between|from)\s+({amount})\s+(?:and|to|-)\s+({amount})", remaining, re.I)
    if salary_range:
        filters["minimum_salary"], filters["maximum_salary"] = map(_amount, salary_range.groups())
        remaining = remaining.replace(salary_range.group(0), " ")
    elif "salary_currency" in filters:
        minimum = re.search(rf"(?:above|over|at least|minimum(?: salary)?(?: of)?)\s+({amount})", remaining, re.I)
        maximum = re.search(rf"(?:below|under|up to|less than|maximum(?: salary)?(?: of)?)\s+({amount})", remaining, re.I)
        if minimum:
            filters["minimum_salary"] = _amount(minimum.group(1))
            remaining = remaining.replace(minimum.group(0), " ")
        if maximum:
            filters["maximum_salary"] = _amount(maximum.group(1))
            remaining = remaining.replace(maximum.group(0), " ")

    date_window = re.search(r"last\s+(\d+)\s+days?", remaining, re.I)
    if date_window:
        filters["posted_after"] = (date.today() - timedelta(days=int(date_window.group(1)))).isoformat()
        remaining = remaining.replace(date_window.group(0), " ")
    elif re.search(r"\bthis week\b", remaining, re.I):
        filters["posted_after"] = (date.today() - timedelta(days=7)).isoformat()
        remaining = re.sub(r"\bthis week\b", " ", remaining, flags=re.I)

    if re.search(r"\b(active|open|currently hiring)\b", remaining, re.I):
        filters["active_only"] = True
        remaining = re.sub(r"\b(active|open|currently hiring)\b", " ", remaining, flags=re.I)

    company = re.search(r"\bat\s+([A-Za-z][A-Za-z0-9& .'-]+?)(?=\s+(?:in|near|with|remote|hybrid|onsite)\b|[,;]|$)", remaining, re.I)
    if company:
        filters["company"] = company.group(1).strip()
        remaining = remaining.replace(company.group(0), " ")
    location = re.search(r"\b(?:in|near|around)\s+([A-Za-z][A-Za-z .'-]+?)(?=\s+(?:with|requiring|salary|posted|at|for)\b|[,;]|$)", remaining, re.I)
    if location:
        filters["location"] = location.group(1).strip()
        filters["city"] = location.group(1).strip()
        remaining = remaining.replace(location.group(0), " ")

    skill_clause = re.search(r"\b(?:with|required skills?:|requiring)\s+(.+)$", remaining, re.I)
    skills = JobParser.extract_required_skills(skill_clause.group(1)) if skill_clause else []
    if skills:
        filters["required_skills"] = skills
        remaining = remaining[:skill_clause.start()]
    remaining = re.sub(r"\b(find|show|search for|looking for|jobs?|vacancies|roles?)\b", " ", remaining, flags=re.I)
    title = " ".join(remaining.split()).strip(" ,.-")
    return ([title] if title else []), filters


def _clean_model_result(payload: Any) -> tuple[list[str], dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("filters", {}), dict):
        raise ValueError("Model response must contain job_titles and filters objects")
    titles = payload.get("job_titles", [])
    if isinstance(titles, str):
        titles = [titles]
    if not isinstance(titles, list):
        raise ValueError("job_titles must be a list")
    titles = [value.strip()[:120] for value in titles if isinstance(value, str) and value.strip()][:5]
    filters = {key: value for key, value in payload.get("filters", {}).items() if key in FILTER_KEYS}
    for key in FILTER_KEYS - {"required_skills", "minimum_salary", "maximum_salary", "active_only"}:
        if key in filters and not isinstance(filters[key], str):
            filters.pop(key)
        elif key in filters:
            filters[key] = filters[key].strip()[:120]
    allowed_values = {
        "work_mode": {"remote", "hybrid", "onsite"},
        "experience_level": {"intern", "entry", "mid", "senior"},
        "employment_type": {"full-time", "part-time", "contract", "internship", "temporary"},
        "salary_currency": {"pkr", "usd", "eur", "gbp", "aed"},
    }
    for key, values in allowed_values.items():
        if key in filters and filters[key].lower() not in values:
            filters.pop(key)
        elif key in filters:
            filters[key] = next(value for value in ("Remote", "Hybrid", "Onsite", "Intern", "Entry", "Mid", "Senior", "Full-time", "Part-time", "Contract", "Internship", "Temporary", "PKR", "USD", "EUR", "GBP", "AED") if value.lower() == filters[key].lower())
    for key in ("posted_after", "posted_before"):
        if key in filters:
            try:
                filters[key] = date.fromisoformat(filters[key]).isoformat()
            except ValueError:
                filters.pop(key)
    for key in ("minimum_salary", "maximum_salary"):
        if key in filters and (not isinstance(filters[key], int) or filters[key] < 0):
            filters.pop(key)
    skills = filters.get("required_skills")
    filters["required_skills"] = [s.strip()[:50] for s in skills if isinstance(s, str) and s.strip()][:20] if isinstance(skills, list) else []
    filters["active_only"] = filters.get("active_only") is True
    if filters.get("minimum_salary", 0) > filters.get("maximum_salary", filters.get("minimum_salary", 0)):
        filters.pop("minimum_salary", None)
        filters.pop("maximum_salary", None)
    if filters.get("posted_after") and filters.get("posted_before") and filters["posted_after"] > filters["posted_before"]:
        filters.pop("posted_after", None)
        filters.pop("posted_before", None)
    return titles, filters


async def interpret_query(query: str) -> dict[str, Any]:
    """Return validated search intent; model failures always fall back to local rules."""
    fallback_titles, fallback_filters = _rule_interpret(query)
    if not LOCAL_LLM_URL:
        return {"job_titles": fallback_titles, "filters": fallback_filters, "ai_used": False}
    prompt = (
        "Extract job search intent as JSON: job_titles (array) and filters (object). "
        "Allowed filters: location, city, work_mode, experience_level, employment_type, "
        "minimum_salary, maximum_salary, salary_currency, posted_after, posted_before, "
        "required_skills, company, active_only. Never create job listings. Query: " + query
    )
    try:
        async with httpx.AsyncClient(timeout=LOCAL_LLM_TIMEOUT_SECONDS) as client:
            response = await client.post(LOCAL_LLM_URL, json={
                "model": LOCAL_LLM_MODEL, "prompt": prompt, "stream": False, "format": "json",
            })
            response.raise_for_status()
        titles, filters = _clean_model_result(json.loads(response.json().get("response", "")))
        if titles:
            for key, value in fallback_filters.items():
                # Deterministic extraction of explicit terms takes precedence over model output.
                filters[key] = value
            return {"job_titles": titles, "filters": filters, "ai_used": True}
    except Exception:
        logger.warning("Local query model unavailable; using deterministic interpretation", exc_info=True)
    return {"job_titles": fallback_titles, "filters": fallback_filters, "ai_used": False}

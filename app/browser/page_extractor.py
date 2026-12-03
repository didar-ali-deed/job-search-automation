"""HTML page extractor using BeautifulSoup4 for clean, high-speed DOM parsing."""
import re
import json
from typing import Dict, Any, List, Optional
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

class PageExtractor:
    """Extracts job vacancy details, application buttons, forms, and metadata from HTML."""

    # Words indicating direct application actions
    APPLY_KEYWORDS = [
        "apply now", "apply for this job", "apply for position", "submit application",
        "apply online", "start application", "apply with linkedin", "apply with resume",
        "easy apply", "fill application", "send application", "apply"
    ]

    # Words indicating closed, filled, or expired status
    CLOSED_KEYWORDS = [
        "this job is no longer available",
        "this position has been closed",
        "this posting has expired",
        "no longer accepting applications",
        "job is closed",
        "position filled",
        "vacancy closed",
        "application deadline has passed",
        "this job has expired",
        "not accepting new applicants",
        "the requisition has been closed"
    ]

    # Words confirming open application
    OPEN_INDICATORS = [
        "apply for this job",
        "submit application",
        "application form",
        "attach resume",
        "upload resume",
        "upload cv",
        "personal information",
        "contact information",
        "first name",
        "email address"
    ]

    @staticmethod
    def extract_structured_job_posting(soup: BeautifulSoup) -> Dict[str, Any]:
        """Read standards-based JobPosting JSON-LD when an employer publishes it."""
        documents = []
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                documents.append(json.loads(script.string or script.get_text()))
            except (TypeError, json.JSONDecodeError):
                continue

        def walk(value):
            if isinstance(value, list):
                for item in value:
                    yield from walk(item)
            elif isinstance(value, dict):
                types = value.get("@type", [])
                if isinstance(types, str):
                    types = [types]
                if "JobPosting" in types:
                    yield value
                for key in ("@graph", "itemListElement"):
                    if key in value:
                        yield from walk(value[key])

        posting = next((item for document in documents for item in walk(document)), None)
        if not posting:
            return {}

        organization = posting.get("hiringOrganization") or {}
        if isinstance(organization, list):
            organization = organization[0] if organization else {}
        locations = posting.get("jobLocation") or []
        if isinstance(locations, dict):
            locations = [locations]
        parsed_locations = []
        for place in locations:
            if not isinstance(place, dict):
                continue
            address = place.get("address") or {}
            if isinstance(address, str):
                parsed_locations.append(address)
            elif isinstance(address, dict):
                value = ", ".join(str(address[key]) for key in (
                    "addressLocality", "addressRegion", "addressCountry"
                ) if address.get(key))
                if value:
                    parsed_locations.append(value)

        salary = posting.get("baseSalary") or {}
        salary_value = salary.get("value") or {} if isinstance(salary, dict) else {}
        if not isinstance(salary_value, dict):
            salary_value = {"value": salary_value}
        skills = posting.get("skills") or posting.get("skillsRequired") or []
        if isinstance(skills, str):
            skills = [item.strip() for item in re.split(r"[,;]", skills) if item.strip()]
        employment = posting.get("employmentType")
        if isinstance(employment, list):
            employment = employment[0] if employment else None
        return {
            "job_title": posting.get("title"),
            "company": organization.get("name") if isinstance(organization, dict) else None,
            "location": parsed_locations[0] if parsed_locations else None,
            "publication_date": posting.get("datePosted"),
            "application_deadline": posting.get("validThrough"),
            "employment_type": employment,
            "salary_min": salary_value.get("minValue", salary_value.get("value")),
            "salary_max": salary_value.get("maxValue", salary_value.get("value")),
            "salary_currency": salary.get("currency") if isinstance(salary, dict) else None,
            "required_skills": skills if isinstance(skills, list) else [],
        }

    @staticmethod
    def parse_html(html_content: str) -> BeautifulSoup:
        return BeautifulSoup(html_content, "html.parser")

    @classmethod
    def check_vacancy_status(cls, soup: BeautifulSoup, page_text: Optional[str] = None) -> Dict[str, Any]:
        """Inspects page text and form elements to detect if vacancy is open, closed, or available."""
        text = (page_text or soup.get_text(separator=" ", strip=True)).lower()

        # Check for explicit closure signals
        for phrase in cls.CLOSED_KEYWORDS:
            if phrase in text:
                return {
                    "status": "CLOSED",
                    "reason": f"Page contains closure notice: '{phrase}'"
                }

        # Check for an active application form
        forms = soup.find_all("form")
        for form in forms:
            form_identity = " ".join((form.get("id", ""), " ".join(form.get("class", [])), form.get("action", ""))).lower()
            applicant_fields = form.find_all(["input", "textarea", "select"])
            field_names = " ".join(
                f"{field.get('name', '')} {field.get('id', '')} {field.get('autocomplete', '')}"
                for field in applicant_fields
            ).lower()
            has_resume_upload = bool(form.find("input", {"type": "file"}))
            has_applicant_fields = any(term in field_names for term in (
                "first_name", "firstname", "last_name", "lastname", "given-name",
                "resume", "cv", "phone", "applicant"
            ))
            has_submit_btn = False
            for btn in form.find_all(["button", "input"]):
                val = (btn.get("value") or btn.get_text() or "").strip().lower()
                if any(k in val for k in ("apply", "submit")):
                    has_submit_btn = True
                    break
            if has_resume_upload or (
                has_applicant_fields and (has_submit_btn or "application" in form_identity or "apply" in form_identity)
            ):
                return {
                    "status": "VERIFIED OPEN",
                    "reason": "Applicant form fields and submission controls detected",
                }

        # Check for presence of prominent apply links
        apply_links = cls.extract_apply_links(soup, base_url="")
        if apply_links:
            return {
                "status": "APPLICATION PAGE AVAILABLE",
                "reason": f"Found direct application trigger link: {apply_links[0]}"
            }

        return {
            "status": "STATUS UNCERTAIN",
            "reason": "Page loaded successfully but direct application form was not unambiguously detected"
        }

    @classmethod
    def extract_apply_links(cls, soup: BeautifulSoup, base_url: str) -> List[str]:
        """Finds links that point to the application form or external ATS."""
        links: List[str] = []
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            text = a.get_text(strip=True).lower()
            aria_label = (a.get("aria-label") or "").lower()
            btn_class = " ".join(a.get("class", [])).lower()

            # Ignore internal bookmark anchors or mailto
            if href.startswith("#") or href.startswith("javascript:"):
                continue

            # Check if text or link attributes mention applying
            is_apply_anchor = any(kw in text for kw in cls.APPLY_KEYWORDS) or \
                              any(kw in aria_label for kw in cls.APPLY_KEYWORDS) or \
                              "apply" in btn_class or "/apply" in href.lower()

            if is_apply_anchor:
                full_url = urljoin(base_url, href) if base_url else href
                if full_url not in links:
                    links.append(full_url)

        return links

    @staticmethod
    def extract_text_safely(soup: BeautifulSoup, selector: str) -> Optional[str]:
        el = soup.select_one(selector)
        return el.get_text(separator=" ", strip=True) if el else None

    @classmethod
    def extract_title_and_company(cls, soup: BeautifulSoup, page_title: str = "") -> Dict[str, Optional[str]]:
        """Heuristically extracts job title and company from metadata, h1, or title tag."""
        # 1. OpenGraph tags
        og_title = soup.find("meta", property="og:title")
        raw_title = og_title["content"].strip() if og_title and og_title.get("content") else ""

        if not raw_title:
            h1 = soup.find("h1")
            if h1:
                raw_title = h1.get_text(strip=True)
            elif soup.title:
                raw_title = soup.title.get_text(strip=True)
            else:
                raw_title = page_title

        # Try splitting on common separators (e.g. "Data Analyst - TechCorp - Lahore")
        company = None
        job_title = raw_title
        for sep in [" - ", " | ", " – ", " at "]:
            if sep in raw_title:
                parts = raw_title.split(sep)
                job_title = parts[0].strip()
                company = parts[1].strip()
                break

        return {"job_title": job_title, "company": company}

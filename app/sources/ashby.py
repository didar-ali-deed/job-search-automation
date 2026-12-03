"""Ashby (ashbyhq.com / jobs.ashbyhq.com) Vacancy Extractor."""
import re
from typing import Dict, Any
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
from app.sources.base import BaseSourceExtractor

class AshbyExtractor(BaseSourceExtractor):
    """Handles parsing official vacancies hosted on Ashby."""

    @classmethod
    def can_handle(cls, url: str) -> bool:
        domain = cls.extract_domain(url)
        return domain == "ashbyhq.com" or domain.endswith(".ashbyhq.com")

    @classmethod
    def extract_details(cls, soup: BeautifulSoup, url: str, page_text: str = "") -> Dict[str, Any]:
        text = page_text or soup.get_text(separator=" ", strip=True)

        # 1. Job Title
        title_el = soup.find("h1")
        title = title_el.get_text(strip=True) if title_el else ""

        # Company identity must come from page content, not an ATS board slug.
        company_el = soup.find(attrs={"data-testid": re.compile(r"company", re.I)})
        company = company_el.get_text(strip=True) if company_el else ""

        # 3. Location
        location = "Unspecified"
        meta_items = soup.find_all("div", class_=re.compile(r"ashby-job-posting-brief|metadata"))
        for item in meta_items:
            loc_candidate = item.get_text(strip=True)
            if any(c in loc_candidate for c in ["Remote", "Pakistan", "Dubai", "London", "USA", ","]):
                location = loc_candidate
                break

        # 4. Status
        if "no longer accepting applications" in text.lower() or "position is closed" in text.lower():
            status = "CLOSED"
            apply_url = None
        else:
            form = soup.find("form")
            apply_btn = soup.find("a", href=re.compile(r"apply", re.I)) or soup.find("button")
            applicant_field = form and form.find("input", attrs={"name": re.compile(r"email|first|resume|applicant", re.I)})
            submit_button = form and form.find(["button", "input"], attrs={"type": "submit"})
            if form and (form.find("input", {"type": "file"}) or (applicant_field and submit_button)):
                status = "VERIFIED OPEN"
                apply_url = url
            elif apply_btn and apply_btn.name == "a" and apply_btn.get("href"):
                status = "APPLICATION PAGE AVAILABLE"
                apply_url = urljoin(url, apply_btn["href"])
            elif "/application" in url:
                status = "APPLICATION PAGE AVAILABLE"
                apply_url = url
            else:
                status = "STATUS UNCERTAIN"
                apply_url = None

        return {
            "job_title": title,
            "company": company,
            "location": location,
            "direct_apply_url": apply_url,
            "official_career_url": url,
            "vacancy_status": status,
            "source_domain": "ashbyhq.com",
            "description": text[:800]
        }

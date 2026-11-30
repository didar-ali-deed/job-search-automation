"""Greenhouse (boards.greenhouse.io / job-boards.greenhouse.io) Vacancy Extractor."""
import re
from typing import Dict, Any
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
from app.sources.base import BaseSourceExtractor

class GreenhouseExtractor(BaseSourceExtractor):
    """Handles parsing official vacancies hosted on Greenhouse."""

    @classmethod
    def can_handle(cls, url: str) -> bool:
        domain = cls.extract_domain(url)
        return "greenhouse.io" in domain

    @classmethod
    def extract_details(cls, soup: BeautifulSoup, url: str, page_text: str = "") -> Dict[str, Any]:
        text = page_text or soup.get_text(separator=" ", strip=True)

        # 1. Job Title
        title_el = soup.find("h1", class_="app-title") or soup.find("h1")
        title = title_el.get_text(strip=True) if title_el else ""

        # 2. Company name from company link or URL
        company = ""
        comp_el = soup.find("span", class_="company-name") or soup.find("div", class_="company")
        if comp_el:
            company = comp_el.get_text(strip=True).replace("at ", "").strip()
        
        if not company:
            # Extract from URL path: e.g. boards.greenhouse.io/company_name/jobs/...
            match = re.search(r"greenhouse\.io/(?:embed/job_board\?for=)?([^/]+)", url)
            if match:
                company = match.group(1).replace("-", " ").title()

        # 3. Location
        location_el = soup.find("div", class_="location") or soup.find("span", class_="location")
        location = location_el.get_text(strip=True) if location_el else "Unspecified"

        # 4. Status and Direct Application Form
        # Check if closed
        if "this job is no longer available" in text.lower() or "job has expired" in text.lower():
            status = "CLOSED"
            apply_url = None
        else:
            # Greenhouse embeds application form directly or at #app
            form = soup.find("form", id="application_form") or soup.find("form")
            if form:
                status = "VERIFIED OPEN"
                apply_url = f"{url.split('#')[0]}#app"
            else:
                apply_link = soup.find("a", href=re.compile(r"apply", re.I))
                if apply_link:
                    status = "APPLICATION PAGE AVAILABLE"
                    apply_url = urljoin(url, apply_link["href"])
                else:
                    status = "STATUS UNCERTAIN"
                    apply_url = url

        return {
            "job_title": title,
            "company": company,
            "location": location,
            "direct_apply_url": apply_url,
            "official_career_url": url,
            "vacancy_status": status,
            "source_domain": "greenhouse.io",
            "description": text[:800]
        }

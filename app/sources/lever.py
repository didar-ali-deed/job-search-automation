"""Lever (jobs.lever.co) Vacancy Extractor."""
import re
from typing import Dict, Any
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
from app.sources.base import BaseSourceExtractor

class LeverExtractor(BaseSourceExtractor):
    """Handles parsing official vacancies hosted on Lever."""

    @classmethod
    def can_handle(cls, url: str) -> bool:
        domain = cls.extract_domain(url)
        return domain == "lever.co" or domain.endswith(".lever.co")

    @classmethod
    def extract_details(cls, soup: BeautifulSoup, url: str, page_text: str = "") -> Dict[str, Any]:
        text = page_text or soup.get_text(separator=" ", strip=True)

        # 1. Job Title
        title_el = soup.find("h2") or soup.find("h1")
        title = title_el.get_text(strip=True) if title_el else ""

        # 2. Company from header logo or URL
        company = ""
        comp_img = soup.find("div", class_="main-header-logo")
        if comp_img and comp_img.find("img") and comp_img.find("img").get("alt"):
            company = comp_img.find("img")["alt"].replace("logo", "").strip()
        

        # 3. Location and Work Mode
        loc_el = soup.find("div", class_="location") or soup.find("span", class_="sort-by-location")
        location = loc_el.get_text(strip=True) if loc_el else "Unspecified"

        workplace_type = soup.find("div", class_="workplace-type")
        work_mode_str = workplace_type.get_text(strip=True) if workplace_type else ""

        # 4. Status and Direct Apply URL
        # Check closed keywords
        if "this position is closed" in text.lower() or "job posting is no longer active" in text.lower():
            status = "CLOSED"
            apply_url = None
        else:
            # Lever job URLs usually have /apply
            apply_btn = soup.find("a", class_="postings-btn") or soup.find("a", href=re.compile(r"/apply"))
            
            form = soup.find("form", id="application-form")
            applicant_form = form and (
                form.find("input", {"type": "file"})
                or form.find("input", attrs={"name": re.compile(r"email|first|resume", re.I)})
            )
            if applicant_form:
                status = "VERIFIED OPEN"
                apply_url = url
            elif apply_btn and apply_btn.get("href"):
                status = "APPLICATION PAGE AVAILABLE"
                apply_url = urljoin(url, apply_btn["href"])
            elif "/apply" in url:
                status = "APPLICATION PAGE AVAILABLE"
                apply_url = url
            else:
                apply_url = None
                status = "STATUS UNCERTAIN"

        return {
            "job_title": title,
            "company": company,
            "location": location,
            "work_mode": work_mode_str or "Onsite",
            "direct_apply_url": apply_url,
            "official_career_url": url,
            "vacancy_status": status,
            "source_domain": "jobs.lever.co",
            "description": text[:800]
        }

"""Workday, SmartRecruiters, and Generic Direct Company Career Page Extractor."""
import re
from typing import Dict, Any, List
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
from app.sources.base import BaseSourceExtractor
from app.browser.page_extractor import PageExtractor

class CareerPagesExtractor(BaseSourceExtractor):
    """Fallback extractor for company-hosted career pages and other ATSs (Workday, SmartRecruiters, SAP)."""
    priority = 0

    @classmethod
    def can_handle(cls, url: str) -> bool:
        return True  # Catch-all

    @classmethod
    def extract_details(cls, soup: BeautifulSoup, url: str, page_text: str = "") -> Dict[str, Any]:
        text = page_text or soup.get_text(separator=" ", strip=True)
        domain = cls.extract_domain(url)
        structured = PageExtractor.extract_structured_job_posting(soup)

        # 1. Job title and company extraction
        title_company = PageExtractor.extract_title_and_company(soup)
        job_title = structured.get("job_title") or title_company["job_title"] or ""
        company = structured.get("company") or title_company["company"] or ""

        # 2. Location
        location = structured.get("location") or "Unspecified"
        # Search for location clues in text or elements
        loc_patterns = [
            r"location[:\s]+([A-Za-z\s,]+)",
            r"(?:based in|located in|office in)\s+([A-Za-z\s,]+)",
        ]
        for pat in (loc_patterns if location == "Unspecified" else ()):
            m = re.search(pat, text, re.I)
            if m:
                cand = m.group(1).strip()[:40]
                if cand and not any(bad in cand.lower() for bad in ["apply", "cookie", "privacy"]):
                    location = cand
                    break

        # 3. Vacancy status and apply links
        status_info = PageExtractor.check_vacancy_status(soup, page_text=text)
        status = status_info["status"]

        apply_links = PageExtractor.extract_apply_links(soup, base_url=url)
        direct_apply = apply_links[0] if apply_links else None

        return {
            "job_title": job_title,
            "company": company,
            "location": location,
            "direct_apply_url": direct_apply,
            "official_career_url": url,
            "vacancy_status": status,
            "source_domain": domain,
            "description": text[:800],
            "verification_notes": status_info["reason"],
            **{key: value for key, value in structured.items() if value is not None},
        }

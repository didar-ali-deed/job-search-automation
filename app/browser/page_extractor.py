"""HTML page extractor using BeautifulSoup4 for clean, high-speed DOM parsing."""
import re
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
        form = soup.find("form")
        has_file_input = bool(soup.find("input", {"type": "file"}))
        has_submit_btn = False
        for btn in soup.find_all(["button", "input"]):
            val = (btn.get("value") or btn.get_text() or "").strip().lower()
            if any(k in val for k in ["apply", "submit"]):
                has_submit_btn = True
                break

        if has_file_input or (form and has_submit_btn):
            return {
                "status": "VERIFIED OPEN",
                "reason": "Active direct application form with submission elements detected"
            }

        # Check for presence of prominent apply links
        apply_links = cls.extract_apply_links(soup, base_url="")
        if apply_links:
            return {
                "status": "APPLICATION PAGE AVAILABLE",
                "reason": f"Found direct application trigger link: {apply_links[0]}"
            }

        # Check for general open application indicators
        matches = [kw for kw in cls.OPEN_INDICATORS if kw in text]
        if len(matches) >= 2:
            return {
                "status": "VERIFIED OPEN",
                "reason": f"Job posting contains active application triggers: {', '.join(matches[:3])}"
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

"""Verification service to verify availability, status, and direct application links."""
import logging
from datetime import datetime
from typing import Any, Dict
import httpx
from bs4 import BeautifulSoup
from app.browser.browser_manager import BrowserManager
from app.browser.page_extractor import PageExtractor
from app.sources.registry import get_source_extractor
from app.services.http_client import (
    HOST_POLICY,
    RobotsDeniedError,
    RobotsUnavailableError,
    UnsafeUrlError,
    _validate_public_http_url,
    get_with_retries,
)

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

class VerificationService:
    """Verifies live vacancies, inspects application forms, and validates URLs."""

    def __init__(self):
        self.client = httpx.AsyncClient(headers=HEADERS, timeout=12.0, follow_redirects=True)

    async def close(self):
        await self.client.aclose()

    async def verify_url(self, target_url: str) -> Dict[str, Any]:
        """Performs deep verification of a vacancy URL.
        1. Fast HTTP request inspection.
        2. If dynamic or blocked, falls back to Playwright Chromium rendering.
        3. Detects if vacancy is VERIFIED OPEN, APPLICATION PAGE AVAILABLE, STATUS UNCERTAIN, or CLOSED/EXPIRED.
        """
        html_content = ""
        final_url = target_url
        http_status = None

        try:
            _validate_public_http_url(target_url)
            resp = await get_with_retries(self.client, target_url)
            http_status = resp.status_code
            final_url = str(resp.url)
            if resp.status_code == 200:
                html_content = resp.text
            elif resp.status_code in (404, 410):
                return {
                    "vacancy_status": "EXPIRED",
                    "http_status": resp.status_code,
                    "final_url": final_url,
                    "direct_apply_url": None,
                    "verification_notes": f"Vacancy link returned HTTP {resp.status_code} (Not Found / Gone)",
                    "verified_at": datetime.utcnow()
                }
        except (RobotsDeniedError, RobotsUnavailableError, UnsafeUrlError) as e:
            return {
                "vacancy_status": "STATUS UNCERTAIN",
                "http_status": None,
                "final_url": final_url,
                "direct_apply_url": None,
                "verification_notes": str(e),
                "verified_at": datetime.utcnow(),
            }
        except Exception as e:
            logger.info(f"Fast HTTP check failed for {target_url}: {e}. Retrying via Headless Chromium...")

        # If empty or anti-bot challenge suspected, render with Playwright
        if not html_content or len(html_content) < 500 or "javascript" in html_content[:200].lower():
            try:
                await HOST_POLICY.wait(self.client, final_url)
                browser_mgr = await BrowserManager.get_instance()
                html_content = await browser_mgr.fetch_page_content(final_url)
                http_status = 200
            except Exception as be:
                logger.warning(f"Browser verification failed for {final_url}: {be}")
                return {
                    "vacancy_status": "STATUS UNCERTAIN",
                    "http_status": http_status,
                    "final_url": final_url,
                    "direct_apply_url": None,
                    "verification_notes": f"Unable to fetch page: {be}",
                    "verified_at": datetime.utcnow()
                }

        soup = BeautifulSoup(html_content, "html.parser")
        page_text = soup.get_text(separator=" ", strip=True)

        # Match specific source extractor
        extractor = get_source_extractor(final_url)

        details = extractor.extract_details(soup, final_url, page_text=page_text)
        structured_details = PageExtractor.extract_structured_job_posting(soup)
        for key, value in structured_details.items():
            if value is not None and not details.get(key):
                details[key] = value

        status = details.get("vacancy_status", "STATUS UNCERTAIN")
        apply_url = details.get("direct_apply_url")
        notes = details.get("verification_notes") or f"Inspected with {extractor.__name__}: {status}"
        if apply_url and apply_url != final_url:
            try:
                apply_response = await get_with_retries(self.client, apply_url)
                if apply_response.status_code >= 400:
                    apply_url = None
                    status = "STATUS UNCERTAIN"
                    notes = f"Application link returned HTTP {apply_response.status_code}"
            except Exception as exc:
                apply_url = None
                status = "STATUS UNCERTAIN"
                notes = f"Application link could not be verified: {exc}"

        return {
            "vacancy_status": status,
            "http_status": http_status,
            "final_url": final_url,
            "direct_apply_url": apply_url,
            "verification_notes": notes,
            "verified_at": datetime.utcnow(),
            "extracted_details": details
        }

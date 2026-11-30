"""Free, zero-cost search engine interfaces with multi-engine fallback and anti-bot resilience.
Queries DuckDuckGo, Bing, and Google without paid APIs.
"""
import asyncio
import logging
import random
import re
from typing import List, Dict, Any, Optional
from urllib.parse import quote_plus, unquote, urlparse
import httpx
from bs4 import BeautifulSoup
from app.browser.browser_manager import BrowserManager
from app.config import REQUEST_DELAY_MIN, REQUEST_DELAY_MAX

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "DNT": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}


class SearchEngineManager:
    """Manages discovery across DuckDuckGo, Bing, and Google with graceful fallback."""

    def __init__(self):
        self.client = httpx.AsyncClient(headers=HEADERS, timeout=15.0, follow_redirects=True)

    async def close(self):
        await self.client.aclose()

    async def search(self, query: str, max_results: int = 15) -> List[Dict[str, str]]:
        """Executes a search using fallback chain: DuckDuckGo -> Bing -> Google."""
        results: List[Dict[str, str]] = []
        delay = random.uniform(REQUEST_DELAY_MIN, REQUEST_DELAY_MAX)
        await asyncio.sleep(delay)

        # 1. Try DuckDuckGo HTML / Lite (zero-cost, reliable)
        try:
            results = await self._search_duckduckgo(query, max_results)
            if results:
                logger.info(f"DuckDuckGo returned {len(results)} results for query: '{query}'")
                return results
        except Exception as e:
            logger.warning(f"DuckDuckGo search failed for query '{query}': {e}. Falling back to Bing.")

        # 2. Try Bing
        try:
            results = await self._search_bing(query, max_results)
            if results:
                logger.info(f"Bing returned {len(results)} results for query: '{query}'")
                return results
        except Exception as e:
            logger.warning(f"Bing search failed for query '{query}': {e}. Falling back to Google.")

        # 3. Try Google via Headless Chromium
        try:
            results = await self._search_google_browser(query, max_results)
            if results:
                logger.info(f"Google Browser returned {len(results)} results for query: '{query}'")
                return results
        except Exception as e:
            logger.warning(f"Google search fallback failed for query '{query}': {e}.")

        return results

    async def _search_duckduckgo(self, query: str, max_results: int) -> List[Dict[str, str]]:
        """Queries DuckDuckGo HTML endpoint."""
        url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
        resp = await self.client.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"DuckDuckGo returned HTTP {resp.status_code}")

        soup = BeautifulSoup(resp.text, "html.parser")
        results = []
        for result_div in soup.find_all("div", class_="result"):
            a_tag = result_div.find("a", class_="result__url") or result_div.find("a", class_="result__a")
            snippet_tag = result_div.find("a", class_="result__snippet")

            if not a_tag or not a_tag.get("href"):
                continue

            raw_href = a_tag["href"]
            actual_url = self._clean_duckduckgo_url(raw_href)
            if not actual_url or not actual_url.startswith("http"):
                continue

            title = a_tag.get_text(strip=True)
            snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""

            results.append({
                "title": title,
                "url": actual_url,
                "snippet": snippet,
                "source_engine": "DuckDuckGo"
            })
            if len(results) >= max_results:
                break

        return results

    @staticmethod
    def _clean_duckduckgo_url(raw_url: str) -> str:
        """Extracts destination URL from DuckDuckGo redirect link."""
        if "uddg=" in raw_url:
            match = re.search(r"uddg=([^&]+)", raw_url)
            if match:
                return unquote(match.group(1))
        return raw_url

    async def _search_bing(self, query: str, max_results: int) -> List[Dict[str, str]]:
        """Queries Bing Search via HTTP."""
        url = f"https://www.bing.com/search?q={quote_plus(query)}&setlang=en"
        resp = await self.client.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"Bing returned HTTP {resp.status_code}")

        soup = BeautifulSoup(resp.text, "html.parser")
        results = []
        for li in soup.find_all("li", class_="b_algo"):
            h2 = li.find("h2")
            if not h2:
                continue
            a_tag = h2.find("a")
            if not a_tag or not a_tag.get("href"):
                continue

            actual_url = a_tag["href"]
            title = a_tag.get_text(strip=True)
            caption = li.find("div", class_="b_caption")
            snippet = caption.get_text(strip=True) if caption else ""

            results.append({
                "title": title,
                "url": actual_url,
                "snippet": snippet,
                "source_engine": "Bing"
            })
            if len(results) >= max_results:
                break

        return results

    async def _search_google_browser(self, query: str, max_results: int) -> List[Dict[str, str]]:
        """Queries Google using Playwright Chromium with human-like interactions."""
        browser_mgr = await BrowserManager.get_instance()
        page = await browser_mgr.new_page()
        try:
            url = f"https://www.google.com/search?q={quote_plus(query)}&hl=en"
            await page.goto(url, wait_until="domcontentloaded")
            await asyncio.sleep(1.5)

            content = await page.content()
            soup = BeautifulSoup(content, "html.parser")

            results = []
            # Google standard search result containers
            for g in soup.find_all("div", class_="tF2Cxc"):
                a_tag = g.find("a")
                h3 = g.find("h3")
                if a_tag and a_tag.get("href") and h3:
                    href = a_tag["href"]
                    if href.startswith("http"):
                        snippet_div = g.find("div", class_="VwiC3b")
                        snippet = snippet_div.get_text(strip=True) if snippet_div else ""
                        results.append({
                            "title": h3.get_text(strip=True),
                            "url": href,
                            "snippet": snippet,
                            "source_engine": "Google"
                        })
                        if len(results) >= max_results:
                            break

            return results
        finally:
            try:
                context = page.context
                await page.close()
                await context.close()
            except Exception:
                pass

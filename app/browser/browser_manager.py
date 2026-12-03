"""Browser management module using Playwright.
Provides lightweight Chromium instances, isolated contexts, stealth headers, and graceful fallbacks.
"""
import asyncio
import logging
from typing import Optional
from urllib.parse import urlparse
from playwright.async_api import async_playwright, Browser, BrowserContext, Page, Playwright
from app.config import BROWSER_HEADLESS, BROWSER_TIMEOUT_MS
from app.services.http_client import _validate_public_http_url

logger = logging.getLogger(__name__)


class BrowserManager:
    """Manages the lifecycle of Playwright Chromium browser."""
    _instance: Optional["BrowserManager"] = None
    _playwright: Optional[Playwright] = None
    _browser: Optional[Browser] = None
    _lock = asyncio.Lock()

    @classmethod
    async def get_instance(cls) -> "BrowserManager":
        if cls._instance is None:
            async with cls._lock:
                if cls._instance is None:
                    cls._instance = BrowserManager()
        return cls._instance

    async def get_browser(self) -> Browser:
        """Launches or returns the shared Chromium instance."""
        async with self._lock:
            if self._browser is None or not self._browser.is_connected():
                if self._playwright is None:
                    self._playwright = await async_playwright().start()
                self._browser = await self._playwright.chromium.launch(
                    headless=BROWSER_HEADLESS,
                    args=[
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-dev-shm-usage",
                        "--disable-accelerated-2d-canvas",
                        "--no-first-run",
                        "--no-zygote",
                        "--disable-gpu",
                    ],
                )
                logger.info("Playwright Chromium browser launched successfully.")
            return self._browser

    async def new_page(self) -> Page:
        """Creates a new page with standard desktop user agent and headers."""
        browser = await self.get_browser()
        context: BrowserContext = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            locale="en-US",
            timezone_id="Asia/Karachi",
        )
        page = await context.new_page()
        async def guard_private_network(route) -> None:
            request_url = route.request.url
            if urlparse(request_url).scheme not in {"http", "https"}:
                await route.continue_()
                return
            try:
                _validate_public_http_url(request_url)
            except ValueError:
                logger.warning("Blocked browser request to unsafe URL: %s", request_url)
                await route.abort()
                return
            await route.continue_()

        await page.route("**/*", guard_private_network)
        page.set_default_timeout(BROWSER_TIMEOUT_MS)
        return page

    async def fetch_page_content(self, url: str, wait_selector: Optional[str] = None) -> str:
        """Renders page via Chromium and returns rendered HTML."""
        page: Optional[Page] = None
        try:
            _validate_public_http_url(url)
            page = await self.new_page()
            # Wait until DOM content is loaded
            await page.goto(url, wait_until="domcontentloaded", timeout=BROWSER_TIMEOUT_MS)
            if wait_selector:
                try:
                    await page.wait_for_selector(wait_selector, timeout=5000)
                except Exception:
                    pass
            # Short wait for any micro-tasks/hydration
            await asyncio.sleep(1.0)
            return await page.content()
        except Exception as e:
            logger.warning(f"Error fetching page {url} via browser: {e}")
            raise
        finally:
            if page:
                try:
                    context = page.context
                    await page.close()
                    await context.close()
                except Exception:
                    pass

    async def close(self):
        """Shutdown browser and playwright."""
        async with self._lock:
            if self._browser:
                try:
                    await self._browser.close()
                except Exception:
                    pass
                self._browser = None
            if self._playwright:
                try:
                    await self._playwright.stop()
                except Exception:
                    pass
                self._playwright = None
            logger.info("Playwright Chromium browser closed.")

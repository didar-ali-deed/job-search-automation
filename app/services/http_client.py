"""Shared bounded retry behavior for transient HTTP failures."""
import asyncio
import ipaddress
from time import monotonic
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from app.config import HOST_REQUEST_DELAY


class RobotsDeniedError(RuntimeError):
    """Raised when robots.txt disallows the requested URL."""


class RobotsUnavailableError(RuntimeError):
    """Raised when robots.txt cannot be checked safely."""


class UnsafeUrlError(ValueError):
    """Raised when a discovered or redirected link is not a safe public HTTP URL."""


def _validate_public_http_url(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
        raise UnsafeUrlError(f"Unsafe URL scheme or authority: {url}")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise UnsafeUrlError(f"Local host URLs are not allowed: {url}")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise UnsafeUrlError(f"Non-public IP URLs are not allowed: {url}")


class HostPolicy:
    """Cache robots rules and serialize requests with a per-host minimum delay."""

    def __init__(self, minimum_delay: float = HOST_REQUEST_DELAY) -> None:
        self.minimum_delay = minimum_delay
        self._robots: dict[str, tuple[RobotFileParser, float]] = {}
        self._last_request: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def wait(self, client: httpx.AsyncClient, url: str) -> None:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        lock = self._locks.setdefault(origin, asyncio.Lock())
        async with lock:
            cached = self._robots.get(origin)
            if cached is None or monotonic() - cached[1] > 86_400:
                parser = await self._load_robots(client, origin)
                self._robots[origin] = (parser, monotonic())
            else:
                parser = cached[0]
            if not parser.can_fetch("*", url):
                raise RobotsDeniedError(f"robots.txt disallows {url}")

            elapsed = monotonic() - self._last_request.get(origin, 0.0)
            delay = self.minimum_delay - elapsed
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_request[origin] = monotonic()

    async def _load_robots(self, client: httpx.AsyncClient, origin: str) -> RobotFileParser:
        robots_url = f"{origin}/robots.txt"
        try:
            response = await client.get(robots_url)
        except httpx.HTTPError as exc:
            raise RobotsUnavailableError(f"Could not check {robots_url}: {exc}") from exc

        parser = RobotFileParser(robots_url)
        if response.status_code in (404, 410):
            parser.parse(["User-agent: *", "Allow: /"])
        elif response.status_code == 200:
            parser.parse(response.text.splitlines())
        else:
            parser.parse(["User-agent: *", "Disallow: /"])
        return parser


HOST_POLICY = HostPolicy()


async def get_with_retries(client: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
    """Retry transient GET failures with capped exponential backoff."""
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            current_url = url
            for redirect_count in range(6):
                _validate_public_http_url(current_url)
                await HOST_POLICY.wait(client, current_url)
                response = await client.get(current_url, follow_redirects=False, **kwargs)
                if response.status_code not in (301, 302, 303, 307, 308):
                    break
                redirect_to = response.headers.get("Location")
                if not redirect_to:
                    break
                if redirect_count == 5:
                    raise httpx.TooManyRedirects("Too many redirects", request=response.request)
                current_url = urljoin(str(response.url), redirect_to)
            if response.status_code != 429 and response.status_code < 500:
                return response
            last_error = httpx.HTTPStatusError(
                f"Transient HTTP {response.status_code}", request=response.request, response=response
            )
            if attempt == 2:
                return response
            retry_after = response.headers.get("Retry-After")
            try:
                delay = min(10.0, float(retry_after)) if retry_after else 0.5 * (2 ** attempt)
            except ValueError:
                delay = 0.5 * (2 ** attempt)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_error = exc
            if attempt == 2:
                raise
            delay = 0.5 * (2 ** attempt)
        await asyncio.sleep(delay)
    if last_error:
        raise last_error
    raise RuntimeError("HTTP retry loop ended unexpectedly")

"""Shared bounded retry behavior for transient HTTP failures."""
import asyncio
from typing import Any

import httpx


async def get_with_retries(client: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
    """Retry transient GET failures with capped exponential backoff."""
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = await client.get(url, **kwargs)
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

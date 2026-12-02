"""HTTP retries use fakes and never reach the network."""
import asyncio

import httpx

from app.services.http_client import get_with_retries


class FakeClient:
    def __init__(self):
        self.calls = 0

    async def get(self, url, **kwargs):
        self.calls += 1
        request = httpx.Request("GET", url)
        status = 503 if self.calls == 1 else 200
        return httpx.Response(status, request=request)


def test_get_retries_transient_status_then_returns_success(monkeypatch):
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    monkeypatch.setattr("app.services.http_client.asyncio.sleep", fake_sleep)
    async def allow_request(client, url):
        return None

    monkeypatch.setattr("app.services.http_client.HOST_POLICY.wait", allow_request)
    client = FakeClient()
    response = asyncio.run(get_with_retries(client, "https://example.test/jobs"))

    assert response.status_code == 200
    assert client.calls == 2
    assert delays == [0.5]

"""HTTP retries use fakes and never reach the network."""
import asyncio

import httpx

from app.services.http_client import UnsafeUrlError, get_with_retries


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


def test_redirects_recheck_policy_for_each_public_host(monkeypatch):
    checked = []

    async def allow_request(client, url):
        checked.append(url)

    monkeypatch.setattr("app.services.http_client.HOST_POLICY.wait", allow_request)

    class RedirectClient:
        def __init__(self):
            self.calls = 0

        async def get(self, url, **kwargs):
            self.calls += 1
            request = httpx.Request("GET", url)
            if self.calls == 1:
                return httpx.Response(302, headers={"Location": "https://jobs.example.test/open"}, request=request)
            return httpx.Response(200, request=request)

    response = asyncio.run(get_with_retries(RedirectClient(), "https://example.test/start"))
    assert response.status_code == 200
    assert checked == ["https://example.test/start", "https://jobs.example.test/open"]


def test_private_and_local_urls_are_rejected_before_request():
    class NeverCalledClient:
        async def get(self, *args, **kwargs):
            raise AssertionError("unsafe URL must be rejected before HTTP request")

    for url in ("http://127.0.0.1/admin", "https://localhost/private", "file:///etc/passwd"):
        try:
            asyncio.run(get_with_retries(NeverCalledClient(), url))
        except UnsafeUrlError:
            pass
        else:
            raise AssertionError(f"Expected unsafe URL rejection for {url}")

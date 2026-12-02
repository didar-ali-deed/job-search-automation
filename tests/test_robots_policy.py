"""Robots decisions are tested with a fake HTTP client."""
import asyncio

import httpx
import pytest

from app.services.http_client import HostPolicy, RobotsDeniedError


class FakeRobotsClient:
    async def get(self, url):
        request = httpx.Request("GET", url)
        if url.endswith("robots.txt"):
            return httpx.Response(200, text="User-agent: *\nDisallow: /private", request=request)
        return httpx.Response(200, request=request)


def test_robots_policy_allows_public_and_blocks_disallowed_paths():
    policy = HostPolicy(minimum_delay=0)
    client = FakeRobotsClient()

    asyncio.run(policy.wait(client, "https://jobs.example.test/open/role"))
    with pytest.raises(RobotsDeniedError):
        asyncio.run(policy.wait(client, "https://jobs.example.test/private/role"))

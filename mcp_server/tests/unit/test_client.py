import asyncio

import httpx
import pytest

from fake_foundry import GEN_ID, REPO_ID
from foundry_mcp.client import ProductClient
from foundry_mcp.errors import ToolFailure

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def client_for(fake):
    return ProductClient("http://foundry.test", transport=fake.transport())


async def test_get_only_one_origin_no_extra_headers_from_callers(fake):
    c = client_for(fake)
    body = await c.get(REPO_ID, "readiness")
    assert body["repo_id"] == REPO_ID
    assert fake.paths_requested() == [("GET", f"/v1/product/repos/{REPO_ID}/readiness")]


async def test_redirect_is_not_followed_and_is_invalid_upstream(fake):
    fake.overrides["readiness"] = httpx.Response(
        302, headers={"location": "http://evil.test/"}
    )
    c = client_for(fake)
    with pytest.raises(ToolFailure) as exc:
        await c.get(REPO_ID, "readiness")
    assert exc.value.payload["code"] == "invalid_upstream"
    assert len(fake.requests) == 1


async def test_no_retry_on_server_error(fake):
    fake.overrides["readiness"] = httpx.Response(
        503, json={"error": {"code": "unavailable", "message": "m", "details": {}}}
    )
    c = client_for(fake)
    with pytest.raises(ToolFailure) as exc:
        await c.get(REPO_ID, "readiness")
    assert exc.value.payload["upstream_code"] == "unavailable"
    assert len(fake.requests) == 1


async def test_non_json_body_is_invalid_upstream(fake):
    fake.overrides["readiness"] = httpx.Response(200, content=b"<html>")
    with pytest.raises(ToolFailure) as exc:
        await client_for(fake).get(REPO_ID, "readiness")
    assert exc.value.payload["code"] == "invalid_upstream"


async def test_oversized_body_refused(fake):
    fake.overrides["readiness"] = httpx.Response(200, content=b" " * (3 * 1024 * 1024))
    with pytest.raises(ToolFailure) as exc:
        await client_for(fake).get(REPO_ID, "readiness")
    assert exc.value.payload["code"] == "invalid_upstream"


async def test_validation_error_is_invalid_request(fake):
    fake.overrides["readiness"] = httpx.Response(422, json={"detail": []})
    with pytest.raises(ToolFailure) as exc:
        await client_for(fake).get(REPO_ID, "readiness")
    assert exc.value.payload["code"] == "invalid_request"


async def test_timeout_and_transport_errors_are_reported_as_such(fake):
    def boom_timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    def boom_conn(request):
        raise httpx.ConnectError("down", request=request)

    fake.overrides["readiness"] = boom_timeout
    with pytest.raises(ToolFailure) as exc:
        await client_for(fake).get(REPO_ID, "readiness")
    assert exc.value.payload["code"] == "timeout"
    fake.overrides["readiness"] = boom_conn
    with pytest.raises(ToolFailure) as exc:
        await client_for(fake).get(REPO_ID, "readiness")
    assert exc.value.payload["code"] == "transport_error"
    assert len(fake.requests) == 2


async def test_cancellation_ends_the_request_without_retry():
    started = asyncio.Event()

    async def slow(request):
        started.set()
        await asyncio.sleep(30)
        return httpx.Response(200, json={})

    c = ProductClient("http://foundry.test", transport=httpx.MockTransport(slow))
    task = asyncio.ensure_future(c.get(REPO_ID, "readiness"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_none_params_are_not_sent(fake):
    await client_for(fake).get(
        REPO_ID, "files", {"generation_id": GEN_ID, "cursor": None}
    )
    assert "cursor" not in fake.requests[0].query

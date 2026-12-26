"""The product API client (spec 027 FR-017, FR-027).

One fixed origin; GET only; redirects are never followed; no caller-supplied URL,
header or origin; a time limit per request; no retry. Cancellation of the awaiting
task ends the request. The body is read with a size cap.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from .errors import ToolFailure, build_failure, from_product_error

PRODUCT_PREFIX = "/v1/product/repos"
DEFAULT_TIMEOUT_SECONDS = 20.0
MAX_BODY_BYTES = 2 * 1024 * 1024


class ProductClient:
    def __init__(
        self,
        origin: str,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=origin,
            timeout=httpx.Timeout(timeout),
            follow_redirects=False,
            transport=transport,
            headers={"Accept": "application/json", "User-Agent": "foundry-mcp"},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get(
        self, repo_id: str, route: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """GET one product route; return the parsed object or raise ToolFailure."""
        return await self._get(f"{PRODUCT_PREFIX}/{repo_id}/{route}", params)

    async def list_repositories(self) -> dict[str, Any]:
        """The repository list. For the command line only (spec 031 FR-070): no
        tool may call it, or it would name unapproved repositories (FR-040)."""
        return await self._get(PRODUCT_PREFIX, None)

    async def _get(
        self, url: str, params: dict[str, Any] | None
    ) -> dict[str, Any]:
        query = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            async with self._http.stream("GET", url, params=query) as response:
                status = response.status_code
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_BODY_BYTES:
                        raise ToolFailure(build_failure("invalid_upstream"))
                    chunks.append(chunk)
        except httpx.TimeoutException:
            raise ToolFailure(build_failure("timeout")) from None
        except httpx.HTTPError:
            raise ToolFailure(build_failure("transport_error")) from None
        try:
            body = json.loads(b"".join(chunks))
        except ValueError:
            raise ToolFailure(build_failure("invalid_upstream")) from None
        if status == 200:
            if not isinstance(body, dict):
                raise ToolFailure(build_failure("invalid_upstream"))
            return body
        if 300 <= status < 400:
            raise ToolFailure(build_failure("invalid_upstream"))
        if status == 422:
            raise ToolFailure(build_failure("invalid_request"))
        raise ToolFailure(from_product_error(status, body))

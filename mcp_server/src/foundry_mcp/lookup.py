"""What the command line reads from the product API to resolve a name and to
describe what would be approved (spec 031 FR-070). ``GET`` only, and never used
by a tool.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import StrictInt, StrictStr

from .client import ProductClient
from .errors import ToolFailure
from .models import Orient, Readiness, _Model, parse

ClientFactory = Callable[[str], ProductClient]


class LookupFailed(Exception):
    """Foundry could not be asked, or did not answer usefully."""


class Repository(_Model):
    repo_id: StrictStr
    name: StrictStr
    display_name: StrictStr | None = None
    branch: StrictStr | None = None
    ingested_at: StrictStr | None = None
    file_count: StrictInt


class RepositoryList(_Model):
    repos: list[Repository]


@dataclass(frozen=True)
class Facts:
    generation_id: str
    commit_sha: str | None
    ingested_at: str | None
    files_not_stored: int | None  # None: not reported


def _run[T](
    factory: ClientFactory,
    origin: str,
    call: Callable[[ProductClient], Awaitable[T]],
) -> T:
    async def with_client() -> T:
        client = factory(origin)
        try:
            return await call(client)
        finally:
            await client.aclose()

    try:
        return asyncio.run(with_client())
    except ToolFailure as failure:
        raise LookupFailed(failure.payload["message"]) from None


def repositories(factory: ClientFactory, origin: str) -> list[Repository]:
    async def call(client: ProductClient) -> list[Repository]:
        return parse(RepositoryList, await client.list_repositories()).repos

    return _run(factory, origin, call)


def ready(factory: ClientFactory, origin: str, repo_id: str) -> Readiness:
    """The repository's ready generation now."""

    async def call(client: ProductClient) -> Readiness:
        return parse(Readiness, await client.get(repo_id, "readiness"))

    answer = _run(factory, origin, call)
    if answer.repo_id != repo_id:
        raise LookupFailed("Foundry answered for another repository.")
    return answer


def facts(factory: ClientFactory, origin: str, repo_id: str) -> Facts:
    answer = ready(factory, origin, repo_id)

    async def call(client: ProductClient) -> Orient:
        query = {"generation_id": answer.generation_id}
        return parse(Orient, await client.get(repo_id, "orient", query))

    try:
        gaps = _run(factory, origin, call).gaps
        missing = sum(1 for gap in gaps if gap.category == "file_not_stored")
    except LookupFailed:
        missing = None
    return Facts(answer.generation_id, answer.commit_sha, answer.ingested_at, missing)

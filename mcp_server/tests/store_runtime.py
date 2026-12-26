"""A store-mode server over a fake Foundry, for integration tests."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from mcp import Client
from mcp.types import Implementation
from store_helpers import REPO_B, store_data, store_entry, write_data

from fake_foundry import GEN_ID, REPO_ID, FakeFoundry
from foundry_mcp.client import ProductClient
from foundry_mcp.server import build_store_server

REPO_C = "55555555-5555-4555-8555-555555555555"
GEN_B = "66666666-6666-4666-8666-666666666666"
GEN_C = "77777777-7777-4777-8777-777777777777"
GET = "httpx/_client.py#Client.get"

PINS = {
    "a": {"repo_id": REPO_ID, "generation_id": GEN_ID},
    "b": {"repo_id": REPO_B, "generation_id": GEN_B},
    "c": {"repo_id": REPO_C, "generation_id": GEN_C},
}

EVIDENCE_TOOLS = (
    "orient_repository",
    "find_files",
    "list_declarations",
    "read_source",
    "find_symbols",
    "get_relationships",
    "trace_symbol",
)
ALL_TOOLS = ("open_repository", "list_approved_repositories", *EVIDENCE_TOOLS)
STRUCTURE = ["content", "structure"]


def entry(name: str, **over: Any) -> dict[str, Any]:
    """The entry of repository a, b or c, with every capability."""
    fields = {"alias": name, "capabilities": STRUCTURE, **PINS[name]}
    fields.update(over)
    return store_entry(**fields)


def arguments(tool: str, name: str = "a") -> dict[str, Any]:
    """Arguments that succeed for repository ``name`` when it is approved."""
    if tool == "open_repository":
        return {"alias": name}
    if tool == "list_approved_repositories":
        return {}
    extra = {
        "orient_repository": {},
        "find_files": {"glob": "**"},
        "list_declarations": {"path": "httpx/_client.py"},
        "read_source": {"path": "Case.py"},
        "find_symbols": {"query": "Client"},
        "get_relationships": {"canonical_id": GET},
        "trace_symbol": {"canonical_id": GET},
    }[tool]
    return {**PINS[name], **extra}


class Runtime:
    def __init__(self, directory: Path, fake: FakeFoundry) -> None:
        self.path = directory / "approvals.json"
        self.fake = fake
        fake.add_repository(REPO_B, GEN_B)
        fake.add_repository(REPO_C, GEN_C)

    def set(self, *entries: dict[str, Any], **over: Any) -> None:
        write_data(self.path, store_data(*entries, **over))

    def server(self, restriction: frozenset[str] | None = None):
        return build_store_server(
            self.path,
            restriction,
            client_factory=lambda origin: ProductClient(
                origin, transport=self.fake.transport()
            ),
        )

    @asynccontextmanager
    async def session(
        self,
        restriction: frozenset[str] | None = None,
        client_name: str = "claude-code",
        **options: Any,
    ):
        info = Implementation(name=client_name, version="1")
        async with Client(
            self.server(restriction), client_info=info, **options
        ) as client:
            yield client

    def during(self, route: str, change, answer=None) -> None:
        """Make ``change`` while the upstream request is being answered."""

        def handle(request):
            change()
            if answer is not None:
                return answer
            parts = urlsplit(str(request.url))
            query = {k: ",".join(v) for k, v in parse_qs(parts.query).items()}
            return self.fake.answer(route, parts.path, query)

        self.fake.overrides[route] = handle


ROUTES = {
    "open_repository": "readiness",
    "orient_repository": "orient",
    "find_files": "files",
    "list_declarations": "declarations",
    "read_source": "source",
    "find_symbols": "symbols",
    "get_relationships": "relationships",
    "trace_symbol": "trace",
}

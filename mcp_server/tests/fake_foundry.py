"""A fake Foundry product API for tests.

It serves the response shapes of ``frontend/openapi/product.openapi.json`` from a
small synthetic repository, records the method, path and query of every request, and
can be told to misbehave (stale, malformed, slow, redirect). Nothing here talks to a
network: it is an ``httpx.MockTransport`` handler.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

import httpx

REPO_ID = "11111111-1111-4111-8111-111111111111"
GEN_ID = "22222222-2222-4222-8222-222222222222"
NEW_GEN_ID = "33333333-3333-4333-8333-333333333333"
OTHER_REPO_ID = "44444444-4444-4444-8444-444444444444"
COMMIT = "e347fb5e93b91f7cf63a575f595f33db8d90fe20"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """`*` within one component; `**` recursive only as a whole component."""
    parts = pattern.split("/")
    out: list[str] = []
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        if part == "**":
            out.append(r"(?:[^/]+/)*" if not last else r".*")
            continue
        piece = "".join(
            "[^/]*" if c == "*" else ("[^/]" if c == "?" else re.escape(c))
            for c in part.replace("**", "*")
        )
        out.append(piece + ("" if last else "/"))
    return re.compile("^" + "".join(out) + "$")


@dataclass
class FakeFile:
    text: str | None  # None means withheld
    reason: str | None = None
    doc_type: str = "code"


@dataclass
class Recorded:
    method: str
    path: str
    query: dict[str, str]


def default_files() -> dict[str, FakeFile]:
    lines = "".join(f"line {i}\n" for i in range(1, 601))
    return {
        "README.md": FakeFile("# Title\nBody\n", doc_type="doc"),
        "httpx/_client.py": FakeFile("class Client:\n    pass\n"),
        "httpx/_transports/default.py": FakeFile("class T:\n    pass\n"),
        "httpx/_transports/asgi.py": FakeFile("class A:\n    pass\n"),
        "tests/models/test_url.py": FakeFile("def test():\n    pass\n"),
        "docs/index.md": FakeFile("# Index\n", doc_type="doc"),
        "other/index.md": FakeFile("# Other\n", doc_type="doc"),
        "Case.py": FakeFile("x = 1\n"),
        "case.py": FakeFile("y = 2\n"),
        "big/long.py": FakeFile(lines),
        "empty.py": FakeFile(""),
        ".env": FakeFile(None, reason="secret_file_name"),
        "config/token.py": FakeFile(None, reason="credential_detected"),
        "unicode.py": FakeFile('s = "\\u00e9"\nt = "é€😀"\n'),
        "huge_line.py": FakeFile("x = '" + "a" * 30000 + "'\n"),
    }


DECLS: dict[str, list[dict[str, Any]]] = {
    "httpx/_client.py": [
        {
            "ordinal": 0,
            "qualified_name": "Client",
            "kind": "class",
            "owner_ordinal": None,
            "start_line": 1,
            "end_line": 2,
        },
        {
            "ordinal": 1,
            "qualified_name": "Client.get",
            "kind": "method",
            "owner_ordinal": 0,
            "start_line": None,
            "end_line": None,
        },
    ],
}


@dataclass
class FakeFoundry:
    files: dict[str, FakeFile] = field(default_factory=default_files)
    current_generation: str = GEN_ID
    requests: list[Recorded] = field(default_factory=list)
    overrides: dict[str, Any] = field(default_factory=dict)
    stale_style: str = "product"  # or "ingestion"
    sleep: float = 0.0

    # -- helpers -----------------------------------------------------------
    def envelope(self, generation: str = GEN_ID) -> dict[str, Any]:
        return {
            "repo_id": REPO_ID,
            "generation_id": generation,
            "commit_sha": COMMIT,
            "coverage": "complete",
            "limitations": [],
            "schema_version": "1",
        }

    def error(
        self,
        status: int,
        code: str,
        message: str = "upstream words",
        details: dict[str, Any] | None = None,
    ) -> httpx.Response:
        return httpx.Response(
            status,
            json={
                "error": {"code": code, "message": message, "details": details or {}}
            },
        )

    def stale(self, asked: str) -> httpx.Response:
        cur = self.current_generation
        if self.stale_style == "product":
            details = {"current_generation_id": cur, "expected_generation_id": asked}
        else:
            details = {
                "repo_id": REPO_ID,
                "expected_generation_id": asked,
                "generation_id": cur,
                "generation_status": "ready",
            }
        return self.error(409, "stale", f"generation changed to {cur}", details)

    # -- transport -----------------------------------------------------------
    def transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            parts = urlsplit(str(request.url))
            query = {k: v[0] for k, v in parse_qs(parts.query).items()}
            self.requests.append(Recorded(request.method, parts.path, query))
            route = parts.path.rsplit("/", 1)[-1]
            if route in self.overrides:
                value = self.overrides[route]
                if callable(value):
                    return cast(httpx.Response, value(request))
                return cast(httpx.Response, value)
            return self.route(route, parts.path, query)

        return httpx.MockTransport(handler)

    def route(self, route: str, path: str, q: dict[str, str]) -> httpx.Response:
        if f"/v1/product/repos/{REPO_ID}/" not in path:
            return self.error(404, "not_found")
        if route == "readiness":
            return httpx.Response(
                200,
                json={
                    "repo_id": REPO_ID,
                    "generation_id": self.current_generation,
                    "commit_sha": COMMIT,
                    "status": "ready",
                    "ingested_at": None,
                    "is_incremental": False,
                },
            )
        if q.get("generation_id") != self.current_generation:
            return self.stale(q.get("generation_id", ""))
        gen = self.current_generation
        if route == "orient":
            return httpx.Response(
                200,
                json={
                    "repo_id": REPO_ID,
                    "generation_id": gen,
                    "commit_sha": COMMIT,
                    "file_counts": {"code": 9},
                    "languages": {"python": 9},
                    "services": [],
                    "manifests": [],
                    "docs_dirs": [],
                    "test_dirs": [],
                    "gaps": [],
                    "heuristic_fields": ["services"],
                    "envelope": self.envelope(gen),
                },
            )
        if route == "files":
            return self.files_response(q, gen)
        if route == "declarations":
            return self.decls_response(q, gen)
        if route == "source":
            return self.source_response(q, gen)
        return self.error(404, "not_found")

    def files_response(self, q: dict[str, str], gen: str) -> httpx.Response:
        rx = glob_to_regex(q.get("pattern", "**"))
        limit = int(q.get("limit", "50"))
        offset = int(q["cursor"].split(":")[1]) if q.get("cursor") else 0
        matched = sorted(p for p in self.files if rx.match(p))
        page = matched[offset : offset + limit]
        nxt = f"o:{offset + limit}" if offset + limit < len(matched) else None
        items = []
        for p in page:
            f = self.files[p]
            items.append(
                {
                    "path": p,
                    "doc_type": f.doc_type,
                    "canonical_id": f"c:{p}",
                    "document_id": "d-" + sha(p)[:8],
                    "source_status": "available"
                    if f.text is not None
                    else "unavailable",
                    "unavailable_reason": f.reason,
                    "total_lines": None if f.text is None else len(f.text.splitlines()),
                }
            )
        return httpx.Response(
            200,
            json={
                "repo_id": REPO_ID,
                "generation_id": gen,
                "commit_sha": COMMIT,
                "files": items,
                "next_cursor": nxt,
                "envelope": self.envelope(gen),
            },
        )

    def decls_response(self, q: dict[str, str], gen: str) -> httpx.Response:
        path = q["path"]
        if path not in self.files:
            return self.error(404, "not_found")
        occ = DECLS.get(path, [])
        limit = int(q.get("limit", "50"))
        offset = int(q["cursor"].split(":")[1]) if q.get("cursor") else 0
        page = occ[offset : offset + limit]
        nxt = f"o:{offset + limit}" if offset + limit < len(occ) else None
        return httpx.Response(
            200,
            json={
                "repo_id": REPO_ID,
                "generation_id": gen,
                "commit_sha": COMMIT,
                "path": path,
                "occurrences": page,
                "coverage": "complete" if occ else "unavailable",
                "reason": "ok" if occ else "no inventory",
                "reason_code": None,
                "scope": "file",
                "next_cursor": nxt,
                "envelope": self.envelope(gen),
            },
        )

    def source_response(self, q: dict[str, str], gen: str) -> httpx.Response:
        path = q["path"]
        f = self.files.get(path)
        if f is None:
            return self.error(404, "not_found")
        if f.text is None:
            return self.error(404, "unavailable", details={"reason": f.reason})
        lines = f.text.splitlines(keepends=True)
        start, end = int(q["start_line"]), int(q["end_line"])
        if not lines or start > len(lines):
            return self.error(416, "invalid_range")
        end = min(end, len(lines))
        text = "".join(lines[start - 1 : end])
        eof = end == len(lines)
        complete = eof and start == 1
        return httpx.Response(
            200,
            json={
                "repo_id": REPO_ID,
                "generation_id": gen,
                "commit_sha": COMMIT,
                "path": path,
                "canonical_id": f"c:{path}",
                "document_id": "d-1",
                "doc_type": f.doc_type,
                "source_kind": "source",
                "start_line": start,
                "end_line": end,
                "text": text,
                "representation": "exact",
                "returned_text_sha256": sha(text),
                "text_sha256": sha(f.text) if complete else None,
                "total_lines": len(lines) if eof else None,
                "complete_file": complete,
                "next_start_line": None if eof else end + 1,
                "envelope": self.envelope(gen),
            },
        )

    def paths_requested(self) -> list[tuple[str, str]]:
        return [(r.method, r.path) for r in self.requests]


def approval_data(**over: Any) -> dict[str, Any]:
    data = {
        "alias": "httpx-dev",
        "repo_id": REPO_ID,
        "generation_id": GEN_ID,
        "commit_sha": COMMIT,
        "disclosure_destination": "local test client only",
        "approved_at": "2026-12-23T00:00:00Z",
        "foundry_origin": "http://foundry.test",
    }
    data.update(over)
    return data


def dumps(obj: Any) -> str:
    return json.dumps(obj)

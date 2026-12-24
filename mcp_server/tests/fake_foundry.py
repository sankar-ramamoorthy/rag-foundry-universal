"""A fake Foundry product API for tests.

It serves the response shapes of ``frontend/openapi/product.openapi.json`` from a
small synthetic repository, records the method, path and query of every request, and
can be told to misbehave (stale, malformed, slow, redirect). Nothing here talks to a
network: it is an ``httpx.MockTransport`` handler.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, cast
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from jsonschema import Draft202012Validator

ARTIFACT = (
    Path(__file__).resolve().parents[2]
    / "frontend"
    / "openapi"
    / "product.openapi.json"
)
_SPEC = json.loads(ARTIFACT.read_text(encoding="utf-8"))


def schema_validator(name: str) -> Draft202012Validator:
    """A validator for one component of the published product API schema."""
    return Draft202012Validator(
        {"$ref": f"#/components/schemas/{name}", "components": _SPEC["components"]}
    )


_RESPONSE_SCHEMAS = {
    "readiness": "Readiness",
    "orient": "ProductOrient",
    "files": "ProductFiles",
    "declarations": "ProductDeclarations",
    "source": "ProductSource",
    "symbols": "ProductSymbols",
}


def assert_conforms(route: str, status: int, body: Any) -> None:
    """Fail loudly if the fake serves something the real API could not."""
    name = _RESPONSE_SCHEMAS[route] if status == 200 else "ProductErrorResponse"
    errors = sorted(
        schema_validator(name).iter_errors(body), key=lambda e: list(e.absolute_path)
    )
    assert not errors, f"fake {route} {status} violates {name}: " + "; ".join(
        f"{'/'.join(map(str, e.absolute_path))}: {e.message[:120]}" for e in errors[:5]
    )


REPO_ID = "11111111-1111-4111-8111-111111111111"
GEN_ID = "22222222-2222-4222-8222-222222222222"
NEW_GEN_ID = "33333333-3333-4333-8333-333333333333"
OTHER_REPO_ID = "44444444-4444-4444-8444-444444444444"
COMMIT = "e347fb5e93b91f7cf63a575f595f33db8d90fe20"


def encode_cursor(offset: int) -> str:
    """Like Foundry's: opaque, URL-safe base64, no padding needed."""
    return base64.urlsafe_b64encode(f"o:{offset}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    return int(raw.split(":")[1])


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


def _loc(
    status, check, start=None, end=None, basis=None, count=None, cov=None, kind="exact"
):
    return {
        "status": status,
        "declaration_check": check,
        "start_line": start,
        "end_line": end,
        "basis": basis,
        "occurrence_count": count,
        "occurrence_count_kind": None if count is None else kind,
        "inventory_coverage": cov,
    }


# (path, symbol_path, kind, kind_basis, location): what the fake graph holds.
SYMBOLS: list[tuple[str, str, str | None, str | None, dict[str, Any]]] = [
    (
        "httpx/_client.py",
        "Client",
        "class",
        "declaration_inventory",
        _loc("verified_range", "one_occurrence", 1, 2, "stored_span", 1, "partial"),
    ),
    (
        "httpx/_client.py",
        "Client.get",
        None,
        None,
        _loc(
            "range_unconfirmed", "not_in_inventory", 3, 9, "stored_span", 0, "partial"
        ),
    ),
    (
        "httpx/_transports/asgi.py",
        "A.get",
        None,
        None,
        _loc(
            "multiple_occurrences",
            "multiple_occurrences",
            count=2,
            cov="partial",
        ),
    ),
    (
        "other/mod.py",
        "get",
        None,
        None,
        _loc("unavailable", "inventory_unavailable", cov="unavailable"),
    ),
    (  # a kind, and no span anywhere: the kind is still established
        "n.py",
        "Cls.noloc",
        "method",
        "declaration_inventory",
        _loc("unavailable", "one_occurrence", count=1, cov="partial"),
    ),
]
SYMBOL_CURSOR_TAG = "s:"


def encode_symbol_cursor(last: str) -> str:
    return (
        base64.urlsafe_b64encode((SYMBOL_CURSOR_TAG + last).encode())
        .decode()
        .rstrip("=")
    )


def decode_symbol_cursor(cursor: str | None) -> str | None:
    if not cursor:
        return None
    raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    return raw[len(SYMBOL_CURSOR_TAG) :]


SOURCE_KINDS = {"code": "code", "doc": "documentation", "config": "configuration"}
VERIFIED_EMPTY = {"Case.py"}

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
    validate: bool = True  # check every served body against the artifact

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
    def serve(self, request: httpx.Request) -> httpx.Response:
        """Record one request and answer it (overrides first, then the real routes)."""
        parts = urlsplit(str(request.url))
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.requests.append(Recorded(request.method, parts.path, query))
        route = parts.path.rsplit("/", 1)[-1]
        if route in self.overrides:
            value = self.overrides[route]
            if callable(value):
                return cast(httpx.Response, value(request))
            return cast(httpx.Response, value)
        response = self.route(route, parts.path, query)
        if self.validate and route in _RESPONSE_SCHEMAS:
            assert_conforms(route, response.status_code, json.loads(response.content))
        return response

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.serve)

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
        if route == "symbols":
            return self.symbols_response(q, gen)
        return self.error(404, "not_found")

    def symbols_response(self, q: dict[str, str], gen: str) -> httpx.Response:
        query, path = q["query"], q.get("path")
        limit = int(q.get("limit", "10"))
        after = decode_symbol_cursor(q.get("cursor"))
        matched = []
        for p, symbol, kind, basis, loc in SYMBOLS:
            cid = f"{p}#{symbol}"
            if query not in (cid, symbol, symbol.rsplit(".", 1)[-1]):
                continue
            if path is not None and p != path:
                continue
            matched.append(
                {
                    "canonical_id": cid,
                    "path": p,
                    "symbol_path": symbol,
                    "kind": kind,
                    "kind_basis": basis,
                    "location": loc,
                }
            )
        matched.sort(key=lambda c: c["canonical_id"])
        rest = [c for c in matched if after is None or c["canonical_id"] > after]
        page = rest[:limit]
        more = len(rest) > limit
        resolution = (
            "none" if not matched else "unique" if len(matched) == 1 else "ambiguous"
        )
        return httpx.Response(
            200,
            json={
                "repo_id": REPO_ID,
                "generation_id": gen,
                "commit_sha": COMMIT,
                "query": query,
                "path": path,
                "resolution": resolution,
                "candidate_count": len(matched),
                "candidates": page,
                "next_cursor": encode_symbol_cursor(page[-1]["canonical_id"])
                if more
                else None,
                "envelope": self.envelope(gen),
            },
        )

    def files_response(self, q: dict[str, str], gen: str) -> httpx.Response:
        rx = glob_to_regex(q.get("pattern", "**"))
        limit = int(q.get("limit", "50"))
        offset = decode_cursor(q.get("cursor"))
        matched = sorted(p for p in self.files if rx.match(p))
        page = matched[offset : offset + limit]
        nxt = encode_cursor(offset + limit) if offset + limit < len(matched) else None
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
        if occ:
            coverage, reason, reason_code = "partial", "declared names only", None
        elif path in VERIFIED_EMPTY:
            coverage, reason, reason_code = "verified_empty", "no declarations", None
        else:
            coverage, reason = "unavailable", "no inventory recorded"
            reason_code = "inventory_not_available"
        limit = int(q.get("limit", "50"))
        offset = decode_cursor(q.get("cursor"))
        page = occ[offset : offset + limit]
        nxt = encode_cursor(offset + limit) if offset + limit < len(occ) else None
        return httpx.Response(
            200,
            json={
                "repo_id": REPO_ID,
                "generation_id": gen,
                "commit_sha": COMMIT,
                "path": path,
                "occurrences": page,
                "coverage": coverage,
                "reason": reason,
                "reason_code": reason_code,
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
                "source_kind": SOURCE_KINDS[f.doc_type],
                "start_line": start,
                "end_line": end,
                "text": text,
                "representation": "stored_source",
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

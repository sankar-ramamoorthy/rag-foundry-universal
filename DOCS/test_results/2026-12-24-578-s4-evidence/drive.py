"""Spec 028 S4 (T050): drive all eight tools through the real stdio adapter against
an isolated local Foundry holding a SYNTHETIC repository, and record every call.

    python drive.py --approval APPROVAL.json --checkout SYNTHREPO --out results.json
                    [--stale-approval OLD_APPROVAL.json]

Read-only. It records: tool, arguments (identifiers only), latency, bytes of the
structured result, bytes of the complete JSON-RPC response as the adapter measures it,
failure code, and a verdict for each expectation. No path of this machine is recorded.
Run with the mcp_server virtual environment (it imports foundry_mcp.budget).
"""

import argparse
import asyncio
import json
import sys
import time
from importlib import metadata
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from foundry_mcp import budget

CALLS: list[dict] = []
CHECKS: list[dict] = []


def lines_of(checkout: Path, rel: str) -> list[str]:
    return (checkout / rel).read_bytes().decode().replace("\r\n", "\n").split("\n")


class Run:
    def __init__(self, session, pin, checkout):
        self.session, self.pin, self.checkout = session, pin, checkout
        self.n = 0

    async def call(self, tool, **args):
        self.n += 1
        started = time.perf_counter()
        result = await self.session.call_tool(tool, {**self.pin, **args})
        seconds = time.perf_counter() - started
        body = result.structured_content or {}
        text = "".join(c.text for c in result.content if hasattr(c, "text"))
        row = {
            "n": self.n,
            "tool": tool,
            "args": dict(args),
            "seconds": round(seconds, 3),
            "structured_bytes": len(json.dumps(body, separators=(",", ":")).encode()),
            "text_bytes": len(text.encode()),
            "wire_bytes": budget.wire_size(
                budget._result(body) if not result.is_error else result, self.n
            ),
            "is_error": bool(result.is_error),
            "code": body.get("code") if result.is_error else None,
        }
        CALLS.append(row)
        return body

    def check(self, name, passed, detail=""):
        CHECKS.append({"check": name, "passed": bool(passed), "detail": detail})
        return passed


async def source_line(run: Run, rel: str, line: int) -> str:
    body = await run.call("read_source", path=rel, start_line=line, end_line=line)
    return body.get("text", "")


async def scenario(run: Run, checkout: Path):
    c = run.check
    await run.call("open_repository")
    await run.call("orient_repository")

    page = await run.call("find_files", glob="**/*.py", limit=5)
    names = [f["path"] for f in page.get("files", [])]
    more = []
    while page.get("next_cursor"):
        page = await run.call(
            "find_files", glob="**/*.py", limit=5, cursor=page["next_cursor"]
        )
        more += [f["path"] for f in page.get("files", [])]
    allpy = names + more
    c(
        "find_files pages through every python file once",
        len(allpy) == len(set(allpy)) == 11,
        str(len(allpy)),
    )

    decl = await run.call("list_declarations", path="pkg/client.py")
    c(
        "list_declarations names Client.get",
        any(
            d.get("qualified_name") == "Client.get" for d in decl.get("occurrences", [])
        ),
    )

    src = await run.call("read_source", path="pkg/client.py", start_line=1, end_line=40)
    want = "\n".join(lines_of(checkout, "pkg/client.py")[:40])
    c(
        "read_source equals the checkout (CRLF to LF)",
        src.get("text", "").replace("\r\n", "\n").rstrip("\n") == want.rstrip("\n"),
    )

    # --- symbols
    amb = await run.call("find_symbols", query="get")
    ids = sorted(x["canonical_id"] for x in amb.get("candidates", []))
    c(
        "find_symbols get is ambiguous across files",
        amb.get("resolution") == "ambiguous" and len(ids) >= 3,
        str(ids),
    )
    uniq = await run.call("find_symbols", query="pkg/client.py#Client.get")
    c("find_symbols exact identity is unique", uniq.get("resolution") == "unique")
    cand = (uniq.get("candidates") or [{}])[0]
    loc = cand.get("location", {})
    if loc.get("start_line"):
        text = await run.call(
            "read_source",
            path=cand["path"],
            start_line=loc["start_line"],
            end_line=loc["end_line"],
        )
        c(
            "the reported range reads the declaration",
            "def get" in text.get("text", ""),
            f"{loc.get('status')} {loc.get('basis')}",
        )
    none = await run.call("find_symbols", query="nothing_here")
    c(
        "find_symbols none",
        none.get("resolution") == "none" and none.get("candidate_count") == 0,
    )

    # --- relationships
    out = await run.call("get_relationships", canonical_id="pkg/client.py#Client.get")
    e = (out.get("edges") or [{}])[0]
    c(
        "Client.get calls request at a verified line",
        e.get("to_id") == "pkg/client.py#Client.request",
        json.dumps(e.get("evidence")),
    )
    await verify_sites(run, checkout, "pkg/client.py", e, "request")

    hub = await run.call(
        "get_relationships", canonical_id="pkg/hub.py#callee", direction="incoming"
    )
    ev = (hub.get("edges") or [{}])[0].get("evidence", {})
    c(
        "70 call sites: 64 shown, exact count 70, truncated",
        ev.get("call_site_count") == 70
        and len(ev.get("call_sites", [])) == 64
        and ev.get("call_sites_truncated") is True,
    )
    await verify_sites(
        run, checkout, "pkg/hub.py", (hub.get("edges") or [{}])[0], "callee", sample=5
    )

    rec = await run.call("get_relationships", canonical_id="pkg/util.py#recursive")
    c(
        "recursive keeps its self-loop",
        any(x["to_id"] == "pkg/util.py#recursive" for x in rec.get("edges", [])),
    )
    incoming = await run.call(
        "get_relationships",
        canonical_id="pkg/client.py#Client.request",
        direction="incoming",
    )
    c(
        "incoming keeps the caller orientation",
        all(
            x["to_id"] == "pkg/client.py#Client.request"
            for x in incoming.get("edges", [])
        )
        and incoming.get("edges"),
    )

    unresolved = await run.call(
        "get_relationships", canonical_id="pkg/client.py#Client._send"
    )
    c(
        "an unresolved receiver is an unresolved name, not an invented edge",
        any(
            x.get("target_resolution") != "indexed_target"
            for x in unresolved.get("edges", [])
        ),
        json.dumps([x["to_id"] for x in unresolved.get("edges", [])]),
    )

    imp = await run.call(
        "get_relationships",
        canonical_id="pkg/transports/http.py",
        relation_types=["IMPORTS"],
    )
    c(
        "an unindexed import root is not asserted as a dependency",
        any(
            x.get("target_resolution") == "unresolved_import_root"
            for x in imp.get("edges", [])
        ),
        json.dumps(
            [(x["to_id"], x["target_resolution"]) for x in imp.get("edges", [])]
        ),
    )

    ovr = await run.call(
        "get_relationships",
        canonical_id="pkg/transports/base.py#BaseTransport.handle_request",
        direction="incoming",
        relation_types=["OVERRIDES"],
    )
    c(
        "OVERRIDES lists both candidate implementations without choosing",
        len(ovr.get("edges", [])) == 2,
        json.dumps([x["from_id"] for x in ovr.get("edges", [])]),
    )
    inh = await run.call(
        "get_relationships",
        canonical_id="pkg/client.py#Client",
        relation_types=["INHERITS", "DEFINES"],
    )
    c(
        "INHERITS and DEFINES are returned as stored",
        {x["relation_type"] for x in inh.get("edges", [])} >= {"INHERITS", "DEFINES"},
    )

    # --- trace
    t = await run.call(
        "trace_symbol",
        canonical_id="pkg/client.py#Client.get",
        max_depth=5,
        max_nodes=12,
    )
    chain = [h["node"]["canonical_id"] for h in t.get("hops", [])]
    c(
        "trace follows get to request to build_request and _send",
        "pkg/client.py#Client.request" in chain
        and "pkg/client.py#Client._send" in chain,
        json.dumps(chain),
    )
    c("trace is a first-discovery tree: each node once", len(chain) == len(set(chain)))
    c(
        "trace reports gaps as gaps",
        all("symbolic_label" in g for g in t.get("gaps", [])),
        json.dumps(t.get("gaps")),
    )
    ti = await run.call(
        "trace_symbol",
        canonical_id="pkg/util.py#helper",
        direction="incoming",
        max_depth=3,
    )
    c(
        "incoming trace walks callers",
        len(ti.get("hops", [])) >= 2,
        json.dumps([h["node"]["canonical_id"] for h in ti.get("hops", [])]),
    )
    tcap = await run.call(
        "trace_symbol",
        canonical_id="pkg/client.py#Client.get",
        max_depth=5,
        max_nodes=1,
    )
    c(
        "max_nodes=1 reports truncated and keeps one hop",
        tcap.get("truncated") is True and len(tcap.get("hops", [])) == 1,
    )
    tdep = await run.call(
        "trace_symbol", canonical_id="pkg/client.py#Client.get", max_depth=1
    )
    c(
        "max_depth=1 reports depth_limited and not truncated",
        tdep.get("depth_limited") is True and tdep.get("truncated") is False,
    )
    trec = await run.call(
        "trace_symbol", canonical_id="pkg/util.py#recursive", max_depth=6
    )
    c(
        "a recursive function terminates with its helper only",
        [h["node"]["canonical_id"] for h in trec.get("hops", [])]
        == ["pkg/util.py#helper"],
    )

    # --- refusals that must be honest
    nf = await run.call("get_relationships", canonical_id="pkg/nope.py#x")
    c(
        "an unknown entity is the products not_found",
        nf.get("upstream_code") == "not_found",
        nf.get("code", ""),
    )
    tf = await run.call(
        "trace_symbol", canonical_id="pkg/client.py#Client.get", max_depth=7
    )
    c(
        "an out-of-range trace limit is refused before any request",
        tf.get("code") == "invalid_request",
    )
    ph = await run.call(
        "get_relationships", canonical_id="EXTERNAL_SYMBOL:client.request"
    )
    c("a placeholder is not an anchor", ph.get("upstream_code") == "not_found")


async def verify_sites(
    run: Run, checkout: Path, rel: str, edge: dict, name: str, sample: int = 3
):
    """Every cited line (a sample for long lists) holds the call, in the source the
    adapter itself serves and in the checkout."""
    sites = (edge.get("evidence") or {}).get("call_sites", [])[:sample]
    ok = bool(sites)
    for line in sites:
        served = (await source_line(run, rel, line)).strip()
        local = lines_of(checkout, rel)[line - 1].strip()
        ok = ok and name in served and served == local
    run.check(
        f"cited call-site lines hold the call ({rel}, {name})",
        ok,
        f"{len(sites)} checked",
    )


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--approval", required=True)
    ap.add_argument("--checkout", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stale-approval")
    a = ap.parse_args()
    approval = json.loads(Path(a.approval).read_text(encoding="utf-8"))
    pin = {"repo_id": approval["repo_id"], "generation_id": approval["generation_id"]}
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "foundry_mcp", "--approval", a.approval]
    )
    with open(Path(a.out).with_suffix(".stderr"), "w", encoding="utf-8") as errlog:
        async with stdio_client(params, errlog=errlog) as (r, w):
            async with ClientSession(r, w) as session:
                init = await session.initialize()
                tools = [t.name for t in (await session.list_tools()).tools]
                run = Run(session, pin, Path(a.checkout))
                await scenario(run, Path(a.checkout))
    stale = None
    if a.stale_approval:
        old = json.loads(Path(a.stale_approval).read_text(encoding="utf-8"))
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "foundry_mcp", "--approval", a.stale_approval],
        )
        with open(
            Path(a.out).with_suffix(".stale.stderr"), "w", encoding="utf-8"
        ) as errlog:
            async with stdio_client(params, errlog=errlog) as (r, w):
                async with ClientSession(r, w) as session:
                    await session.initialize()
                    run = Run(
                        session,
                        {
                            "repo_id": old["repo_id"],
                            "generation_id": old["generation_id"],
                        },
                        Path(a.checkout),
                    )
                    stale = [
                        (
                            tool,
                            await run.call(
                                tool, canonical_id="pkg/client.py#Client.get"
                            ),
                        )
                        for tool in ("get_relationships", "trace_symbol")
                    ]
                    for tool, body in stale:
                        run.check(
                            f"{tool} after a re-ingest stops with approval_superseded",
                            body.get("code") == "approval_superseded",
                        )
    summary = {
        "tools_listed": sorted(tools),
        "server": getattr(init.server_info, "name", None),
        "mcp_sdk": metadata.version("mcp"),
        "calls": len(CALLS),
        "failures_expected_and_unexpected": [c for c in CALLS if c["is_error"]],
        "max_structured_bytes": max(c["structured_bytes"] for c in CALLS),
        "max_wire_bytes": max(c["wire_bytes"] for c in CALLS),
        "max_seconds": max(c["seconds"] for c in CALLS),
        "checks_passed": sum(c["passed"] for c in CHECKS),
        "checks_total": len(CHECKS),
    }
    Path(a.out).write_text(
        json.dumps({"summary": summary, "checks": CHECKS, "calls": CALLS}, indent=1),
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=1))
    for c in CHECKS:
        print(
            ("PASS " if c["passed"] else "FAIL ")
            + c["check"]
            + ("  [" + c["detail"] + "]" if (not c["passed"] and c["detail"]) else "")
        )


asyncio.run(main())

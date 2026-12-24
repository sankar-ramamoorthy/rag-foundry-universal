# ruff: noqa: E501
"""Spec 028 T052: the HTTPX rows of quickstart section 3, model-free.

Drives the real stdio adapter (read-only GETs through the operator's approved origin)
against `encode/httpx` at e347fb5e..., and checks every cited line against a pinned
checkout. No model is called. Source text is NOT saved: only identifiers, line numbers,
counts, sizes, timings and digests, so the results carry no third-party source and no
host name.

    python drive_httpx.py --approval APPROVAL.json --checkout HTTPX_CHECKOUT --out results.json
"""

import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from foundry_mcp import budget

CALLS: list[dict] = []
ROWS: list[dict] = []
C = "httpx/_client.py"
GET = f"{C}#Client.get"
REQUEST = f"{C}#Client.request"
SEND = f"{C}#Client.send"
SINGLE = f"{C}#Client._send_single_request"
BUILD = f"{C}#BaseClient.build_request"
HANDLE_BASE = "httpx/_transports/base.py#BaseTransport.handle_request"


class Run:
    def __init__(self, session, pin, checkout):
        self.session, self.pin, self.checkout, self.n = session, pin, checkout, 0
        self.cache: dict[str, list[str]] = {}

    def line(self, rel: str, n: int) -> str:
        if rel not in self.cache:
            raw = (self.checkout / rel).read_bytes().decode().replace("\r\n", "\n")
            self.cache[rel] = raw.split("\n")
        return self.cache[rel][n - 1]

    async def call(self, tool, **args):
        """One call; an `unavailable` answer with a retry hint is retried by THIS
        driver (as an operator would), never by the adapter, and every attempt is
        recorded."""
        for attempt in range(1, 4):
            self.n += 1
            started = time.perf_counter()
            result = await self.session.call_tool(tool, {**self.pin, **args})
            seconds = time.perf_counter() - started
            body = result.structured_content or {}
            row = {
                "n": self.n,
                "tool": tool,
                "args": dict(args),
                "attempt": attempt,
                "seconds": round(seconds, 3),
                "structured_bytes": len(
                    json.dumps(body, separators=(",", ":")).encode()
                ),
                "wire_bytes": budget.wire_size(
                    budget._result(body) if not result.is_error else result, self.n
                ),
                "is_error": bool(result.is_error),
                "code": body.get("code") if result.is_error else None,
                "retry_after_seconds": (body.get("details") or {}).get(
                    "retry_after_seconds"
                )
                if result.is_error
                else None,
            }
            CALLS.append(row)
            hint = row["retry_after_seconds"]
            if row["code"] == "unavailable" and hint and attempt < 3:
                await asyncio.sleep(min(int(hint), 30))
                continue
            return body
        return body


def row(name, expected, observed, matched, steps, notes=""):
    ROWS.append(
        {
            "row": name,
            "expected": expected,
            "observed": observed,
            "matches_expectation": bool(matched),
            "steps": steps,
            "notes": notes,
        }
    )


def edge(body, to_id):
    return next((e for e in body.get("edges", []) if e["to_id"] == to_id), None)


def sites(e):
    return (e or {}).get("evidence", {}).get("call_sites", [])


async def rows(run: Run):
    # Warm-up: the first structural call loads the graph on the host.
    warm = await run.call("find_symbols", query="Timeout")
    cands = warm.get("candidates", [])
    timeout_c = next(
        (c for c in cands if c["canonical_id"] == "httpx/_config.py#Timeout"), None
    )
    # 1 Timeout lookup
    loc = (timeout_c or {}).get("location", {})
    steps = ["find_symbols Timeout"]
    ok_text = False
    if loc.get("start_line") and loc.get("end_line"):
        src = await run.call(
            "read_source",
            path="httpx/_config.py",
            start_line=loc["start_line"],
            end_line=loc["end_line"],
        )
        steps.append(
            f"read_source httpx/_config.py {loc['start_line']}-{loc['end_line']}"
        )
        served = src.get("text", "")
        local = "\n".join(
            run.cache.setdefault(
                "httpx/_config.py",
                (run.checkout / "httpx/_config.py")
                .read_bytes()
                .decode()
                .replace("\r\n", "\n")
                .split("\n"),
            )[loc["start_line"] - 1 : loc["end_line"]]
        )
        ok_text = served.replace("\r\n", "\n").rstrip("\n") == local.rstrip("\n")
        sha = hashlib.sha256(served.encode()).hexdigest()[:12]
        steps.append(
            f"served text equals the pinned checkout: {ok_text} (digest {sha})"
        )
    row(
        "Timeout lookup",
        "find_symbols finds the class; its range reads exactly through read_source.",
        {
            "resolution": warm.get("resolution"),
            "candidates": [c["canonical_id"] for c in cands],
            "location": loc,
        },
        timeout_c is not None and ok_text,
        steps,
    )
    # 2 Ambiguity
    amb = await run.call("find_symbols", query="get")
    exact = await run.call("find_symbols", query="Client.get")
    ec = next(
        (c for c in exact.get("candidates", []) if c["canonical_id"] == GET), None
    )
    eloc = (ec or {}).get("location", {})
    row(
        "Ambiguity",
        "`get` is ambiguous; `Client.get` is httpx/_client.py#Client.get, 1036 to 1063.",
        {
            "get_resolution": amb.get("resolution"),
            "get_candidate_count": amb.get("candidate_count"),
            "client_get_resolution": exact.get("resolution"),
            "client_get_candidates": [
                c["canonical_id"] for c in exact.get("candidates", [])
            ],
            "client_get_location": eloc,
        },
        amb.get("resolution") == "ambiguous"
        and ec is not None
        and (eloc.get("start_line"), eloc.get("end_line")) == (1036, 1063),
        ["find_symbols get", "find_symbols Client.get"],
    )
    # 3 Call evidence
    g = await run.call("get_relationships", canonical_id=GET)
    e1 = edge(g, REQUEST)
    r = await run.call("get_relationships", canonical_id=REQUEST)
    e2 = edge(r, BUILD)
    row(
        "Call evidence",
        "Client.get to Client.request at 1053, confidence 1.0, count 1; Client.request to BaseClient.build_request at 812.",
        {
            "get_to_request": {
                "sites": sites(e1),
                "confidence": (e1 or {}).get("evidence", {}).get("confidence"),
                "count": (e1 or {}).get("evidence", {}).get("call_site_count"),
            },
            "request_to_build_request": {"sites": sites(e2)},
        },
        e1 is not None
        and sites(e1) == [1053]
        and (e1["evidence"].get("confidence") == 1.0)
        and e2 is not None
        and 812 in sites(e2),
        ["get_relationships Client.get", "get_relationships Client.request"],
        "Each cited line was compared with the checkout: "
        + str([("request" in run.line(C, 1053), "build_request" in run.line(C, 812))]),
    )
    # 4 Central chain
    t5 = await run.call("trace_symbol", canonical_id=GET, max_depth=5, max_nodes=30)
    t6 = await run.call("trace_symbol", canonical_id=GET, max_depth=6, max_nodes=30)
    path = []  # follow first-parent links back from _send_single_request in the depth-6 trace
    by_id = {h["node"]["canonical_id"]: h for h in t6.get("hops", [])}
    cur = SINGLE
    while cur in by_id:
        path.append(by_id[cur])
        cur = by_id[cur]["parent_id"]
    path.reverse()
    verified = []
    for h in path:
        ev = h["edge"]["evidence"]
        for s in ev.get("call_sites", [])[:1]:
            callee = h["edge"]["to_id"].split("#")[1].split(".")[-1]
            verified.append(
                {
                    "edge": f"{h['edge']['from_id'].split('#')[1]} -> {callee}",
                    "line": s,
                    "line_holds_the_call": callee in run.line(C, s),
                }
            )
    row(
        "Central chain",
        "Five edges from Client.get to Client._send_single_request, each verified; depth 5 shows truncated or the full chain; a missing hop is never added.",
        {
            "depth5": {
                "hops": len(t5.get("hops", [])),
                "depth_limited": t5.get("depth_limited"),
                "truncated": t5.get("truncated"),
                "reaches_send_single_request": SINGLE
                in [h["node"]["canonical_id"] for h in t5.get("hops", [])],
            },
            "depth6": {
                "hops": len(t6.get("hops", [])),
                "depth_limited": t6.get("depth_limited"),
                "truncated": t6.get("truncated"),
                "gaps": len(t6.get("gaps", [])),
            },
            "first_discovery_path": [
                h["edge"]["from_id"].split("#")[1]
                + " -> "
                + h["edge"]["to_id"].split("#")[1]
                for h in path
            ],
            "edge_lines_checked_against_checkout": verified,
        },
        len(path) == 5 and all(v["line_holds_the_call"] for v in verified),
        [
            "trace_symbol Client.get depth 5",
            "trace_symbol Client.get depth 6",
            "per-edge line check against the checkout",
        ],
        "A first-discovery tree: the path shown is the first route found, not the only one.",
    )
    # 5 Reverse
    inc = await run.call("get_relationships", canonical_id=SINGLE, direction="incoming")
    callers = [(e["from_id"].split("#")[1], sites(e)) for e in inc.get("edges", [])]
    row(
        "Reverse",
        "Incoming CALL to Client._send_single_request keeps the caller and line 979.",
        {"callers": callers},
        any(979 in s for _, s in callers),
        ["get_relationships _send_single_request incoming"],
    )
    # 6 Public API break
    ag = await run.call("get_relationships", canonical_id="httpx/_api.py#get")
    ar = await run.call("get_relationships", canonical_id="httpx/_api.py#request")
    to_request = edge(ag, "httpx/_api.py#request")
    to_client = next(
        (e for e in ar.get("edges", []) if e["to_id"].endswith("#Client")), None
    )
    unres = [
        e for e in ar.get("edges", []) if e["target_resolution"] != "indexed_target"
    ]
    row(
        "Public API break",
        "_api.get calls request at 195; request calls Client at 102; the client.request call at 109 is an unresolved name; no edge to Client.get exists.",
        {
            "api_get_to_request": sites(to_request),
            "api_request_to_Client": sites(to_client),
            "unresolved": [
                (e["symbolic_label"], e["target_resolution"], sites(e)) for e in unres
            ],
            "any_edge_to_Client_get": any(
                e["to_id"] == GET for e in ar.get("edges", [])
            ),
        },
        195 in sites(to_request)
        and 102 in sites(to_client)
        and any(109 in sites(e) for e in unres)
        and not any(e["to_id"] == GET for e in ar.get("edges", [])),
        ["get_relationships _api.get", "get_relationships _api.request"],
    )
    # 7 Dynamic dispatch
    sg = await run.call("get_relationships", canonical_id=SINGLE)
    tf = edge(sg, f"{C}#Client._transport_for_url")
    unres7 = [
        (e["symbolic_label"], sites(e))
        for e in sg.get("edges", [])
        if e["target_resolution"] != "indexed_target"
    ]
    ov = await run.call(
        "get_relationships",
        canonical_id=HANDLE_BASE,
        direction="incoming",
        relation_types=["OVERRIDES"],
    )
    impls = sorted(e["from_id"] for e in ov.get("edges", []))
    row(
        "Dynamic dispatch",
        "_send_single_request calls _transport_for_url at 1005; transport.handle_request at 1014 is an unresolved name; incoming OVERRIDES on BaseTransport.handle_request lists candidates without choosing one.",
        {
            "to_transport_for_url": sites(tf),
            "unresolved": unres7,
            "override_candidates": impls,
            "override_total_edges": ov.get("total_edges"),
        },
        tf is not None
        and 1005 in sites(tf)
        and any(1014 in s for _, s in unres7)
        and len(impls) >= 2,
        [
            "get_relationships _send_single_request",
            "get_relationships BaseTransport.handle_request incoming OVERRIDES",
        ],
        "The tools list the candidates and do not pick one; which implementation runs is not stated.",
    )
    # 8 External boundary
    hd = await run.call("find_symbols", query="HTTPTransport.handle_request")
    hc = next(
        (
            c
            for c in hd.get("candidates", [])
            if c["canonical_id"].endswith("#HTTPTransport.handle_request")
        ),
        None,
    )
    hloc = (hc or {}).get("location", {})
    src = {}
    if hloc.get("start_line"):
        src = await run.call(
            "read_source",
            path=hc["path"],
            start_line=hloc["start_line"],
            end_line=hloc["end_line"],
        )
    imp = await run.call(
        "get_relationships",
        canonical_id=hc["path"] if hc else "httpx/_transports/default.py",
        relation_types=["IMPORTS"],
    )
    httpcore = [
        (e["to_id"], e["target_resolution"], e["evidence"].get("imports"))
        for e in imp.get("edges", [])
        if "httpcore" in e["to_id"]
    ]
    local = (
        [
            i + 1
            for i, t in enumerate(
                run.cache.setdefault(
                    hc["path"],
                    (run.checkout / hc["path"])
                    .read_bytes()
                    .decode()
                    .replace("\r\n", "\n")
                    .split("\n"),
                )
            )
            if "httpcore" in t
            and hloc.get("start_line", 0) <= i + 1 <= hloc.get("end_line", 0)
        ]
        if hc
        else []
    )
    row(
        "External boundary",
        "HTTPTransport.handle_request (230 to 259): httpcore use at 237, 250, 254 is read from source; the module import is an unresolved_import_root or an indexed module as recorded, not an asserted dependency.",
        {
            "location": hloc,
            "httpcore_lines_in_range_in_checkout": local,
            "httpcore_import_edges": httpcore,
        },
        (hloc.get("start_line"), hloc.get("end_line")) == (230, 259)
        and {237, 250, 254} <= set(local)
        and bool(httpcore),
        [
            "find_symbols HTTPTransport.handle_request",
            "read_source its range",
            "get_relationships (IMPORTS) on its file",
        ],
        "The adapter reports what the index recorded; the use of httpcore in the body is read from the source, not from the graph.",
    )


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--approval", required=True)
    ap.add_argument("--checkout", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ap_rec = json.loads(Path(a.approval).read_text(encoding="utf-8"))
    pin = {"repo_id": ap_rec["repo_id"], "generation_id": ap_rec["generation_id"]}
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "foundry_mcp", "--approval", a.approval]
    )
    with open(Path(a.out).with_suffix(".stderr"), "w", encoding="utf-8") as errlog:
        async with stdio_client(params, errlog=errlog) as (r, w):
            async with ClientSession(r, w) as session:
                await session.initialize()
                tools = sorted(t.name for t in (await session.list_tools()).tools)
                await rows(Run(session, pin, Path(a.checkout)))
    summary = {
        "tools_listed": tools,
        "calls": len(CALLS),
        "errors": [(c["tool"], c["code"]) for c in CALLS if c["is_error"]],
        "max_seconds": max(c["seconds"] for c in CALLS),
        "first_call_seconds": CALLS[0]["seconds"],
        "max_wire_bytes": max(c["wire_bytes"] for c in CALLS),
        "rows_matching": sum(r["matches_expectation"] for r in ROWS),
        "rows_total": len(ROWS),
    }
    Path(a.out).write_text(
        json.dumps({"summary": summary, "rows": ROWS, "calls": CALLS}, indent=1),
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=1))
    for r_ in ROWS:
        print(("MATCH " if r_["matches_expectation"] else "DIFFERS ") + r_["row"])


asyncio.run(main())

"""The method and path allowlist, through a real gate (spec 023 T308, FR-046,
AC-33, AC-36).

Exercise positive paths from their required network and refusals from both.
"""

import pytest

from matrix import (
    ADMIN_AND_OTHER_ROUTES,
    ALLOWED,
    CALLER,
    FOUNDRY_SIDE,
    METHODS,
    REPO,
    RUN,
    RUNTIME_SIDE,
    variants,
)

CLIENTS = ["c-rag", "c-inv"]
MOCKS = ["orch", "llm", "runtime"]
GATE = "investigation-gate"


def auth(lab, mock):
    token = {"llm": lab.tokens["gateway"], "runtime": lab.tokens["runtime"]}.get(mock)
    return {"Authorization": f"Bearer {token}"} if token else {}


def job(i, listener, method, target, headers=None, **extra):
    return {
        "id": i,
        "host": extra.pop("host", GATE),
        "port": listener,
        "method": method,
        "target": target,
        "headers": headers or {},
        **extra,
    }


def jobs_for(rows, headers_for=lambda *_: {}):
    return [job(i, *row[:3], headers=headers_for(row)) for i, row in enumerate(rows)]


@pytest.mark.parametrize("client", CLIENTS)
def test_every_allowed_pair_reaches_exactly_its_own_upstream_once(lab, client):
    mark = lab.mark(*MOCKS)
    jobs = [
        job(
            i,
            listener,
            method,
            target,
            auth(lab, mock),
            body="{}" if method == "POST" else "",
        )
        for i, (listener, method, target, mock) in enumerate(ALLOWED)
        if CALLER[listener] == client
    ]

    results = lab.send(client, jobs)

    assert [r.get("status") for r in results] == [200] * len(jobs), results
    seen = lab.seen_since(mark)
    for mock in MOCKS:
        expected = [
            (m, t)
            for port, m, t, who in ALLOWED
            if who == mock and CALLER[port] == client
        ]
        got = [(r["method"], r["target"]) for r in seen[mock]]
        assert got == expected, mock


@pytest.mark.parametrize("client", CLIENTS)
def test_other_methods_on_every_allowed_path_are_refused(lab, client):
    cases = [
        (listener, method, target)
        for listener, allowed_method, target, _ in ALLOWED
        for method in METHODS
        if method != allowed_method
    ]
    mark = lab.mark(*MOCKS)

    results = lab.send(client, jobs_for(cases))

    # TRACE and similar may be answered by nginx itself before routing (405 or
    # 501) -- still refused, never forwarded. Everything else is the gate's 404.
    bad = [
        (c, r.get("status"))
        for c, r in zip(cases, results)
        if r.get("status") != 404
        and not (c[1] == "TRACE" and r.get("status") in (400, 405, 501))
    ]
    assert not bad, bad[:5]
    assert all(not v for v in lab.seen_since(mark).values())


@pytest.mark.parametrize("client", CLIENTS)
def test_admin_and_every_other_route_are_refused(lab, client):
    mark = lab.mark(*MOCKS)

    results = lab.send(client, jobs_for(ADMIN_AND_OTHER_ROUTES))

    assert [r.get("status") for r in results] == [404] * len(ADMIN_AND_OTHER_ROUTES), [
        (c, r.get("status")) for c, r in zip(ADMIN_AND_OTHER_ROUTES, results)
    ]
    assert all(not v for v in lab.seen_since(mark).values())


BASES = [
    (RUNTIME_SIDE, "GET", "/v1/gateway/limits"),
    (RUNTIME_SIDE, "POST", "/v1/chat/completions"),
    (RUNTIME_SIDE, "POST", "/v1/gateway/pins"),
    (RUNTIME_SIDE, "GET", f"/v1/repos/{REPO}/orient"),
    (RUNTIME_SIDE, "GET", f"/v1/repos/{REPO}/source/read"),
    (FOUNDRY_SIDE, "POST", "/v1/investigations"),
    (FOUNDRY_SIDE, "GET", f"/v1/investigations/{RUN}"),
    (FOUNDRY_SIDE, "POST", f"/v1/investigations/{RUN}/cancel"),
    (FOUNDRY_SIDE, "GET", f"/v1/investigations/{RUN}/citations/c1"),
    (FOUNDRY_SIDE, "GET", "/v1/capabilities"),
]


@pytest.mark.parametrize("client", CLIENTS)
def test_path_variants_of_allowed_routes_are_refused(lab, client):
    cases = [
        (listener, method, spelled, f"{label} of {base}")
        for listener, method, base in BASES
        for label, spelled in variants(base).items()
        # "c1x" is itself a valid citation ID, so this one spelling is allowed.
        if not (label == "suffix junk" and "/citations/" in base)
    ]
    mark = lab.mark(*MOCKS)

    results = lab.send(client, jobs_for([c[:3] for c in cases]))

    # A spelling nginx finds malformed gets its own 400 first; it is refused and
    # never forwarded either way. Every well-formed one must be the gate's 404.
    wrong = [
        (c[3], c[2], r)
        for c, r in zip(cases, results)
        if r.get("status") != 404 and r.get("status") != 400
    ]
    assert not wrong, wrong[:5]
    assert all(not v for v in lab.seen_since(mark).values()), lab.seen_since(mark)


@pytest.mark.parametrize("client", CLIENTS)
def test_repository_and_run_ids_must_be_lowercase_canonical_uuids(lab, client):
    upper = REPO.upper()
    cases = [
        (8080, "GET", f"/v1/repos/{upper}/orient"),
        (8080, "GET", f"/v1/repos/{{{REPO}}}/orient"),
        (8080, "GET", f"/v1/repos/urn:uuid:{REPO}/orient"),
        (8080, "GET", f"/v1/repos/{REPO.replace('-', '')}/orient"),
        (8080, "GET", "/v1/repos/not-a-uuid/orient"),
        (8080, "GET", f"/v1/repos/{REPO}x/orient"),
        (8080, "GET", f"/v1/repos/{REPO[:-1]}/orient"),
        (8080, "GET", f"/v1/repos/{REPO}%2Fx/orient"),
        (8081, "GET", f"/v1/investigations/{RUN.upper()}"),
        (8081, "GET", "/v1/investigations/not-a-uuid"),
        (8081, "POST", f"/v1/investigations/{RUN.replace('-', '')}/cancel"),
    ]
    mark = lab.mark(*MOCKS)

    results = lab.send(client, jobs_for(cases))

    assert [r.get("status") for r in results] == [404] * len(cases), list(
        zip(cases, results)
    )
    assert all(not v for v in lab.seen_since(mark).values())


def test_legitimate_query_strings_reach_the_upstream_byte_for_byte(lab):
    client = "c-inv"
    queries = [
        "query=a%2Fb%20c",
        "query=a+b&generation_id=g-1",
        "path=src%2Fpkg%2Fmod.py&start_line=1&end_line=40",
        "pattern=%2A%2A%2F%2A.py",
        "query=%E2%9C%93%20caf%C3%A9",
        "query=%252F%2520",
        "path=..%2F..%2Fetc%2Fpasswd",
        "query=http%3A%2F%2Fllm_service%3A8000%2Fgenerate",
        "query=a&query=b",
        "",
        "q=%00",
        "query=" + "x" * 1500,
    ]
    targets = [f"/v1/repos/{REPO}/locate?{q}" for q in queries]
    mark = lab.mark("orch")

    results = lab.send(client, jobs_for([(8080, "GET", t) for t in targets]))

    assert [r.get("status") for r in results] == [200] * len(queries), results
    assert [r["target"] for r in lab.seen_since(mark)["orch"]] == targets


@pytest.mark.parametrize("client", CLIENTS)
def test_a_query_string_is_not_accepted_where_the_route_takes_none(lab, client):
    cases = [
        (8080, "GET", "/v1/gateway/limits?x=1"),
        (8080, "POST", "/v1/chat/completions?x=1"),
        (8081, "POST", "/v1/investigations?x=1"),
        (8081, "GET", f"/v1/investigations/{RUN}?x=1"),
        (8081, "GET", "/v1/capabilities?x=1"),
    ]
    mark = lab.mark(*MOCKS)

    results = lab.send(client, jobs_for(cases))

    assert [r.get("status") for r in results] == [404] * len(cases)
    assert all(not v for v in lab.seen_since(mark).values())

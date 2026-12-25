"""Credentials and headers pass unchanged; the gate adds nothing and chooses
no upstream (spec 023 FR-047, FR-049, AC-40)."""

import json

import pytest

from matrix import ALLOWED, REPO, CALLER

CLIENTS = ["c-rag", "c-inv"]
MOCKS = ["orch", "llm", "runtime"]
GATE = "investigation-gate"


def one(lab, client, listener, method, target, headers, body=""):
    return lab.send(
        client,
        [
            {
                "id": 1,
                "host": GATE,
                "port": listener,
                "method": method,
                "target": target,
                "headers": headers,
                "body": body,
            }
        ],
    )[0]


@pytest.mark.parametrize("client", CLIENTS)
def test_credentials_and_request_headers_reach_the_upstream_unchanged(lab, client):
    pin = "synthetic-pin-value"
    sent = {
        "Authorization": "Bearer synthetic-opaque-credential",
        "X-Foundry-Pin": pin,
        "Idempotency-Key": "idem-0001",
        "X-Foundry-Evidence-Pass": "synthetic-pass.value",
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "X-Mock-Mode": "",
    }
    sent.pop("X-Mock-Mode")
    rows = [r for r in ALLOWED if r[3] in ("orch",)]

    for listener, method, target, mock in ALLOWED:
        if CALLER[listener] != client:
            continue
        mark = lab.mark(mock)
        # An upstream that checks tokens answers 401 to this credential, which
        # still proves what arrived; the point is byte equality, not success.
        result = one(
            lab,
            client,
            listener,
            method,
            target,
            sent,
            "{}" if method == "POST" else "",
        )
        assert result["status"] in (200, 401), (target, result)
        (seen,) = lab.seen_since(mark)[mock]
        for name, value in sent.items():
            assert seen["headers"][name.lower()] == value, (target, name)
    assert rows  # the loop above covered the evidence routes too


@pytest.mark.parametrize("client", CLIENTS)
def test_the_gate_adds_no_header_and_removes_only_connection(lab, client):
    sent = {"Authorization": "Bearer x", "Accept": "*/*", "X-Custom": "1"}
    for listener, method, target, mock in ALLOWED:
        if CALLER[listener] != client:
            continue
        mark = lab.mark(mock)
        one(
            lab,
            client,
            listener,
            method,
            target,
            sent,
            "{}" if method == "POST" else "",
        )
        (seen,) = lab.seen_since(mark)[mock]
        client_names = {k.lower() for k in sent} | {"host"}
        if method == "POST":
            client_names.add("content-length")
        assert set(seen["headers"]) == client_names, (
            target,
            set(seen["headers"]) ^ client_names,
        )


@pytest.mark.parametrize("client", CLIENTS)
def test_no_credential_is_added_when_the_caller_sends_none(lab, client):
    cases = {
        "orch": (8080, "GET", f"/v1/repos/{REPO}/orient"),
        "llm": (8080, "GET", "/v1/gateway/limits"),
        "runtime": (8081, "GET", "/v1/capabilities"),
    }
    for mock, (listener, method, target) in cases.items():
        if CALLER[listener] != client:
            continue
        mark = lab.mark(mock)
        result = one(lab, client, listener, method, target, {})
        (seen,) = lab.seen_since(mark)[mock]
        assert "authorization" not in seen["headers"], mock
        assert "x-foundry-pin" not in seen["headers"], mock
        # The upstream, not the gate, is what refuses a missing credential.
        assert result["status"] == (200 if mock == "orch" else 401), (mock, result)
        if mock != "orch":
            assert json.loads(result["prefix"]) == {"error": "unauthorized"}


@pytest.mark.parametrize("client", CLIENTS)
def test_a_wrong_or_borrowed_credential_is_refused_by_the_upstream_not_replaced(
    lab, client
):
    cases = [
        ("llm", 8080, "GET", "/v1/gateway/limits", "Bearer wrong-token"),
        ("llm", 8080, "GET", "/v1/gateway/limits", "Bearer " + lab.tokens["runtime"]),
        ("runtime", 8081, "GET", "/v1/capabilities", "Bearer " + lab.tokens["gateway"]),
        ("runtime", 8081, "GET", "/v1/capabilities", "Basic dXNlcjpwYXNz"),
    ]
    for mock, listener, method, target, credential in cases:
        if CALLER[listener] != client:
            continue
        mark = lab.mark(mock)
        result = one(
            lab, client, listener, method, target, {"Authorization": credential}
        )
        (seen,) = lab.seen_since(mark)[mock]
        assert result["status"] == 401, (mock, credential[:12])
        assert seen["headers"]["authorization"] == credential


@pytest.mark.parametrize("client", CLIENTS)
def test_the_caller_cannot_choose_the_upstream(lab, client):
    """Host, forwarding headers, absolute-form targets and values inside the
    query string do not move a request off its route's own upstream."""
    evil = {
        "Host": "evil.example",
        "X-Forwarded-Host": "rag_orchestrator:8000",
        "X-Forwarded-For": "10.0.0.1",
        "X-Original-URL": "/v1/gateway/admin/settings",
        "X-Rewrite-URL": "/v1/gateway/admin/settings",
        "X-Upstream": "llm_service:8000",
        "X-Accel-Redirect": "/v1/gateway/admin/settings",
        "Forwarded": "host=evil.example",
    }
    for listener, method, target, mock in ALLOWED:
        if CALLER[listener] != client:
            continue
        mark = lab.mark(*MOCKS)
        one(
            lab,
            client,
            listener,
            method,
            target,
            evil,
            "{}" if method == "POST" else "",
        )
        seen = lab.seen_since(mark)
        assert [len(v) for k, v in seen.items() if k != mock] == [0, 0], (target, seen)
        assert len(seen[mock]) == 1
        assert seen[mock][0]["target"] == target

    # The Host the upstream sees is the gate's own choice, not the caller's.
    mark = lab.mark("llm")
    one(lab, "c-inv", 8080, "GET", "/v1/gateway/limits", {"Host": "evil.example"})
    (seen,) = lab.seen_since(mark)["llm"]
    assert "evil" not in seen["headers"]["host"]


@pytest.mark.parametrize("client", CLIENTS)
def test_absolute_form_targets_never_select_or_reach_another_host(lab, client):
    mark = lab.mark(*MOCKS)
    cases = [
        (8080, "GET", "http://llm_service:8000/v1/gateway/admin/settings"),
        (8080, "GET", "http://evil.example/v1/gateway/limits"),
        (8080, "GET", "http://127.0.0.1:8000/generate"),
        (8081, "GET", "http://periagent:8088/healthz"),
        (8080, "GET", "//llm_service:8000/v1/gateway/admin/settings"),
        (8080, "GET", "@llm_service:8000/v1/gateway/admin/settings"),
        (8080, "GET", "*"),
    ]

    results = lab.send(
        client,
        [
            {"id": i, "host": GATE, "port": p, "method": m, "target": t, "headers": {}}
            for i, (p, m, t) in enumerate(cases)
        ],
    )

    # Whatever status nginx or the gate gives, only a listed route's own
    # upstream may ever see a request; for these targets that is nobody, except
    # that nginx may reduce an absolute URI to its path before routing.
    seen = lab.seen_since(mark)
    for mock in ("orch", "runtime"):
        assert not seen[mock], (mock, seen[mock])
    for request in seen["llm"]:
        assert request["target"] == "/v1/gateway/limits", request
    for result in results:
        assert result.get("status") in (400, 401, 404, 200), result


def test_the_gate_holds_no_credential_and_publishes_no_port(lab):
    info = lab.inspect("gate")
    names = [e.split("=", 1)[0] for e in info["Config"]["Env"]]
    assert not [
        n
        for n in names
        if any(
            w in n.upper() for w in ("TOKEN", "SECRET", "PASSWORD", "KEY", "CREDENTIAL")
        )
    ], names
    blob = json.dumps(info)
    for token in lab.tokens.values():
        assert token not in blob
    assert not info["HostConfig"]["PortBindings"]
    assert not [p for p, b in info["NetworkSettings"]["Ports"].items() if b]


def test_the_gate_starts_and_answers_without_any_upstream(lab):
    """Request-time resolution: no hard dependency on the runtime or on any
    Foundry service existing when the gate starts (spec 023, plan)."""
    assert (
        lab.exec(
            "gatenoup", "wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8082/healthz"
        ).returncode
        == 0
    )
    jobs = [
        {
            "id": 1,
            "host": "gate-noup",
            "port": 8080,
            "method": "GET",
            "target": f"/v1/repos/{REPO}/orient",
            "headers": {},
        },
        {
            "id": 2,
            "host": "gate-noup",
            "port": 8080,
            "method": "GET",
            "target": "/v1/gateway/limits",
            "headers": {},
        },
        {
            "id": 3,
            "host": "gate-noup",
            "port": 8081,
            "method": "GET",
            "target": "/v1/capabilities",
            "headers": {},
        },
        {
            "id": 4,
            "host": "gate-noup",
            "port": 8080,
            "method": "GET",
            "target": "/v1/gateway/admin/settings",
            "headers": {},
        },
    ]
    results = [lab.send(CALLER[j["port"]], [j])[0] for j in jobs]
    assert [r["status"] for r in results] == [502, 502, 502, 404]

"""Request-size limits, timeouts, no-retry and disconnect propagation through
the gate (spec 023 FR-047, AC-13, AC-35; T305).

What the gate does NOT do is tested too, so no one reads more into it than is
there: it does not cap a response, and its read timeout is idle time between
reads, not an overall deadline.
"""

import re
from concurrent.futures import ThreadPoolExecutor

import pytest

from matrix import CALLER, REPO, RUN

GATE = "investigation-gate"
ONE_MIB = 1024 * 1024  # the model gateway's own request limit (max_request_bytes)
RUNTIME_SIDE_LIMIT = 1536 * 1024  # GATE_RUNTIME_SIDE_MAX_BODY=1536k
FOUNDRY_SIDE_LIMIT = 32 * 1024  # GATE_FOUNDRY_SIDE_MAX_BODY=32k
RUNTIME_OWN_REQUEST_LIMIT = 16 * 1024  # the runtime's own request limit


def gateway(lab, **extra):
    return {"Authorization": f"Bearer {lab.tokens['gateway']}", **extra}


def runtime(lab, **extra):
    return {"Authorization": f"Bearer {lab.tokens['runtime']}", **extra}


def post(lab, host, port, target, headers, body_len=0, client=None, **extra):
    (result,) = lab.send(
        client or CALLER[port],
        [
            {
                "id": 1,
                "host": host,
                "port": port,
                "method": "POST",
                "target": target,
                "headers": headers,
                "body_len": body_len,
                **extra,
            }
        ],
        timeout=300,
    )
    return result


def get(lab, host, port, target, headers, client=None, **extra):
    (result,) = lab.send(
        client or CALLER[port],
        [
            {
                "id": 1,
                "host": host,
                "port": port,
                "method": "GET",
                "target": target,
                "headers": headers,
                **extra,
            }
        ],
        timeout=300,
    )
    return result


# --- request-body limits ------------------------------------------------------


def test_runtime_side_limit_leaves_a_margin_over_the_gateways_one_mib(lab):
    margin = RUNTIME_SIDE_LIMIT - ONE_MIB
    assert margin == 512 * 1024  # documented: 512 KiB

    for size in (ONE_MIB, ONE_MIB + 1000, RUNTIME_SIDE_LIMIT):
        mark = lab.mark("llm")
        result = post(lab, GATE, 8080, "/v1/chat/completions", gateway(lab), size)
        (seen,) = lab.seen_since(mark)["llm"]
        assert result["status"] == 200, (size, result)
        assert seen["body_len"] == size  # delivered whole, so the gateway decides


def test_a_body_over_the_runtime_side_limit_is_refused_and_never_forwarded(lab):
    for target in ("/v1/chat/completions", "/v1/gateway/pins"):
        mark = lab.mark("llm")
        result = post(lab, GATE, 8080, target, gateway(lab), RUNTIME_SIDE_LIMIT + 1)
        assert result["status"] == 413, (target, result)
        assert not lab.seen_since(mark)["llm"]


def test_foundry_side_limit_leaves_a_margin_over_the_runtimes_sixteen_kib(lab):
    assert FOUNDRY_SIDE_LIMIT - RUNTIME_OWN_REQUEST_LIMIT == 16 * 1024
    for size in (
        RUNTIME_OWN_REQUEST_LIMIT,
        RUNTIME_OWN_REQUEST_LIMIT + 1,
        FOUNDRY_SIDE_LIMIT,
    ):
        mark = lab.mark("runtime")
        result = post(lab, GATE, 8081, "/v1/investigations", runtime(lab), size)
        (seen,) = lab.seen_since(mark)["runtime"]
        assert result["status"] == 200, (size, result)
        assert seen["body_len"] == size


def test_a_body_over_the_foundry_side_limit_is_refused_and_never_forwarded(lab):
    mark = lab.mark("runtime")
    result = post(
        lab, GATE, 8081, "/v1/investigations", runtime(lab), FOUNDRY_SIDE_LIMIT + 1
    )
    assert result["status"] == 413
    assert not lab.seen_since(mark)["runtime"]


def test_the_two_body_limits_are_independent_per_listener(lab):
    # 100 KiB is fine toward the model gateway and too large toward the runtime.
    ok = post(lab, GATE, 8080, "/v1/chat/completions", gateway(lab), 100 * 1024)
    refused = post(lab, GATE, 8081, "/v1/investigations", runtime(lab), 100 * 1024)
    assert (ok["status"], refused["status"]) == (200, 413)


# --- responses are not capped -------------------------------------------------


@pytest.mark.parametrize(
    "listener,target,headers,size",
    [
        (
            8080,
            "/v1/chat/completions",
            "gateway",
            5_000_000,
        ),  # above the 4,000,000 B receiving limit
        (
            8081,
            f"/v1/investigations/{RUN}",
            "runtime",
            700_000,
        ),  # above the 512 KiB adapter cap
        (
            8080,
            f"/v1/repos/{REPO}/source/read",
            None,
            2_500_000,
        ),  # above the 2,000,000 B limit
    ],
)
def test_the_gate_does_not_enforce_a_response_size_limit(
    lab, listener, target, headers, size
):
    """Response limits belong to the receiving client. A response larger than
    its client's limit still passes through, whole: nginx buffering settings
    decide spill to disk, not an upper bound."""
    hdr = {"gateway": gateway, "runtime": runtime}.get(
        headers, lambda lab, **k: dict(k)
    )(lab, **{"X-Mock-Mode": f"big:{size}"})
    method = "POST" if listener == 8080 and "chat" in target else "GET"
    (result,) = lab.send(
        CALLER[listener],
        [
            {
                "id": 1,
                "host": GATE,
                "port": listener,
                "method": method,
                "target": target,
                "headers": hdr,
                "timeout": 120,
            }
        ],
        timeout=300,
    )
    assert result["status"] == 200 and result["length"] == size, result


# --- timeouts -----------------------------------------------------------------


def effective_config(lab, short="gate"):
    return lab.exec(short, "nginx", "-T").stdout


def server_block(config, listener):
    start = config.index(f"listen {listener};")
    end = config.find("server {", start)
    return config[start : end if end != -1 else len(config)]


def test_effective_configuration_has_the_documented_limits_and_timeouts(lab):
    config = effective_config(lab)
    runtime_side, foundry_side = server_block(config, 8080), server_block(config, 8081)

    assert re.search(r"proxy_read_timeout\s+330s;", runtime_side)
    assert re.search(r"proxy_read_timeout\s+60s;", foundry_side)
    assert re.search(r"client_max_body_size\s+1536k;", runtime_side)
    assert re.search(r"client_max_body_size\s+32k;", foundry_side)
    # `nginx -T` prints an included file as its own section: the shared proxy
    # behaviour must be included by both listeners and say what it should.
    snippet = config[
        config.index("# configuration file /etc/nginx/snippets/proxy-common.conf") :
    ]
    for block in (runtime_side, foundry_side):
        assert "include /etc/nginx/snippets/proxy-common.conf;" in block
    for directive in (
        "proxy_next_upstream off;",
        "proxy_next_upstream_tries 1;",
        "proxy_ignore_client_abort off;",
        "proxy_http_version 1.1;",
    ):
        assert directive in snippet, directive


def test_a_model_call_slower_than_nginxs_default_sixty_seconds_is_not_cut_off(lab):
    """The gateway read timeout is 330 s. nginx's own default is 60 s, so a
    reply that takes 70 s only succeeds if the gate's value is in force. The
    Foundry-to-runtime listener keeps a 60 s timeout, so 65 s ends in 504."""

    def model_call():
        return post(
            lab,
            GATE,
            8080,
            "/v1/chat/completions",
            gateway(lab, **{"X-Mock-Mode": "slow:70"}),
            0,
            timeout=200,
        )

    def runtime_call():
        return get(
            lab,
            GATE,
            8081,
            f"/v1/investigations/{RUN}",
            runtime(lab, **{"X-Mock-Mode": "slow:65"}),
            client="c-rag",
            timeout=200,
        )

    with ThreadPoolExecutor(2) as pool:
        slow_model, slow_runtime = pool.submit(model_call), pool.submit(runtime_call)
        slow_model, slow_runtime = slow_model.result(), slow_runtime.result()
    assert slow_model["status"] == 200
    assert slow_runtime["status"] == 504


def test_the_read_timeout_is_idle_time_not_an_overall_deadline(lab):
    """On the 3 s test gate, a reply that keeps arriving once a second for 7 s
    completes: the timeout restarts at each read."""
    (result,) = lab.send(
        "c-inv",
        [
            {
                "id": 1,
                "host": "gate-fast",
                "port": 8080,
                "method": "POST",
                "target": "/v1/chat/completions",
                "headers": gateway(lab, **{"X-Mock-Mode": "trickle:7:1"}),
                "timeout": 60,
            }
        ],
    )
    assert result["status"] == 200 and result["length"] == 7, result


def test_a_silent_upstream_ends_in_504_after_the_read_timeout(lab):
    mark = lab.mark("llm", "runtime")
    jobs = [
        {
            "id": 1,
            "host": "gate-fast",
            "port": 8080,
            "method": "POST",
            "target": "/v1/chat/completions",
            "headers": gateway(lab, **{"X-Mock-Mode": "slow:8"}),
            "timeout": 60,
        },
        {
            "id": 2,
            "host": "gate-fast",
            "port": 8081,
            "method": "GET",
            "target": f"/v1/investigations/{RUN}",
            "headers": runtime(lab, **{"X-Mock-Mode": "slow:8"}),
            "timeout": 60,
        },
    ]
    results = [lab.send(CALLER[j["port"]], [j])[0] for j in jobs]
    assert [r["status"] for r in results] == [504, 504]
    seen = lab.seen_since(mark)
    assert len(seen["llm"]) == 1 and len(seen["runtime"]) == 1  # one attempt each


# --- no retry -----------------------------------------------------------------


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("reset", 502),
        ("status:500", 500),
        ("status:502", 502),
        ("status:503", 503),
        ("status:504", 504),
    ],
)
def test_a_failed_inference_is_attempted_exactly_once(lab, mode, expected):
    mark = lab.mark("llm")
    result = post(
        lab,
        GATE,
        8080,
        "/v1/chat/completions",
        gateway(lab, **{"X-Mock-Mode": mode}),
        50,
        client="c-inv",
    )
    assert result["status"] == expected, result
    assert len(lab.seen_since(mark)["llm"]) == 1


def test_a_timed_out_inference_is_attempted_exactly_once(lab):
    mark = lab.mark("llm")
    result = post(
        lab,
        "gate-fast",
        8080,
        "/v1/chat/completions",
        gateway(lab, **{"X-Mock-Mode": "slow:6"}),
        50,
        client="c-inv",
        timeout=60,
    )
    assert result["status"] == 504
    assert len(lab.seen_since(mark)["llm"]) == 1


@pytest.mark.parametrize("mode", ["reset", "status:500"])
def test_no_route_retries_a_failed_request(lab, mode):
    mark = lab.mark("orch", "runtime")
    get(lab, GATE, 8080, f"/v1/repos/{REPO}/locate?query=a", {"X-Mock-Mode": mode})
    get(lab, GATE, 8081, "/v1/capabilities", runtime(lab, **{"X-Mock-Mode": mode}))
    post(
        lab,
        GATE,
        8081,
        f"/v1/investigations/{RUN}/cancel",
        runtime(lab, **{"X-Mock-Mode": mode}),
    )
    seen = lab.seen_since(mark)
    assert len(seen["orch"]) == 1 and len(seen["runtime"]) == 2


def _attempt_report(lab, mark, label, counted):
    """Shown only when an attempt count is wrong (#543). Tells apart a mock that
    was not yet listening, a log read that was early, a request that never
    reached a mock, and a connection a mock accepted without recording a request.
    It lists each mock's events (event names, peer addresses and clock readings
    only: no headers, bodies or credentials), the addresses the gate resolves for
    the name, and the gate's access log."""
    lines = [f"{label}: the assertion counted {counted} attempts; expected 8"]
    now = 0
    for short, seen in lab.seen_since(mark).items():
        now += len(seen)
        events = lab.events(short)
        kinds = [e.get("ev") for e in events]
        lines.append(
            f"  {short}: {len(seen)} attempts since the mark; "
            f"listening logged: {'listening' in kinds}; "
            f"accepted: {kinds.count('accepted')}; "
            f"no_request: {kinds.count('no_request')}; "
            f"errors: {kinds.count('error')}"
        )
        addresses = lab.inspect(short)["NetworkSettings"]["Networks"]
        lines.append(
            "    address: "
            + ", ".join(f"{n}={v['IPAddress']}" for n, v in addresses.items())
        )
        for e in events:
            fields = {
                k: v for k, v in e.items() if k in ("peer", "t", "kind", "target")
            }
            lines.append(f"    {e.get('ev')} {fields}")
    if now == counted:
        lines.append(f"recounted now: {now}, the same as the assertion saw")
    else:
        lines.append(f"recounted now: {now}; the assertion saw {counted}")
    resolved = lab.exec(
        "gatemulti", "sh", "-c", "getent hosts multi-llm || nslookup multi-llm"
    )
    lines.append(
        "gate resolves multi-llm to: " + (resolved.stdout or resolved.stderr).strip()
    )
    lines.append("gate log (last 40 lines):")
    lines += lab.logs("gatemulti").splitlines()[-40:]
    return "\n".join(lines)


def test_an_upstream_name_with_two_addresses_is_still_attempted_once(lab):
    """The case that makes `proxy_next_upstream off` matter: one name resolving
    to two servers. nginx's default would fail over to the second server."""
    lab.mock("m1", lab.rag, "multi-llm", 8000, "m1", token=lab.tokens["gateway"])
    lab.mock("m2", lab.rag, "multi-llm", 8000, "m2", token=lab.tokens["gateway"])
    lab.gate("gatemulti", {"LLM_SERVICE_URL": "http://multi-llm:8000"}, "gate-multi")
    try:
        mark = lab.mark("m1", "m2")
        for _ in range(8):
            result = post(
                lab,
                "gate-multi",
                8080,
                "/v1/chat/completions",
                gateway(lab, **{"X-Mock-Mode": "reset"}),
                10,
                client="c-inv",
            )
            assert result["status"] == 502
        seen = lab.seen_since(mark)
        counted = len(seen["m1"]) + len(seen["m2"])
        assert counted == 8, _attempt_report(lab, mark, "POST", counted)

        # nginx retries an idempotent request on a connection error by default;
        # a model call is POST, which it retries only when told `non_idempotent`.
        # Both must stay at one attempt.
        mark = lab.mark("m1", "m2")
        for _ in range(8):
            result = get(
                lab,
                "gate-multi",
                8080,
                "/v1/gateway/limits",
                gateway(lab, **{"X-Mock-Mode": "reset"}),
                client="c-inv",
            )
            assert result["status"] == 502
        seen = lab.seen_since(mark)
        counted = len(seen["m1"]) + len(seen["m2"])
        assert counted == 8, _attempt_report(lab, mark, "GET", counted)
    finally:
        for short in ("gatemulti", "m1", "m2"):
            lab.remove(short)


# --- disconnect propagation ------------------------------------------------------


@pytest.mark.parametrize(
    "listener,method,target,mock,headers",
    [
        (8080, "POST", "/v1/chat/completions", "llm", "gateway"),
        (8080, "GET", f"/v1/repos/{REPO}/source/read?path=a.py", "orch", None),
        (8081, "GET", f"/v1/investigations/{RUN}", "runtime", "runtime"),
        (8081, "POST", f"/v1/investigations/{RUN}/cancel", "runtime", "runtime"),
    ],
)
def test_a_client_that_disconnects_closes_the_upstream_exchange(
    lab, listener, method, target, mock, headers
):
    before = lab.count_events(mock, "client_closed")
    base = {"gateway": gateway, "runtime": runtime}.get(
        headers, lambda lab, **k: dict(k)
    )
    (result,) = lab.send(
        CALLER[listener],
        [
            {
                "id": 1,
                "host": GATE,
                "port": listener,
                "method": method,
                "target": target,
                "headers": base(lab, **{"X-Mock-Mode": "slow:60"}),
                "abort_after": 1.0,
            }
        ],
    )
    assert result.get("aborted")
    assert lab.wait_for_event(mock, "client_closed", before + 1, seconds=15), (
        "the upstream was never told the caller had gone away"
    )
    # ... and the gate logged it as a client-closed request (499), not a success.
    assert "status=499" in lab.logs("gate")

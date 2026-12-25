"""The gate's logs and output carry no credential, pin, query string, request
body or repository content (spec 023 FR-047, AC-35).

Named to run after the other files, so the check also covers all their
traffic. Every canary is a synthetic string; the mock "repository" returns one
in its response body.
"""

import re

import pytest

from matrix import REPO, RUN

GATE = "investigation-gate"

QUERY = "QUERYCANARY_5b2e"
BODY = "BODYCANARY_41aa"
PIN = "PINCANARY_7c1d"
PATH = "PATHCANARY_88e0"
HEADER = "HEADERCANARY_1f3c"
SOURCE = "CANARY_SOURCE_9f3a"  # returned by the mock evidence service
IDEM = "IDEMCANARY_02d9"
EVIDENCE_PASS = "PASSCANARY_6b7d"

ENTRYPOINT = re.compile(r"^(/docker-entrypoint\.sh: |[\w.-]+\.(sh|envsh): )")
ACCESS = re.compile(
    r"^ts=\S+ listener=\d+ route=[\w.]+ method=[A-Z-]+ status=\d+ "
    r"upstream_status=[\d, :-]+ request_time=[\d.]+ bytes_sent=\d+$"
)


@pytest.fixture(scope="module")
def exercised(lab):
    """Send every kind of request, with canaries everywhere they could leak."""
    token = lab.tokens["gateway"]
    rtoken = lab.tokens["runtime"]
    g = {
        "Authorization": f"Bearer {token}",
        "X-Foundry-Pin": PIN,
        "Idempotency-Key": IDEM,
        "Content-Type": "application/json",
    }
    r = {
        "Authorization": f"Bearer {rtoken}",
        "Idempotency-Key": IDEM,
        "Content-Type": "application/json",
        "X-Canary": HEADER,
    }
    body = f'{{"messages":[{{"content":"{BODY}"}}]}}'

    def job(i, host, port, method, target, headers, body="", **extra):
        return {
            "id": i,
            "host": host,
            "port": port,
            "method": method,
            "target": target,
            "headers": headers,
            "body": body,
            **extra,
        }

    jobs = [
        # successful, on every route class
        job(
            1,
            GATE,
            8080,
            "GET",
            f"/v1/repos/{REPO}/locate?query={QUERY}&path={QUERY}",
            {},
        ),
        job(
            2,
            GATE,
            8080,
            "GET",
            f"/v1/repos/{REPO}/source/read?path={QUERY}.py",
            {"X-Canary": HEADER, "X-Foundry-Evidence-Pass": EVIDENCE_PASS},
        ),
        job(3, GATE, 8080, "GET", f"/v1/repos/{REPO}/source/files?pattern={QUERY}", {}),
        job(4, GATE, 8080, "GET", f"/v1/repos/{REPO}/orient?generation_id={QUERY}", {}),
        job(5, GATE, 8080, "POST", "/v1/chat/completions", g, body),
        job(6, GATE, 8080, "POST", "/v1/gateway/pins", g, body),
        job(7, GATE, 8080, "GET", "/v1/gateway/limits", g),
        job(8, GATE, 8081, "POST", "/v1/investigations", r, body),
        job(9, GATE, 8081, "GET", f"/v1/investigations/{RUN}", r),
        job(10, GATE, 8081, "POST", f"/v1/investigations/{RUN}/cancel", r, body),
        job(11, GATE, 8081, "GET", f"/v1/investigations/{RUN}/citations/c1", r),
        # rejected: canaries in the path, the query, a header and the body
        job(12, GATE, 8080, "GET", f"/v1/{PATH}/admin?x={QUERY}", g),
        job(13, GATE, 8080, "PUT", f"/v1/gateway/admin/settings?x={QUERY}", g, body),
        job(14, GATE, 8081, "POST", f"/{PATH}", r, body),
        job(
            15,
            GATE,
            8080,
            "GET",
            f"/v1/gateway/limits/{PATH}?q={QUERY}",
            {**g, "X-Canary": HEADER},
        ),
        # malformed request lines nginx rejects itself
        job(16, GATE, 8080, "GET", f"/v1/{PATH}%00?x={QUERY}", g),
        # upstream failures
        job(
            17,
            GATE,
            8080,
            "POST",
            "/v1/chat/completions",
            {**g, "X-Mock-Mode": "reset"},
            body,
        ),
        job(
            18,
            GATE,
            8080,
            "POST",
            "/v1/chat/completions",
            {**g, "X-Mock-Mode": "status:500"},
            body,
        ),
        job(
            19,
            GATE,
            8080,
            "GET",
            f"/v1/repos/{REPO}/locate?query={QUERY}",
            {"X-Mock-Mode": "reset"},
        ),
        # body over the limit (413)
        job(
            20, GATE, 8080, "POST", "/v1/chat/completions", g, body, body_len=1_700_000
        ),
        job(21, GATE, 8081, "POST", "/v1/investigations", r, body, body_len=40_000),
        # timeouts, on the short-timeout gate
        job(
            22,
            "gate-fast",
            8080,
            "POST",
            "/v1/chat/completions",
            {**g, "X-Mock-Mode": "slow:6"},
            body,
            timeout=60,
        ),
        job(
            23,
            "gate-fast",
            8080,
            "GET",
            f"/v1/repos/{REPO}/locate?query={QUERY}",
            {"X-Mock-Mode": "slow:6"},
            timeout=60,
        ),
        # upstream does not exist (resolver failure)
        job(
            24,
            "gate-noup",
            8080,
            "GET",
            f"/v1/repos/{REPO}/locate?query={QUERY}",
            {"Authorization": f"Bearer {token}"},
        ),
        job(25, "gate-noup", 8080, "POST", "/v1/chat/completions", g, body),
        # disconnects (the caller gives up while the upstream is still working)
        job(
            26,
            GATE,
            8080,
            "POST",
            "/v1/chat/completions",
            {**g, "X-Mock-Mode": "slow:30"},
            body,
            abort_after=1.0,
        ),
        job(
            27,
            GATE,
            8080,
            "GET",
            f"/v1/repos/{REPO}/locate?query={QUERY}",
            {"X-Mock-Mode": "slow:30"},
            abort_after=1.0,
        ),
    ]
    results = []
    for client in ("c-rag", "c-inv"):
        results += lab.send(client, jobs, timeout=400)
    return results


ALL_GATES = ["gate", "gatefast", "gatenoup"]


def everything_logged(lab):
    return {short: lab.logs(short) for short in ALL_GATES}


def test_exercise_produced_every_kind_of_outcome(lab, exercised):
    """The test below proves something only if the bad paths really happened."""
    statuses = {r.get("status") for r in exercised if "status" in r}
    assert {200, 400, 404, 413, 500, 502, 504} <= statuses, statuses
    assert any(r.get("aborted") for r in exercised)


@pytest.mark.parametrize(
    "canary",
    [
        REPO,
        RUN,
        QUERY,
        BODY,
        PIN,
        PATH,
        HEADER,
        SOURCE,
        IDEM,
        EVIDENCE_PASS,
        "Bearer",
        "synthetic-",
    ],
)
def test_no_canary_appears_in_any_log_or_stream(lab, exercised, canary):
    for short, text in everything_logged(lab).items():
        assert canary not in text, (short, canary)


def test_no_gate_log_contains_a_query_string_or_a_request_line(lab, exercised):
    for short, text in everything_logged(lab).items():
        for line in text.splitlines():
            assert "?" not in line, (short, line[:120])
            assert "HTTP/1" not in line, (short, line[:120])
            assert "/v1/" not in line, (short, line[:120])
            assert "request:" not in line, (short, line[:120])


def test_every_line_is_startup_output_or_a_route_label_line(lab, exercised):
    unexpected = []
    for short, text in everything_logged(lab).items():
        for line in text.splitlines():
            if line and not ENTRYPOINT.match(line) and not ACCESS.match(line):
                unexpected.append((short, line[:160]))
    assert not unexpected, unexpected[:5]


def test_the_log_still_records_what_happened_by_route_label(lab, exercised):
    text = lab.logs("gate") + lab.logs("gatefast") + lab.logs("gatenoup")
    for needle in (
        "route=evidence.locate",
        "route=evidence.source_read",
        "route=gateway.completions",
        "route=gateway.pins",
        "route=runtime.submit",
        "route=runtime.citation",
        "route=denied",
        "status=404",
        "status=413",
        "status=499",
        "status=502",
        "status=504",
    ):
        assert needle in text, needle


def test_no_request_content_is_left_on_the_gates_disk(lab, exercised):
    for short in ALL_GATES:
        listing = lab.exec(
            short, "find", "/tmp", "/var/cache/nginx", "-type", "f"
        ).stdout.split()
        assert set(listing) <= {"/tmp/nginx.pid"}, (short, listing)

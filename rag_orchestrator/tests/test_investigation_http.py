# rag_orchestrator/tests/test_investigation_http.py
"""
Issue #439: the HTTP adapter to the investigation service. The service is
replaced by an httpx mock transport that answers with bodies shaped as the
service's contract (see tests/contracts/investigation_consumer.json)
describes. One connection cleanup test uses a disposable loopback server.
No external service or model.
"""

import asyncio
import gzip
import json
import logging
import re
import zlib
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from investigation_bodies import (
    ALIAS,
    GEN,
    OTHER,
    REPO,
    RUN,
    active,
    citation,
    completed,
    error,
    rejected,
)

from src.api.v1 import product_investigate, product_routes
from src.api.v1.main import app
from src.core import config, investigation, investigation_http
from src.core.investigation import (
    BackendBusy,
    BackendRefused,
    BackendUnavailable,
    CitationNotFound,
)
from src.core.investigation_http import MAX_RESPONSE_BYTES, HttpInvestigationBackend

pytestmark = pytest.mark.unit

TOKEN = "tok-SECRET-9f3a"
HOST = "investigation.internal.example"
SECRET = "run-secret"


class Service:
    """A scripted investigation service."""

    def __init__(self):
        self.requests = []
        self.routes = {}

    def on(self, method, path, status, body=None, headers=None):
        self.routes[(method, path)] = (status, body, headers)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = (request.method, request.url.path)
        if key not in self.routes:
            return httpx.Response(404, json=error("run_not_found"))
        status, body, headers = self.routes[key]
        if callable(body):
            body = body(request)
        if isinstance(body, bytes):
            return httpx.Response(status, content=body, headers=headers)
        return httpx.Response(status, json=body, headers=headers)


def backend(service):
    return HttpInvestigationBackend(
        f"https://{HOST}/", TOKEN, ALIAS, transport=httpx.MockTransport(service)
    )


def run(coro):
    return asyncio.run(coro)


def _own_log(caplog) -> str:
    """What Foundry's adapter logged. The httpx library separately logs each
    request URL at INFO, as it does for every service call in the orchestrator,
    so only the adapter's own records are asserted here."""
    return " | ".join(
        r.getMessage()
        for r in caplog.records
        if r.name == "src.core.investigation_http"
    )


# --- submit ---


def test_submit_sends_the_documented_request():
    svc = Service()
    svc.on("POST", "/v1/investigations", 202, {"run_id": RUN, "status": "queued"})
    got = run(backend(svc).submit(REPO, GEN, "Where is reset?"))
    assert got == RUN
    (request,) = svc.requests
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert re.fullmatch(r"[!-~]{1,128}", request.headers["idempotency-key"])
    assert json.loads(request.content) == {
        "repo_id": REPO,
        "question": "Where is reset?",
        "model_alias": ALIAS,
        "expected_generation_id": GEN,
        "llm_endpoint": "foundry",
    }
    assert request.url.path == "/v1/investigations"


def test_every_submit_uses_a_fresh_idempotency_key():
    svc = Service()
    svc.on("POST", "/v1/investigations", 202, {"run_id": RUN, "status": "queued"})
    b = backend(svc)
    run(b.submit(REPO, GEN, "q"))
    run(b.submit(REPO, GEN, "q"))
    keys = {r.headers["idempotency-key"] for r in svc.requests}
    assert len(keys) == 2


def test_a_replayed_run_is_accepted():
    svc = Service()
    svc.on("POST", "/v1/investigations", 200, {"run_id": RUN, "status": "running"})
    assert run(backend(svc).submit(REPO, GEN, "q")) == RUN


@pytest.mark.parametrize(
    "status, code, exc",
    [
        (409, "run_in_progress", BackendBusy),
        (409, "run_authorization_used", BackendRefused),
        (422, "unavailable_selection", BackendRefused),
        (409, "idempotency_conflict", BackendUnavailable),
        (401, "unauthorized", BackendUnavailable),
        (413, "request_too_large", BackendUnavailable),
        (422, "invalid_request", BackendUnavailable),
        (422, "a_code_added_later", BackendUnavailable),
        (500, "", BackendUnavailable),
    ],
)
def test_submit_errors_map_to_foundry_exceptions(status, code, exc):
    svc = Service()
    svc.on("POST", "/v1/investigations", status, error(code))
    with pytest.raises(exc):
        run(backend(svc).submit(REPO, GEN, "q"))


def test_a_malformed_submit_response_is_refused():
    svc = Service()
    svc.on("POST", "/v1/investigations", 202, {"status": "queued"})
    with pytest.raises(BackendUnavailable):
        run(backend(svc).submit(REPO, GEN, "q"))
    svc.on(
        "POST", "/v1/investigations", 202, {"run_id": "not-a-uuid", "status": "queued"}
    )
    with pytest.raises(BackendUnavailable):
        run(backend(svc).submit(REPO, GEN, "q"))


# --- status ---


@pytest.mark.parametrize("state", ["queued", "running"])
def test_queued_and_running_are_running(state):
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, active(state))
    got = run(backend(svc).status(RUN))
    assert got.state == "running" and got.evidence_mode == "live"


def test_completed_run_is_converted_to_foundry_types():
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, completed())
    got = run(backend(svc).status(RUN))
    assert got.state == "finished" and got.completion == "partial"
    assert got.stop_reason == "repeated_action"
    assert got.observed_generation_id == GEN
    assert got.open_gaps == ["email template not read"]
    assert got.limitations == ["one file read"]
    (finding,) = got.findings
    (ev,) = finding.evidence
    assert (ev.path, ev.start_line, ev.end_line) == ("app/auth.py", 10, 14)
    assert (ev.repo_id, ev.generation_id, ev.citation_id) == (REPO, GEN, "c1")


def test_unsupported_statements_and_rejected_citations_are_not_hidden():
    body = completed()
    body["answer"]["unsupported"] = [
        {"statement": "It also sends mail.", "reasons": ["not read", "no citation"]}
    ]
    body["answer"]["rejected_citations"] = [
        {
            "finding_statement": "x",
            "reference": {"read": 0, "start_line": 1, "end_line": 2},
            "reason": "mismatch",
        }
    ]
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, body)
    got = run(backend(svc).status(RUN))
    assert any("It also sends mail." in g and "not read" in g for g in got.open_gaps)
    assert any("1 citation(s) were rejected" in n for n in got.limitations)


@pytest.mark.parametrize(
    "body, state, code",
    [
        (
            active("failed", failure={"code": "worker_timeout"}),
            "failed",
            "worker_timeout",
        ),
        (
            active("failed", failure={"code": "llm_unavailable"}),
            "failed",
            "llm_unavailable",
        ),
        (active("failed", failure={"code": "<b>not a code</b>"}), "failed", "unknown"),
        (active("cancelled"), "cancelled", None),
    ],
)
def test_failed_and_cancelled_runs_are_states_not_errors(body, state, code):
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, body)
    got = run(backend(svc).status(RUN))
    assert (got.state, got.failure_code, got.repo_id) == (state, code, REPO)


def test_rejected_citations_keep_their_statement_and_reason():
    body = completed()
    body["answer"]["rejected_citations"] = [rejected()]
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, body)
    (item,) = run(backend(svc).status(RUN)).rejected_citations
    assert item.statement == "Mail is sent by auth.py."
    assert item.reason == "the cited lines were not read"


def test_the_repository_of_the_run_and_of_its_provenance_are_reported():
    body = completed()
    body["provenance"]["repo_id"] = OTHER
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, body)
    got = run(backend(svc).status(RUN))
    assert (got.repo_id, got.provenance_repo_id) == (REPO, OTHER)


# --- refusals ---


def _refusal(status, code, **detail):
    svc = Service()
    svc.on("POST", "/v1/investigations", status, error(code, "THEIR TEXT", **detail))
    with pytest.raises(BackendRefused) as caught:
        run(backend(svc).submit(REPO, GEN, "q"))
    assert "THEIR TEXT" not in caught.value.message
    return caught.value.message


@pytest.mark.parametrize(
    "detail, says",
    [
        ({"field": "model_alias"}, "cannot use the configured model connection"),
        ({"field": "repo_id"}, "not configured to investigate this repository"),
        ({}, "refused this selection"),
        ({"field": "llm_endpoint"}, "No model gateway is configured"),
        ({"field": "something_new"}, "refused this selection"),
        ({"field": 7}, "refused this selection"),
    ],
)
def test_unavailable_selection_is_reported_by_its_field(detail, says):
    assert says in _refusal(422, "unavailable_selection", **detail)


def test_a_selection_refusal_with_no_field_is_never_called_a_repository_problem():
    message = _refusal(422, "unavailable_selection")
    assert "repository" not in message
    assert "THEIR TEXT" not in message


def test_the_gateway_message_is_foundrys_own_wording():
    assert _refusal(422, "unavailable_selection", field="llm_endpoint") == (
        "No model gateway is configured for the investigation service."
    )


@pytest.mark.parametrize(
    "code", ["invalid_setting", "over_ceiling", "unsupported_setting"]
)
def test_a_refused_setting_names_only_what_foundry_knows(code):
    known = _refusal(422, code, field="wall_seconds", limit=300)
    assert "wall_seconds" in known and "300" in known
    assert "[10, 300]" not in known
    assert "10 to 300" in _refusal(422, code, field="max_tokens", limit=[10, 300])
    assert "1.5" in _refusal(422, code, field="max_cost_usd", limit="1.5")
    unknown = _refusal(422, code, field="<script>", limit="<script>")
    assert "<script>" not in unknown
    assert "json" not in _refusal(422, code, field="action_mode", limit=["json"])


@pytest.mark.parametrize(
    "status, code, says",
    [
        (503, "llm_unavailable", "model gateway is unavailable"),
        (503, "ceilings_unavailable", "could not apply its limits"),
        (500, "ceilings_unavailable", "could not apply its limits"),
        (409, "idempotency_conflict", "different submission"),
    ],
)
def test_other_refusals_have_their_own_message(status, code, says):
    assert says in _refusal(status, code)


def test_unknown_values_are_tolerated():
    body = completed()
    body["answer"]["completion"] = "a_value_added_later"
    body["answer"]["stop_reason"] = "a_reason_added_later"
    body["a_new_top_level_field"] = {"x": 1}
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, body)
    got = run(backend(svc).status(RUN))
    assert got.completion == "a_value_added_later"
    assert got.stop_reason == "a_reason_added_later"


def test_fixture_runs_keep_their_label():
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, completed(evidence_mode="fixture"))
    assert run(backend(svc).status(RUN)).evidence_mode == "fixture"


@pytest.mark.parametrize(
    "body",
    [
        completed(evidence_mode="something_else"),
        {**completed(), "provenance": None},
        {**completed(), "answer": None},
        {**active(), "status": "a_status_added_later"},
        {"status": "completed"},
    ],
)
def test_unexpected_status_bodies_are_refused(body):
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, body)
    with pytest.raises(BackendUnavailable):
        run(backend(svc).status(RUN))


def test_status_rejects_a_run_id_that_is_not_a_uuid_before_any_request():
    svc = Service()
    for bad in ("../../admin", "x", RUN + "/citations", ""):
        with pytest.raises(BackendUnavailable):
            run(backend(svc).status(bad))
    assert svc.requests == []


# --- citations ---


def test_citation_returns_the_recorded_text():
    svc = Service()
    svc.on(
        "GET",
        f"/v1/investigations/{RUN}/citations/c1",
        200,
        {"citation": citation(), "text": "def reset():\n", "evidence_mode": "live"},
    )
    got = run(backend(svc).citation(RUN, "c1"))
    assert (got.generation_id, got.start_line, got.end_line) == (GEN, 10, 14)
    assert got.text == "def reset():\n"


def test_citation_ids_are_encoded_into_the_path():
    svc = Service()
    svc.on(
        "GET",
        f"/v1/investigations/{RUN}/citations/a/b",
        404,
        error("citation_not_found"),
    )
    with pytest.raises(CitationNotFound):
        run(backend(svc).citation(RUN, "a/b"))
    assert svc.requests[0].url.raw_path.endswith(b"/citations/a%2Fb")


@pytest.mark.parametrize(
    "status, code, exc",
    [
        (404, "citation_not_found", CitationNotFound),
        (404, "run_not_found", BackendUnavailable),
        (409, "run_not_ready", BackendUnavailable),
        (500, "citation_integrity_error", BackendUnavailable),
    ],
)
def test_citation_errors(status, code, exc):
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}/citations/c1", status, error(code))
    with pytest.raises(exc):
        run(backend(svc).citation(RUN, "c1"))


# --- transport safety ---


class ObservedStream(httpx.AsyncByteStream):
    """A lazy body. A read past the stopping point fails the test immediately."""

    def __init__(self, chunks, *, guard_tail=False):
        self.chunks = chunks
        self.guard_tail = guard_tail
        self.delivered = 0
        self.closes = 0
        self.requests: list[httpx.Request] = []

    async def __aiter__(self):
        for chunk in self.chunks:
            self.delivered += len(chunk)
            yield chunk
        if self.guard_tail:
            pytest.fail("adapter continued reading after it should have stopped")

    async def aclose(self):
        await asyncio.sleep(0)
        self.closes += 1

    def client(self, status=202, headers=None):
        def respond(request):
            self.requests.append(request)
            return httpx.Response(status, headers=headers, stream=self)

        return backend(respond)

    def assert_closed_once(self):
        assert len(self.requests) == self.closes == 1


SUBMITTED = json.dumps({"run_id": RUN}).encode()


@pytest.mark.parametrize("size", [MAX_RESPONSE_BYTES - 1, MAX_RESPONSE_BYTES])
def test_streamed_boundary_is_accepted(size):
    stream = ObservedStream([SUBMITTED, b" " * (size - len(SUBMITTED))])
    client = stream.client(headers={"Content-Length": str(size)})
    assert run(client.submit(REPO, GEN, "q")) == RUN
    assert stream.delivered == size
    stream.assert_closed_once()
    assert stream.requests[0].headers["accept-encoding"] == "identity"


@pytest.mark.parametrize("status", [202, 409, 503])
@pytest.mark.parametrize(
    "headers", [{}, {"Transfer-Encoding": "chunked"}, {"Content-Length": "1"}]
)
def test_stream_stops_at_first_excess_byte(status, headers):
    stream = ObservedStream([b"x" * 8192] * 64 + [b"!"], guard_tail=True)
    with pytest.raises(BackendUnavailable, match="response was too large"):
        run(stream.client(status, headers).submit(REPO, GEN, "q"))
    assert stream.delivered == MAX_RESPONSE_BYTES + 1
    stream.assert_closed_once()


def test_declared_overflow_closes_before_reading():
    stream = ObservedStream([], guard_tail=True)
    headers = {"Content-Length": str(MAX_RESPONSE_BYTES + 1)}
    with pytest.raises(BackendUnavailable, match="response was too large"):
        run(stream.client(200, headers).status(RUN))
    stream.assert_closed_once()
    assert stream.delivered == 0


@pytest.mark.parametrize("length", ["0", "900", "-1", "bad", "10, 20"])
def test_wrong_framing_refuses_even_parseable_json(length):
    stream = ObservedStream([SUBMITTED])
    with pytest.raises(BackendUnavailable):
        run(stream.client(headers={"Content-Length": length}).submit(REPO, GEN, "q"))
    stream.assert_closed_once()


@pytest.mark.parametrize(
    "encoding,compress", [("gzip", gzip.compress), ("deflate", zlib.compress)]
)
def test_decoded_boundary_and_split_trailer(encoding, compress):
    wire = compress(SUBMITTED.ljust(MAX_RESPONSE_BYTES))
    stream = ObservedStream([wire[:1], wire[1:-4], wire[-4:]])
    headers = {"Content-Encoding": encoding, "Content-Length": str(len(wire))}
    assert run(stream.client(headers=headers).submit(REPO, GEN, "q")) == RUN
    stream.assert_closed_once()


def test_decompression_budget_limits_the_decoder_itself(monkeypatch):
    # Eight MiB of expansion in one small wire chunk. Check the allocation
    # limit passed into zlib, even if a later length check would also reject.
    wire = gzip.compress(b"x" * (16 * MAX_RESPONSE_BYTES))
    factory = zlib.decompressobj
    observations = []

    class DecoderProbe:
        def __init__(self, *args, **kwargs):
            self.inner = factory(*args, **kwargs)

        def decompress(self, data, max_length=0):
            assert 0 < max_length <= MAX_RESPONSE_BYTES + 1
            output = self.inner.decompress(data, max_length)
            observations.append((max_length, len(output)))
            return output

        def __getattr__(self, name):
            return getattr(self.inner, name)

    monkeypatch.setattr(zlib, "decompressobj", DecoderProbe)
    stream = ObservedStream([wire], guard_tail=True)
    headers = {"Content-Encoding": "gzip", "Content-Length": str(len(wire))}
    with pytest.raises(BackendUnavailable, match="response was too large"):
        run(stream.client(503, headers).submit(REPO, GEN, "q"))
    assert observations == [(MAX_RESPONSE_BYTES + 1, MAX_RESPONSE_BYTES + 1)]
    stream.assert_closed_once()


def test_compression_overflow_after_exactly_full_buffer():
    compressor = zlib.compressobj(wbits=zlib.MAX_WBITS | 16)
    first = compressor.compress(SUBMITTED.ljust(MAX_RESPONSE_BYTES))
    first += compressor.flush(zlib.Z_SYNC_FLUSH)
    last = compressor.compress(b"!") + compressor.flush()
    stream = ObservedStream([first, last], guard_tail=True)
    with pytest.raises(BackendUnavailable, match="response was too large"):
        run(stream.client(headers={"Content-Encoding": "gzip"}).submit(REPO, GEN, "q"))
    stream.assert_closed_once()


@pytest.mark.parametrize(
    "body",
    [
        gzip.compress(SUBMITTED)[:-1],
        gzip.compress(SUBMITTED) + b"junk",
        gzip.compress(SUBMITTED) * 2,
        b"invalid",
    ],
)
def test_invalid_or_incomplete_gzip_is_never_parsed(body):
    stream = ObservedStream([body])
    with pytest.raises(BackendUnavailable):
        run(stream.client(headers={"Content-Encoding": "gzip"}).submit(REPO, GEN, "q"))
    stream.assert_closed_once()


@pytest.mark.parametrize("coding", ["br", "gzip, deflate", "unknown"])
def test_unsupported_content_encoding_fails_before_read(coding):
    stream = ObservedStream([], guard_tail=True)
    with pytest.raises(BackendUnavailable):
        run(stream.client(headers={"Content-Encoding": coding}).submit(REPO, GEN, "q"))
    stream.assert_closed_once()


def test_streamed_error_keeps_translation_and_discards_private_details(caplog):
    body = json.dumps(
        {"detail": {"code": "run_in_progress", "message": TOKEN}}
    ).encode()
    stream = ObservedStream([gzip.compress(body)])
    with pytest.raises(BackendBusy):
        run(stream.client(409, {"Content-Encoding": "gzip"}).submit(REPO, GEN, "q"))
    assert TOKEN not in _own_log(caplog)
    stream.assert_closed_once()


def test_premature_eof_after_valid_prefix_is_unavailable(caplog):
    def interrupted():
        yield SUBMITTED
        raise httpx.RemoteProtocolError(f"incomplete response {HOST} {TOKEN}")

    stream = ObservedStream(interrupted())
    with pytest.raises(BackendUnavailable, match="unreachable") as caught:
        run(stream.client().submit(REPO, GEN, "q"))
    assert all(
        secret not in str(caught.value) + _own_log(caplog) for secret in (HOST, TOKEN)
    )
    stream.assert_closed_once()


class Trickle(ObservedStream):
    def __init__(self):
        super().__init__([])
        self.started = asyncio.Event()

    async def __aiter__(self):
        self.started.set()
        while True:
            self.delivered += 1
            yield b" "
            await asyncio.sleep(0.005)


def test_overall_deadline_interrupts_continuous_progress(monkeypatch):
    monkeypatch.setattr(
        investigation_http,
        "get_settings",
        lambda: SimpleNamespace(INVESTIGATE_DEADLINE_SECONDS=0.15),
    )
    stream = Trickle()
    with pytest.raises(BackendUnavailable, match="unreachable"):
        run(asyncio.wait_for(stream.client(200).status(RUN), timeout=2))
    assert stream.delivered > 1
    stream.assert_closed_once()


def test_cancellation_propagates_after_stream_cleanup():
    async def cancel():
        stream = Trickle()
        task = asyncio.create_task(stream.client(200).citation(RUN, "c1"))
        await asyncio.wait_for(stream.started.wait(), timeout=2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        stream.assert_closed_once()

    run(cancel())


def test_chunked_overflow_closes_the_connection_before_final_chunk():
    """Exercise HTTP/1.1 framing and prove the peer sees EOF without draining."""

    async def exercise():
        connected = asyncio.get_running_loop().create_future()

        def accept(reader, writer):
            connected.set_result((reader, writer))

        async with await asyncio.start_server(accept, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            client = HttpInvestigationBackend(
                f"http://127.0.0.1:{port}",
                TOKEN,
                ALIAS,
                transport=httpx.AsyncHTTPTransport(retries=0),
            )
            task = asyncio.create_task(client.status(RUN))
            reader, writer = await connected
            try:
                await reader.readuntil(b"\r\n\r\n")
                writer.write(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n")
                for _ in range(8):
                    writer.write(b"10000\r\n" + b"x" * 65536 + b"\r\n")
                writer.write(b"1\r\n!\r\n")
                await writer.drain()
                # Deliberately withhold the terminating zero-length chunk.
                with pytest.raises(BackendUnavailable, match="response was too large"):
                    await task
                assert await reader.read(1) == b""
            finally:
                writer.close()
                await writer.wait_closed()

    run(asyncio.wait_for(exercise(), timeout=5))


def test_unreachable_service_is_unavailable_and_leaks_nothing(caplog):
    def refuse(request):
        raise httpx.ConnectError(f"cannot reach https://{HOST} with {TOKEN}")

    b = HttpInvestigationBackend(
        f"https://{HOST}", TOKEN, ALIAS, transport=httpx.MockTransport(refuse)
    )
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(BackendUnavailable) as caught:
            run(b.submit(REPO, GEN, "q"))
    assert HOST not in str(caught.value) and TOKEN not in str(caught.value)
    assert _own_log(caplog) == "" or (
        HOST not in _own_log(caplog) and TOKEN not in _own_log(caplog)
    )


def test_non_success_responses_leak_nothing(caplog):
    svc = Service()
    svc.on(
        "POST",
        "/v1/investigations",
        500,
        {"detail": {"code": TOKEN, "message": f"{HOST} {TOKEN}"}},
    )
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(BackendUnavailable) as caught:
            run(backend(svc).submit(REPO, GEN, "q"))
    assert HOST not in str(caught.value) and TOKEN not in str(caught.value)
    own = _own_log(caplog)
    assert own and HOST not in own and TOKEN not in own


def test_oversized_and_non_json_responses_are_refused():
    svc = Service()
    svc.on("GET", f"/v1/investigations/{RUN}", 200, b"x" * (MAX_RESPONSE_BYTES + 1))
    with pytest.raises(BackendUnavailable):
        run(backend(svc).status(RUN))
    svc.on("GET", f"/v1/investigations/{RUN}", 200, b"<html>502</html>")
    with pytest.raises(BackendUnavailable):
        run(backend(svc).status(RUN))
    svc.on("GET", f"/v1/investigations/{RUN}", 200, [1, 2, 3])
    with pytest.raises(BackendUnavailable):
        run(backend(svc).status(RUN))


def test_repr_and_construction_do_not_expose_the_address_or_token():
    b = backend(Service())
    assert HOST not in repr(b) and TOKEN not in repr(b)
    with pytest.raises(ValueError):
        HttpInvestigationBackend("ftp://example", TOKEN, ALIAS)
    with pytest.raises(ValueError):
        HttpInvestigationBackend("investigation.internal", TOKEN, ALIAS)


# --- backend selection ---


@pytest.mark.parametrize(
    "env, expected",
    [
        ({}, False),
        ({"INVESTIGATION_SERVICE_URL": "https://h"}, False),
        (
            {
                "INVESTIGATION_SERVICE_URL": "https://h",
                "INVESTIGATION_SERVICE_TOKEN": "t",
            },
            True,
        ),
        (
            {
                "INVESTIGATION_SERVICE_URL": "https://h",
                "INVESTIGATION_SERVICE_TOKEN": "t",
                "INVESTIGATION_MODEL_ALIAS": "a",
            },
            True,
        ),
    ],
)
def test_http_backend_needs_url_token_and_accepts_optional_legacy_alias(
    monkeypatch, env, expected
):
    for key in (
        "INVESTIGATION_SERVICE_URL",
        "INVESTIGATION_SERVICE_TOKEN",
        "INVESTIGATION_MODEL_ALIAS",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("INVESTIGATE_BACKEND", "http")
    monkeypatch.setenv("INVESTIGATE_RUN_SECRET", "s")
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    config.reset_settings_cache()
    try:
        got = investigation.get_backend()
        assert (got is not None) is expected
        if got is not None:
            assert isinstance(got, HttpInvestigationBackend)
    finally:
        config.reset_settings_cache()


# --- through the product routes ---


@pytest.fixture
def product(monkeypatch):
    state = SimpleNamespace(current=GEN, service=Service())

    async def current(repo_id):
        return state.current

    monkeypatch.setattr(product_routes, "_current_generation", current)
    monkeypatch.setattr(
        product_investigate, "get_backend", lambda: backend(state.service)
    )
    monkeypatch.setattr(
        product_investigate,
        "get_settings",
        lambda: SimpleNamespace(
            INVESTIGATE_RUN_SECRET=SECRET, INVESTIGATE_DEADLINE_SECONDS=5
        ),
    )
    state.client = TestClient(app)
    return state


def _start(product):
    product.service.on(
        "POST", "/v1/investigations", 202, {"run_id": RUN, "status": "queued"}
    )
    r = product.client.post(
        f"/v1/product/repos/{REPO}/investigations",
        json={"question": "Where is reset?", "generation_id": GEN},
    )
    assert r.status_code == 200, r.text
    return r.json()["run_id"]


def _poll(product, run_id):
    return product.client.get(f"/v1/product/repos/{REPO}/investigations/{run_id}")


def test_end_to_end_start_poll_and_recorded_excerpt(product):
    run_id = _start(product)
    product.service.on("GET", f"/v1/investigations/{RUN}", 200, completed())
    body = _poll(product, run_id).json()
    assert body["status"] == "finished" and body["outcome"] == "partial"
    (finding,) = body["findings"]
    assert finding["evidence"][0]["citation_id"] == "c1"
    assert "one file read" in body["envelope"]["limitations"]

    product.service.on(
        "GET",
        f"/v1/investigations/{RUN}/citations/c1",
        200,
        {
            "citation": citation(),
            "text": "def reset():\n    ...\n",
            "evidence_mode": "live",
        },
    )
    cited = product.client.get(
        f"/v1/product/repos/{REPO}/investigations/{run_id}/citations/c1"
    )
    assert cited.status_code == 200, cited.text
    assert cited.json()["text"].startswith("def reset()")
    assert cited.json()["generation_id"] == GEN


def test_supported_completion_maps_to_the_complete_outcome(product):
    run_id = _start(product)
    body = completed()
    body["answer"]["completion"] = "supported"
    body["answer"]["stop_reason"] = "finished"
    product.service.on("GET", f"/v1/investigations/{RUN}", 200, body)
    got = _poll(product, run_id).json()
    assert got["outcome"] == "complete" and got["completion_detail"] == "supported"


def test_service_reported_stale_generation_is_stale_with_the_observed_generation(
    product,
):
    run_id = _start(product)
    body = completed()
    body["provenance"]["generation_id"] = OTHER
    body["answer"].update(
        completion="none", findings=[], stop_reason="stale_generation"
    )
    product.service.on("GET", f"/v1/investigations/{RUN}", 200, body)
    r = _poll(product, run_id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
    assert r.json()["error"]["details"]["current_generation_id"] == OTHER


@pytest.mark.parametrize(
    "body, status, code",
    [
        (
            active("failed", failure={"code": "worker_failed"}),
            "failed",
            "worker_failed",
        ),
        (active("cancelled"), "cancelled", None),
    ],
)
def test_failed_and_cancelled_are_records_even_after_a_reindex(
    product, body, status, code
):
    run_id = _start(product)
    product.current = OTHER
    product.service.on("GET", f"/v1/investigations/{RUN}", 200, body)
    r = _poll(product, run_id)
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["status"], got["failure_code"]) == (status, code)
    assert got["findings"] == [] and got["outcome"] is None


def test_a_finished_record_carries_limitations_and_rejected_citations(product):
    run_id = _start(product)
    body = completed()
    body["answer"]["rejected_citations"] = [rejected()]
    product.service.on("GET", f"/v1/investigations/{RUN}", 200, body)
    got = _poll(product, run_id).json()
    assert "one file read" in got["limitations"]
    assert got["rejected_citations"] == [
        {
            "statement": "Mail is sent by auth.py.",
            "reason": "the cited lines were not read",
        }
    ]


def _wrong_repository():
    by_run = completed(repo_id=OTHER)
    by_provenance = completed()
    by_provenance["provenance"]["repo_id"] = OTHER
    return [
        by_run,
        by_provenance,
        active("running", repo_id=OTHER),
        active("failed", repo_id=OTHER, failure={"code": "worker_failed"}),
        active("cancelled", repo_id=OTHER),
    ]


@pytest.mark.parametrize("body", _wrong_repository())
def test_a_run_reported_for_another_repository_is_withheld(product, body):
    run_id = _start(product)
    product.service.on("GET", f"/v1/investigations/{RUN}", 200, body)
    r = _poll(product, run_id)
    assert r.status_code == 503 and "auth.py" not in r.text


def test_one_run_at_a_time_is_reported_plainly(product):
    product.service.on("POST", "/v1/investigations", 409, error("run_in_progress"))
    r = product.client.post(
        f"/v1/product/repos/{REPO}/investigations",
        json={"question": "q", "generation_id": GEN},
    )
    assert r.status_code == 503 and r.json()["error"]["code"] == "unavailable"
    assert "Another investigation is running" in r.json()["error"]["message"]


def test_the_service_address_and_token_never_reach_the_browser(product):
    product.service.on("POST", "/v1/investigations", 500, error("x", f"{HOST} {TOKEN}"))
    r = product.client.post(
        f"/v1/product/repos/{REPO}/investigations",
        json={"question": "q", "generation_id": GEN},
    )
    assert HOST not in r.text and TOKEN not in r.text


def test_a_citation_outside_the_runs_scope_is_withheld(product):
    run_id = _start(product)
    product.service.on(
        "GET",
        f"/v1/investigations/{RUN}/citations/c1",
        200,
        {
            "citation": citation(generation_id=OTHER),
            "text": "x",
            "evidence_mode": "live",
        },
    )
    r = product.client.get(
        f"/v1/product/repos/{REPO}/investigations/{run_id}/citations/c1"
    )
    assert r.status_code == 503 and "x" not in r.json()["error"]["message"]


def test_missing_citation_is_not_found_and_forged_runs_are_too(product):
    run_id = _start(product)
    product.service.on(
        "GET",
        f"/v1/investigations/{RUN}/citations/c9",
        404,
        error("citation_not_found"),
    )
    r = product.client.get(
        f"/v1/product/repos/{REPO}/investigations/{run_id}/citations/c9"
    )
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    forged = product.client.get(
        f"/v1/product/repos/{REPO}/investigations/{uuid4()}/citations/c1"
    )
    assert forged.status_code == 404

"""Gateway capture (spec 022, slice 6, task S6-2; FR-023, FR-058, FR-059, C2).

Capture is diagnostic. Every test compares what the caller and the provider saw with
capture off and on, and asserts what, if anything, was written. All routes, one mock
provider, no network beyond it.
"""

import json
import threading
import time
from pathlib import Path

import pytest

from src.api.v1.main import app
from src.gateway import capture
from tests.gateway import capture_matrix as matrix
from tests.gateway.asgi_caller import Caller

CAPTURE_DIR = "LLM_PROVIDER_CAPTURE_DIR"
RUNTIME_DIR = "LLM_PROVIDER_CAPTURE_RUNTIME_DIR"
PER_REQUEST = "LLM_PROVIDER_CAPTURE_PER_REQUEST"
HEADER = b"x-llm-capture"


@pytest.fixture()
def cap(served, monkeypatch, network, tmp_path):
    for name in (CAPTURE_DIR, RUNTIME_DIR, PER_REQUEST):
        monkeypatch.delenv(name, raising=False)
    state = matrix.configure(served, monkeypatch, network)
    state.global_dir = tmp_path / "global-capture"
    state.runtime_dir = tmp_path / "runtime-capture"
    state.monkeypatch = monkeypatch
    monkeypatch.setenv(RUNTIME_DIR, str(state.runtime_dir))
    yield state
    assert capture.drain(5), "diagnostic work did not finish"


def records(directory: Path):
    if not directory.exists():
        return []
    return [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(directory.rglob("*.json"))
    ]


def seen(response):
    """What a caller observes, without anything that varies between two runs."""
    return response.status, json.dumps(response.reply, sort_keys=True)


# ------------------------------------------------- off versus on, six routes


@pytest.mark.parametrize("scenario", matrix.SCENARIOS)
@pytest.mark.parametrize("route", list(matrix.ROUTES))
def test_capture_changes_nothing_the_caller_or_provider_sees(
    run,
    served,
    cap,
    route,
    scenario,  # noqa: F811
):
    async def twice(s):
        off = await matrix.run(s, route, scenario, cap)
        cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))
        on = await matrix.run(s, route, scenario, cap)
        return off, on

    off, on = run(twice)
    assert seen(off) == seen(on)
    assert len(off.requests) == len(on.requests) <= 1  # at most one attempt
    assert [r["raw"] for r in off.requests] == [r["raw"] for r in on.requests]
    assert [r["path"] for r in off.requests] == [r["path"] for r in on.requests]
    assert capture.drain(5)
    written = records(cap.global_dir)
    assert len(written) == 1  # none for the first call, exactly one for the second
    attempt = written[0]["gateway"]["provider_attempt"]
    assert attempt == on.reply["foundry"]["provider_attempt"]
    if scenario == "success":
        assert written[0]["result"]["status"] == "ok"
        assert written[0]["result"]["usage_source"] in ("provider", "unknown")


def test_a_success_record_holds_the_exchange_and_nothing_inferred(run, served, cap):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))
    tool = {"type": "function", "function": {"name": "read_file", "parameters": {}}}

    async def go(s):
        return await matrix.run(
            s, "openai", "success", cap, payload={**matrix.HELLO, "tools": [tool]}
        )

    run(go)
    capture.drain(5)
    (record,) = records(cap.global_dir)
    assert record["schema"] == "llm_provider_capture.v1"
    assert record["source"] == "gateway"
    request = json.loads(record["provider_request"]["body_text"])
    assert request["tools"][0]["function"]["name"] == "read_file"  # tool definitions
    assert record["result"]["finish_reason"] == "stop"  # the raw finish reason
    assert record["result"]["usage_source"] == "provider"
    assert record["provider_response"]["status"] == 200


def test_a_cancelled_record_invents_nothing(run, served, cap):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))
    run(lambda s: matrix.run(s, "openai", "cancelled", cap))
    capture.drain(5)
    (record,) = records(cap.global_dir)
    assert record["result"]["status"] == "cancelled"
    assert record["gateway"]["provider_attempt"] == "possibly_sent"
    assert record["gateway"]["provider_status"] is None
    assert record["provider_response"] is None
    assert record["result"].get("finish_reason") is None
    assert record["result"].get("usage_source") is None


# ----------------------------------------------------------- who may capture


ROWS = [
    # global, per-request switch, header lines, expected directory
    (True, None, [], "global"),
    (True, "0", [b"false"], "global"),
    (True, None, [b"true"], "global"),
    (True, None, [b"maybe", b"x"], "global"),
    (False, None, [b"true"], "runtime"),
    (False, None, [b"True"], "runtime"),
    (False, None, [b" true "], "runtime"),
    (False, None, [], None),
    (False, None, [b"false"], None),
    (False, None, [b"1"], None),  # not canonical
    (False, None, [b"yes"], None),
    (False, None, [b""], None),
    (False, None, [b"true, true"], None),  # ambiguous
    (False, None, [b"true", b"true"], None),  # repeated
    (False, None, [b"true", b"false"], None),
    (False, "0", [b"true"], None),  # the operator forbids it
    (False, "off", [b"true"], None),
    (False, "false", [b"true"], None),
]


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"{r[0]}-{r[1]}-{r[2]}")
def test_the_precedence_table(run, served, cap, row):  # noqa: F811
    use_global, switch, values, where = row
    if use_global:
        cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))
    if switch is not None:
        cap.monkeypatch.setenv(PER_REQUEST, switch)
    headers = [(HEADER, v) for v in values]
    response = run(lambda s: matrix.run(s, "openai", "success", cap, headers=headers))
    assert response.status == 200  # inference proceeds in every row
    capture.drain(5)
    written = {"global": records(cap.global_dir), "runtime": records(cap.runtime_dir)}
    for name, found in written.items():
        assert len(found) == (1 if name == where else 0), (name, row)
    # the diagnostic request is never passed on
    assert all(HEADER.decode() not in r["headers"] for r in response.requests)


def test_a_refused_call_captures_nothing_and_creates_nothing(run, served, cap):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))

    async def go(s):
        refused = []
        for token, extra in (
            ("not-a-pin", [(HEADER, b"true")]),  # authenticated, bad pin
        ):
            caller = Caller(app, token, matrix.HELLO, extra=extra)
            caller.start()
            await caller.finished()
            refused.append(caller)
        return refused

    (bad_pin,) = run(go)
    assert bad_pin.status == 409
    assert served.provider.requests == []
    capture.drain(5)
    assert not cap.global_dir.exists() and not cap.runtime_dir.exists()


def test_concurrent_calls_do_not_share_the_header(run, served, cap):
    async def go(s):
        s.provider.reply_with({"delay": 0.2, "json": matrix.ROUTES["openai"][2]})
        callers = [
            Caller(app, s.pin(cap.aliases["openai"]), matrix.HELLO, extra=extra)
            for extra in ([(HEADER, b"true")], [], [(HEADER, b"false")], [])
        ]
        for caller in callers:
            caller.start()
        for caller in callers:
            await caller.finished()

    run(go)
    capture.drain(5)
    assert len(records(cap.runtime_dir)) == 1  # only the call that asked
    assert len(served.provider.requests) == 4


# --------------------------------------- diagnostics never hold up inference


@pytest.fixture()
def stalled(monkeypatch):
    release = threading.Event()
    entered = threading.Semaphore(0)

    def stall(*args, **kwargs):
        entered.release()
        release.wait(30)

    monkeypatch.setattr(capture, "_write", stall)
    yield SimpleNamespaceOf(release=release, entered=entered)
    release.set()


class SimpleNamespaceOf:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def test_a_stalled_writer_does_not_delay_the_reply(run, served, cap, stalled):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))

    async def go(s):
        started = time.monotonic()
        response = await matrix.run(s, "openai", "success", cap)
        return response, time.monotonic() - started

    response, elapsed = run(go)
    assert response.status == 200
    assert elapsed < 2
    assert stalled.entered.acquire(timeout=3)  # the writer really was stuck


def test_a_stalled_writer_leaves_deadline_and_cancellation_timely(
    run,
    served,
    cap,
    stalled,  # noqa: F811
):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))

    async def go(s):
        timings = {}
        for scenario in ("timeout", "cancelled", "success"):
            started = time.monotonic()
            response = await matrix.run(s, "openai", scenario, cap)
            timings[scenario] = (response, time.monotonic() - started)
        return timings

    timings = run(go)
    assert timings["timeout"][0].status == 504 and timings["timeout"][1] < 3
    assert timings["cancelled"][1] < 2
    assert timings["success"][0].status == 200


def test_repeated_calls_do_not_accumulate_diagnostic_work(
    run, served, cap, stalled, monkeypatch
):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))
    before = threading.active_count()

    async def go(s):
        statuses = []
        for _ in range(capture.MAX_OUTSTANDING * 4):
            statuses.append((await matrix.run(s, "openai", "success", cap)).status)
        return statuses

    statuses = run(go)
    assert set(statuses) == {200}  # no call was affected
    assert capture.stats().outstanding <= capture.MAX_OUTSTANDING
    assert capture.stats().dropped >= capture.MAX_OUTSTANDING * 3
    assert threading.active_count() - before <= capture.WORKERS + 1
    stalled.release.set()
    assert capture.drain(5)
    assert capture.stats().outstanding == 0
    assert capture.stats().pending_bytes == 0


def test_pending_bytes_are_bounded(run, served, cap, stalled, monkeypatch):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))
    monkeypatch.setattr(capture, "MAX_PENDING_BYTES", 600)  # about one record
    before = capture.stats().dropped

    async def go(s):
        for _ in range(3):
            await matrix.run(s, "openai", "success", cap)

    run(go)
    assert capture.stats().dropped - before >= 1
    stalled.release.set()


# ----------------------------------------------------- failure and its limits


def test_unwritable_storage_changes_nothing(run, served, cap):
    blocker = cap.global_dir
    blocker.write_text("a file where the directory should be")
    cap.monkeypatch.setenv(CAPTURE_DIR, str(blocker))
    response = run(lambda s: matrix.run(s, "openai", "success", cap))
    assert response.status == 200
    assert capture.drain(5)


def test_a_full_store_skips_capture_and_not_the_call(run, served, cap):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))
    cap.monkeypatch.setenv("LLM_PROVIDER_CAPTURE_MAX_TOTAL_BYTES", "10")
    response = run(lambda s: matrix.run(s, "openai", "success", cap))
    assert response.status == 200
    capture.drain(5)
    assert records(cap.global_dir) == []


def test_an_oversized_record_omits_content_within_the_bound(run, served, cap):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))
    cap.monkeypatch.setenv("LLM_PROVIDER_CAPTURE_MAX_BYTES", "1500")
    run(lambda s: matrix.run(s, "openai", "success", cap))
    capture.drain(5)
    (file,) = list(cap.global_dir.rglob("*.json"))
    assert file.stat().st_size <= 1500
    record = json.loads(file.read_text(encoding="utf-8"))
    assert "omitted" in record  # said, not silent
    assert "synthetic-user-text" not in file.read_text(encoding="utf-8")


def test_retention_prunes_old_days_on_write_and_zero_keeps_them(run, served, cap):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))
    old = cap.global_dir / "2020-01-01"
    old.mkdir(parents=True)
    (old / "x.json").write_text("{}")
    cap.monkeypatch.setenv("LLM_PROVIDER_CAPTURE_RETENTION_DAYS", "0")
    run(lambda s: matrix.run(s, "openai", "success", cap))
    capture.drain(5)
    assert old.exists()  # zero disables pruning
    cap.monkeypatch.setenv("LLM_PROVIDER_CAPTURE_RETENTION_DAYS", "7")
    run(lambda s: matrix.run(s, "openai", "success", cap))
    capture.drain(5)
    assert not old.exists()


def test_a_record_that_cannot_be_built_safely_is_dropped(run, served, cap, monkeypatch):
    cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir))

    def broken(*args, **kwargs):
        raise RuntimeError("synthetic-construction-failure-marker")

    monkeypatch.setattr(capture, "build_record", broken)
    response = run(lambda s: matrix.run(s, "openai", "success", cap))
    assert response.status == 200
    capture.drain(5)
    assert records(cap.global_dir) == []

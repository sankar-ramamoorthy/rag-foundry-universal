"""The total-storage limit under concurrent gateway writes (spec 022, slice 6, F3).

The store is checked and then written. Gateway writes must not interleave between
the two. The limit stays a threshold across other writers (the model service's own
capture, other processes), and nothing the gateway does may make those wait.
"""

import contextlib
import threading
from pathlib import Path

import pytest

from src.core import provider_capture
from src.gateway import capture

TOTAL = "LLM_PROVIDER_CAPTURE_MAX_TOTAL_BYTES"


def observation():
    return capture.Observation(
        model="m",
        provider="openai",
        connection="c",
        pin_id="p",
        outcome="ok",
        attempt="response_received",
        status=200,
        latency_ms=1.0,
        request_body=b'{"x":"' + b"y" * 2000 + b'"}',
    )


def record_size() -> int:
    record = capture.build_record(observation())
    limit = provider_capture.max_bytes()
    return len(provider_capture._bounded_payload(record, limit).encode("utf-8"))


def files(directory: Path):
    return list(directory.rglob("*.json"))


@pytest.fixture(autouse=True)
def idle():
    assert capture.drain(5)
    yield
    assert capture.drain(5)


def test_concurrent_gateway_writes_cannot_both_pass_the_same_check(
    monkeypatch, tmp_path
):
    room_for_one = record_size() * 3 // 2
    monkeypatch.setenv(TOTAL, str(room_for_one))
    store = tmp_path / "store"
    both_measured = threading.Barrier(2)
    measure = provider_capture._directory_bytes

    def measure_then_meet(directory):
        total = measure(directory)
        # Two writers in the check at once meet here; a lone one gives up.
        with contextlib.suppress(threading.BrokenBarrierError):
            both_measured.wait(timeout=1)
        return total

    monkeypatch.setattr(provider_capture, "_directory_bytes", measure_then_meet)
    assert capture.submit(store, observation())
    assert capture.submit(store, observation())
    assert capture.drain(10)
    assert len(files(store)) == 1
    assert sum(f.stat().st_size for f in files(store)) <= room_for_one


def test_a_stalled_gateway_quota_check_does_not_hold_the_model_service(
    monkeypatch, tmp_path
):
    release = threading.Event()
    entered = threading.Event()
    measure = provider_capture._directory_bytes

    def stall_gateway_only(directory):
        if threading.current_thread().name.startswith("gateway-capture"):
            entered.set()
            release.wait(30)
        return measure(directory)

    monkeypatch.setattr(provider_capture, "_directory_bytes", stall_gateway_only)
    assert capture.submit(tmp_path / "gateway", observation())
    assert entered.wait(5)
    written = []
    ask = threading.Thread(
        target=lambda: written.append(
            provider_capture._write_record(
                capture.build_record(observation()), tmp_path / "ask"
            )
        ),
        daemon=True,
    )
    ask.start()
    ask.join(5)
    finished = not ask.is_alive()
    release.set()
    assert finished and written[0] is not None

"""Diagnostic capture of a gateway completion (spec 022 FR-023, FR-058 to FR-061).

Capture is evidence for an operator, never a part of the call. It reuses the model
service's capture store (`provider_capture`): the same directory layout, owner-only
modes, per-record and total limits, retention and credential scrubbing.

**Who may capture.** A configured ``LLM_PROVIDER_CAPTURE_DIR`` captures every call and
nothing a caller sends can turn it off. Otherwise a call is captured only if its
request carries exactly one ``X-LLM-Capture`` header whose value is ``true``
(case-insensitive, surrounding spaces ignored) and the operator permits it
(``LLM_PROVIDER_CAPTURE_PER_REQUEST``). Anything else (``false``, ``1``, an empty,
repeated or comma-joined value) captures nothing and is not an error. The decision
reads the environment and the request headers only: no filesystem access.

**Isolation (requirement C2).** The request path only builds a small immutable
``Observation`` and hands it to one private writer thread; serialization, scrubbing,
directory creation, pruning, quota checks and the write all happen on that thread.
There are no tasks and no waiting: ``submit`` returns at once. At most
``MAX_OUTSTANDING`` observations are outstanding, waiting ones included, holding at
most ``MAX_PENDING_BYTES`` of request and reply bytes; beyond that the observation is
dropped and counted. A stalled disk therefore holds that one thread and a bounded
number of observations, and costs the caller nothing; gateway capture stops until the
write returns. The byte bound is on
those bodies only: it is not a bound on process memory, and the copies made while
serializing and scrubbing are not counted in it. A dropped, failed or never-written
record looks like capture being off.

**Total size.** One writer means gateway writes cannot both pass the same check of
``LLM_PROVIDER_CAPTURE_MAX_TOTAL_BYTES``. It is still a threshold, not a hard bound,
for the store as a whole: the model service's own writes and other processes check it
independently. No lock is shared with them.

**Shutdown.** The writer thread is a daemon, so a write that never returns cannot
keep the process from exiting. At exit, records still outstanding get
``EXIT_GRACE_SECONDS`` to finish; what is left is discarded, and a write cut off part
way can leave an incomplete, unparseable file. (``ThreadPoolExecutor`` is not used
because the interpreter joins its workers at exit, whatever ``shutdown`` was asked.)

**Contents (requirement C3).** A record is built field by field from the observation:
the model, the provider, the connection and pin *identifier*, the request and reply
bodies the gateway exchanged with the provider, the provider's status, the attempt
classification, the raw finish reason, the usage source and the tool calls. It never
receives the caller token, the admin secret, the pin, a signing or fingerprint key, the
provider's request headers or the provider's address, so none can be serialized. The
credential scrubber still runs over the whole record, for echoes in provider content.
If a record cannot be built, it is dropped. Message content, tool arguments and results
and continuation data are in the bodies by design; they are not claimed secret-free.
"""

from __future__ import annotations

import atexit
import hashlib
import logging
import os
import queue
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from src.core import provider_capture

logger = logging.getLogger(__name__)

HEADER = "x-llm-capture"
WORKERS = 1  # one, so that the store's size check and write never interleave
MAX_OUTSTANDING = 4
MAX_PENDING_BYTES = 64_000_000
EXIT_GRACE_SECONDS = 1.0

_NOT_OBSERVABLE = (
    "Only what the gateway itself exchanged with the provider is recorded: no request "
    "headers, no address, no provider-side state. A cancelled or failed attempt has "
    "only what was observed; nothing is inferred."
)


def directory_for(headers: Any) -> Optional[Path]:
    """Where this call is captured, or None. No filesystem access."""
    configured = os.getenv("LLM_PROVIDER_CAPTURE_DIR", "").strip()
    if configured:
        return Path(configured)
    values: List[str] = headers.getlist(HEADER)
    if len(values) != 1 or values[0].strip().lower() != "true":
        return None
    if not provider_capture.per_request_allowed():
        return None
    runtime = os.getenv("LLM_PROVIDER_CAPTURE_RUNTIME_DIR", "").strip()
    return Path(runtime or provider_capture.DEFAULT_RUNTIME_CAPTURE_DIR)


@dataclass(frozen=True)
class Observation:
    """What the call observed. Holds no credential, header or address."""

    model: str
    provider: str
    connection: str
    pin_id: str
    outcome: str  # "ok", "cancelled" or the gateway error code
    attempt: str
    status: Optional[int]
    latency_ms: float
    request_body: bytes
    reply_body: Optional[bytes] = None
    reply_status: Optional[int] = None
    finish_reason: Optional[str] = None
    usage_source: Optional[str] = None
    usage: Optional[Dict[str, Any]] = None
    tool_calls: Optional[List[Any]] = None

    @property
    def size(self) -> int:
        return len(self.request_body) + len(self.reply_body or b"")


class Stats(NamedTuple):
    outstanding: int
    pending_bytes: int
    dropped: int


_lock = threading.Lock()
_outstanding = 0
_pending_bytes = 0
_dropped = 0
# Holds only admitted observations, so ``MAX_OUTSTANDING`` bounds it.
_work: "queue.SimpleQueue[Tuple[Path, Observation]]" = queue.SimpleQueue()
_writers: List[threading.Thread] = []


def stats() -> Stats:
    with _lock:
        return Stats(_outstanding, _pending_bytes, _dropped)


def drain(timeout: float) -> bool:
    """Wait for outstanding writes (tests, process exit). A call never uses it."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if stats().outstanding == 0:
            return True
        time.sleep(0.01)
    return stats().outstanding == 0


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace")


def _body(raw: bytes) -> Dict[str, Any]:
    return {
        "body_bytes": len(raw),
        "body_sha256": hashlib.sha256(raw).hexdigest(),
        "body_text": _text(raw),
    }


def build_record(obs: Observation) -> Dict[str, Any]:
    """The record, field by field. Raises on anything unexpected; the caller drops."""
    result: Dict[str, Any] = {
        "status": {"ok": "ok", "cancelled": "cancelled"}.get(obs.outcome, "error"),
        "latency_ms": round(obs.latency_ms, 1),
    }
    if obs.outcome not in ("ok", "cancelled"):
        result["error_code"] = obs.outcome
    if obs.finish_reason is not None:
        result["finish_reason"] = obs.finish_reason
    if obs.usage_source is not None:
        result["usage_source"] = obs.usage_source
        result["usage"] = obs.usage
    if obs.tool_calls:
        result["tool_calls"] = obs.tool_calls
    response: Optional[Dict[str, Any]] = None
    if obs.reply_body is not None:
        response = {"status": obs.reply_status, **_body(obs.reply_body)}
    return {
        "schema": provider_capture.SCHEMA,
        "capture_id": uuid.uuid4().hex,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "trace_id": None,
        "repo_id": None,
        "generation_id": None,
        "source": "gateway",
        "attempt": {
            "model": obs.model,
            "model_alias": None,
            "route": obs.provider,
            "connection": obs.connection,
            "pin_id": obs.pin_id,
        },
        "gateway": {
            "provider_attempt": obs.attempt,
            "provider_status": obs.status,
            "outcome": obs.outcome,
        },
        "application_input": None,
        "provider_request": _body(obs.request_body),
        "provider_response": response,
        "wire": None,
        "result": result,
        "environment": {"llm_service_git_sha": os.getenv("APP_GIT_SHA", "unknown")},
        "not_observable": _NOT_OBSERVABLE,
    }


def _write(directory: Path, obs: Observation) -> None:
    provider_capture._write_record(build_record(obs), directory)


def _run(directory: Path, obs: Observation) -> None:
    global _outstanding, _pending_bytes
    try:
        _write(directory, obs)
    except Exception as exc:  # noqa: BLE001 - a diagnostic never raises
        # the type only: the text of an error can carry a path or content
        logger.warning("gateway capture dropped a record: %s", type(exc).__name__)
    finally:
        with _lock:
            _outstanding -= 1
            _pending_bytes -= obs.size


def _serve() -> None:
    while True:
        directory, obs = _work.get()
        _run(directory, obs)
        del directory, obs  # an idle writer keeps no bodies alive


def _start_writers() -> None:
    """Start the writer thread on first use. Raises only if none could start."""
    with _lock:
        while len(_writers) < WORKERS:
            writer = threading.Thread(
                target=_serve, name=f"gateway-capture-{len(_writers)}", daemon=True
            )
            try:
                writer.start()
            except RuntimeError:
                if _writers:
                    return
                raise
            _writers.append(writer)


# Healthy storage finishes its records; a stalled one delays exit by the grace only.
atexit.register(drain, EXIT_GRACE_SECONDS)


def submit(directory: Path, obs: Observation) -> bool:
    """Hand the observation to the writer thread. Never blocks, never raises.

    False means it was dropped because diagnostic work was at its bound."""
    global _outstanding, _pending_bytes, _dropped
    size = obs.size
    with _lock:
        if _outstanding >= MAX_OUTSTANDING or _pending_bytes + size > MAX_PENDING_BYTES:
            _dropped += 1
            return False
        _outstanding += 1
        _pending_bytes += size
    try:
        _start_writers()
        _work.put((directory, obs))
    except Exception:  # noqa: BLE001 - for example no thread can be started
        with _lock:
            _outstanding -= 1
            _pending_bytes -= size
            _dropped += 1
        return False
    return True

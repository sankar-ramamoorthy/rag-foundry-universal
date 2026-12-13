"""Diagnostic writers never hold the process open (spec 022, slice 6, C2).

Interpreter exit is what is under test, so each case runs a real child process that
imports the gateway's capture module, submits observations and returns from its main
module. No network and no server.
"""

import os
import subprocess
import sys
from pathlib import Path

LLM_SERVICE = Path(__file__).resolve().parents[2]
EXIT_BOUND_SECONDS = 15

_SUBMIT = """
import sys, threading
from pathlib import Path
from src.gateway import capture

{writer}
observation = capture.Observation(
    model="m", provider="openai", connection="c", pin_id="p", outcome="ok",
    attempt="response_received", status=200, latency_ms=1.0, request_body=b"{{}}",
)
accepted = [
    capture.submit(Path(sys.argv[1]), observation)
    for _ in range(capture.MAX_OUTSTANDING + 1)
]
assert accepted == [True] * capture.MAX_OUTSTANDING + [False], accepted
print("leaving", flush=True)
"""

_STALL = """
def stalled(*args, **kwargs):
    threading.Event().wait()  # never set: a write that never returns

capture._write = stalled
"""


def leave(tmp_path: Path, writer: str) -> Path:
    """Run a child to the end of its main module and require a timely exit."""
    script = tmp_path / "child.py"
    script.write_text(_SUBMIT.format(writer=writer), encoding="utf-8")
    store = tmp_path / "store"
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(LLM_SERVICE), str(LLM_SERVICE.parent)]),
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",  # the import fetches nothing
    }
    child = subprocess.Popen(
        [sys.executable, str(script), str(store)],
        cwd=LLM_SERVICE,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout is not None
        line = child.stdout.readline()
        if line.strip() != "leaving":
            _, errors = child.communicate(timeout=EXIT_BOUND_SECONDS)
            raise AssertionError(f"the child did not submit: {errors}")
        _, errors = child.communicate(timeout=EXIT_BOUND_SECONDS)
        assert child.returncode == 0, errors
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate()
    return store


def test_a_permanently_stalled_writer_does_not_prevent_exit(tmp_path):
    leave(tmp_path, _STALL)


def test_healthy_queued_records_are_still_written_at_exit(tmp_path):
    store = leave(tmp_path, "")
    assert len(list(store.rglob("*.json"))) == 4  # the outstanding bound

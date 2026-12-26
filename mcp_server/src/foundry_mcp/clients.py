"""The AI clients this adapter can be registered with (spec 031 FR-044, FR-071).

Registration goes through each client's own configuration command, so no file of
theirs is edited here. What was registered is recorded beside the store; it
supplies the default client binding of a new approval, which is shown before the
user confirms it.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from . import host

SERVER_NAME = "foundry"
_TIMEOUT_SECONDS = 90


@dataclass(frozen=True)
class Client:
    key: str  # what `install --client` takes
    title: str
    executable: str
    reported: str  # the name it reports over MCP (observed; tasks-0c T001)
    scope: tuple[str, ...]  # arguments that keep add and remove user-wide

    def add(self, command: Sequence[str]) -> list[str]:
        return [self.executable, "mcp", "add", *self.scope, SERVER_NAME, "--", *command]

    def remove(self) -> list[str]:
        return [self.executable, "mcp", "remove", SERVER_NAME, *self.scope]

    def get(self) -> list[str]:
        return [self.executable, "mcp", "get", SERVER_NAME]


CLIENTS = (
    Client(
        "claude-code", "Claude Code", "claude", "claude-code", ("--scope", "user")
    ),
    Client("codex", "Codex", "codex", "codex-mcp-client", ()),
)

# What a person may type for a client, and the name it reports.
_TYPED = {client.key: client.reported for client in CLIENTS}


def reported_name(typed: str) -> str:
    return _TYPED.get(typed.strip(), typed.strip())


@dataclass(frozen=True)
class Result:
    code: int
    output: str


Runner = Callable[[Sequence[str]], Result]
Which = Callable[[str], str | None]


def run_command(argv: Sequence[str]) -> Result:
    """Run a client's command. ``argv[0]`` is resolved, so a Windows ``.cmd``
    launcher is found."""
    executable = shutil.which(argv[0])
    if executable is None:
        return Result(127, f"{argv[0]} was not found")
    try:
        done = subprocess.run(
            [executable, *argv[1:]],
            capture_output=True,
            text=True,
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Result(1, f"{argv[0]} did not run: {type(exc).__name__}")
    return Result(done.returncode, (done.stdout + done.stderr).strip())


def installed(which: Which = shutil.which) -> list[Client]:
    return [client for client in CLIENTS if which(client.executable)]


def record_path(store: Path) -> Path:
    return store.with_name(store.name + ".clients.json")


def registered(store: Path) -> list[Client]:
    """The clients `install` registered. An unreadable record names none."""
    try:
        data = json.loads(host.read_private(record_path(store)))
        keys = set(data["registered"])
    except (OSError, ValueError, KeyError, TypeError, host.UnsafeStore):
        return []
    return [client for client in CLIENTS if client.key in keys]


def record(store: Path, added: Sequence[Client]) -> None:
    keys = sorted({c.key for c in registered(store)} | {c.key for c in added})
    with host.lock(store, 5.0):
        host.atomic_write(
            record_path(store),
            (json.dumps({"registered": keys}, indent=2) + "\n").encode(),
        )

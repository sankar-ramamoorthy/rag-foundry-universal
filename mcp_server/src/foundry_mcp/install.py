"""``foundry-mcp install``: register the adapter with the clients found on this
machine (spec 031 FR-071). One command; no file is edited by the user or by us.

A registration that already exists under the same name and is not this one is
left as it is unless ``--replace`` is given: it may be the pilot's.
"""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from . import clients, host

if TYPE_CHECKING:
    from .cli import Context


def server_command(store: str, aliases: list[str]) -> list[str]:
    """What a client runs: this interpreter, so no PATH or checkout is needed."""
    command = [sys.executable, "-m", "foundry_mcp", "--store", store]
    for alias in aliases:
        command += ["--alias", alias]
    return command


def is_registration_of(output: str, command: list[str]) -> bool:
    """Whether a client's ``mcp get`` output describes exactly this command."""
    fields = {}
    for line in output.splitlines():
        name, separator, value = line.strip().partition(":")
        if separator:
            fields[name.lower()] = value.strip()
    return fields.get("command") == command[0] and fields.get("args") == " ".join(
        command[1:]
    )


def covers_this_project_only(output: str) -> bool:
    """A local or project registration (Claude Code), which wins over the
    user-wide one that `install` adds and removes."""
    scopes = (line.strip() for line in output.splitlines())
    return any(s.startswith(("Scope: Local", "Scope: Project")) for s in scopes)


def _register(
    ctx: Context, client: clients.Client, command: list[str], replace: bool
) -> bool:
    """True if the client now runs ``command``; says what happened."""
    existing = ctx.run(client.get())
    if existing.code == 0:
        if is_registration_of(existing.output, command):
            ctx.say(f"{client.title}: already registered.")
            return True
        if covers_this_project_only(existing.output):
            ctx.say(
                f"{client.title}: left as it is. '{clients.SERVER_NAME}' is "
                "registered for this project only, and that wins here:"
            )
            ctx.say(_indented(existing.output))
            ctx.say(
                "Remove it with the client's own command, then run foundry-mcp "
                "install again."
            )
            return False
        if not replace:
            ctx.say(
                f"{client.title}: left as it is. A different server is already "
                f"registered as '{clients.SERVER_NAME}':"
            )
            ctx.say(_indented(existing.output))
            ctx.say("To replace it: foundry-mcp install --replace")
            return False
        ctx.run(client.remove())
    added = ctx.run(client.add(command))
    if added.code != 0:
        ctx.say(f"{client.title}: its own command failed:")
        ctx.say(_indented(added.output))
        return False
    now = ctx.run(client.get())
    if now.code != 0 or not is_registration_of(now.output, command):
        ctx.say(
            f"{client.title}: added, but another registration named "
            f"'{clients.SERVER_NAME}' takes precedence here:"
        )
        ctx.say(_indented(now.output))
        return False
    ctx.say(f"{client.title}: registered.")
    return True


def _indented(text: str) -> str:
    return "\n".join(f"  {line}" for line in text.splitlines()[:12])


def run(ctx: Context, args: argparse.Namespace) -> int:
    path = host.store_path(args.store).resolve()
    found = clients.installed(ctx.which)
    wanted = found
    if args.client:
        wanted = [c for c in clients.CLIENTS if c.key in args.client]
        missing = [c.executable for c in wanted if c not in found]
        if missing:
            ctx.say(f"Nothing changed: not found on PATH: {', '.join(missing)}")
            return 1
    if not wanted:
        names = ", ".join(c.executable for c in clients.CLIENTS)
        ctx.say(f"Nothing changed: no supported client is on PATH ({names}).")
        return 1
    command = server_command(str(path), args.alias or [])
    done = [c for c in wanted if _register(ctx, c, command, args.replace)]
    if done:
        clients.record(path, done)
        ctx.say(
            "New approvals are for: "
            + ", ".join(c.reported for c in clients.registered(path))
            + ". Existing approvals are unchanged."
        )
        ctx.say(
            "Next: foundry-mcp approve <name>. Start a new client session to load "
            "the server."
        )
    return 0 if len(done) == len(wanted) else 1

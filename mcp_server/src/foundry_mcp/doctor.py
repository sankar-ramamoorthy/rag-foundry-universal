"""``foundry-mcp doctor`` (spec 031 FR-053). It makes no model call, and prints
no generation or commit that is not approved.
"""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

from . import __version__, audit, clients, host, install, lookup
from .config import ConfigError, load_approval
from .scope import effective_scope
from .store import Entry, Store, StoreError, read_store

if TYPE_CHECKING:
    from .cli import Context


class _Report:
    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx
        self.problems = 0

    def ok(self, what: str, detail: str) -> None:
        self.ctx.say(f"ok       {what}: {detail}")

    def note(self, what: str, detail: str) -> None:
        self.ctx.say(f"note     {what}: {detail}")

    def problem(self, what: str, detail: str) -> None:
        self.problems += 1
        self.ctx.say(f"PROBLEM  {what}: {detail}")


def _check_log(report: _Report, path, store: Store | None) -> None:
    log = audit.log_path(path)
    try:
        if store is not None:
            with host.lock(path, 5.0):
                settled = audit.settle(log, read_store(path))
            for _, outcome in settled:
                report.note("audit log", f"an unfinished change was settled: {outcome}")
        _, damaged = audit.read(log)
    except (OSError, StoreError, host.LockTimeout, host.UnsafeStore):
        report.problem("audit log", "it cannot be read or written")
        return
    if damaged:
        report.problem("audit log", f"{damaged} line(s) cannot be read")
    else:
        report.ok("audit log", "readable")


def _check_legacy(report: _Report, file: str) -> None:
    from .cli import legacy_unknown_fields

    try:
        load_approval(file)
    except ConfigError as exc:
        report.problem("legacy file", str(exc))
        return
    unknown = legacy_unknown_fields(file)
    if unknown:
        names = ", ".join(unknown)
        report.problem("legacy file", f"unknown field(s), ignored: {names}")
    else:
        report.ok("legacy file", "valid")


def _check_entry(report: _Report, ctx: Context, origin: str, entry: Entry) -> None:
    what = f"approval '{entry.alias}'"
    if entry.state == "revoked":
        report.note(what, "revoked")
        return
    try:
        current = lookup.ready(ctx.factory, origin, entry.repo_id).generation_id
    except lookup.LookupFailed:
        report.problem(
            what,
            "no ready generation (deleted, ingesting, or Foundry did not answer): "
            f"wait, or `foundry-mcp revoke {entry.alias}`",
        )
        return
    if current != entry.generation_id:
        report.problem(
            what,
            f"superseded: renew with `foundry-mcp approve {entry.alias}`",
        )
    else:
        report.ok(what, "its approved generation is the ready one")


def _check_foundry(report: _Report, ctx: Context, store: Store, entries) -> None:
    try:
        lookup.repositories(ctx.factory, store.foundry_origin)
    except lookup.LookupFailed as exc:
        report.problem("Foundry", f"{store.foundry_origin}: {exc}")
        return
    report.ok("Foundry", f"{store.foundry_origin} answers, in the form expected")
    for entry in entries:
        _check_entry(report, ctx, store.foundry_origin, entry)


def _check_clients(report: _Report, ctx: Context, path, store: Store | None):
    """The registrations `install` made, and what each client can use."""
    registered = clients.registered(path)
    if not registered:
        report.note("clients", "none registered: run `foundry-mcp install`")
        return
    # Aliases differ between registrations, so only the store is compared.
    expected = install.server_command(str(path.resolve()), [])
    for client in registered:
        found = ctx.run(client.get())
        if found.code != 0 or " ".join(expected) not in _command_line(found.output):
            report.problem(
                client.title,
                "its registration is missing or different: `foundry-mcp install`",
            )
            continue
        report.ok(client.title, "registered")
        for entry in store.entries if store else ():
            unbound = entry.clients is None or client.reported in entry.clients
            if entry.state == "active" and not unbound:
                report.note(
                    f"approval '{entry.alias}'",
                    f"not for {client.title}; to add it, approve again with "
                    "every --client that should have it",
                )


def _command_line(output: str) -> str:
    fields = {}
    for line in output.splitlines():
        name, separator, value = line.strip().partition(":")
        if separator:
            fields[name.lower()] = value.strip()
    return f"{fields.get('command', '')} {fields.get('args', '')}"


def run(ctx: Context, args: argparse.Namespace) -> int:
    report = _Report(ctx)
    path = host.store_path(args.store)
    report.ok("adapter", f"version {__version__}")
    store = None
    if not path.exists():
        report.note("store", f"{path}: nothing approved yet: `foundry-mcp approve`")
    else:
        try:
            store = read_store(path)
            report.ok("store", f"{path}, revision {store.revision}")
        except StoreError as exc:
            report.problem("store", f"{path}: {exc}; every call is refused")
    _check_log(report, path, store)
    if args.approval:
        _check_legacy(report, args.approval)
    if store is not None:
        entries = store.entries
        if args.alias or args.client:
            restriction = frozenset(args.alias) if args.alias else None
            name = clients.reported_name(args.client) if args.client else None
            entries = effective_scope(store, restriction, name)
            report.note("view", f"{len(entries)} approval(s) in this scope")
        _check_foundry(report, ctx, store, entries)
    report.note("product API version", "not determined; answers are checked by form")
    _check_clients(report, ctx, path, store)
    return 1 if report.problems else 0

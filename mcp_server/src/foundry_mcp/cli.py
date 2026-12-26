"""The commands that manage the approval store (spec 031 FR-070; Phase 0b).

Nothing that discloses more is done without a confirmation typed at an
interactive terminal, after the summary (FR-002). No option, variable or pipe
supplies it. This is not proof that a person is present (FR-004).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, TextIO

from . import audit, changes, doctor, grants, host, lookup
from .client import ProductClient
from .config import ConfigError, load_approval, parse_origin
from .store import ChangeAbandoned, Entry, Store, StoreError, read_store

COMMANDS = ("approve", "list", "revoke", "import", "history", "doctor")

_LEGACY_FIELDS = frozenset(
    {
        "alias",
        "repo_id",
        "generation_id",
        "commit_sha",
        "disclosure_destination",
        "approved_at",
        "foundry_origin",
        "structural_metadata_approved",
    }
)


class Stop(Exception):
    """The command cannot go on; the message is shown and nothing changes."""


@dataclass
class Context:
    stdin: TextIO
    out: TextIO
    factory: lookup.ClientFactory

    def say(self, line: str = "") -> None:
        print(line, file=self.out)

    def confirm(self, expected: str, question: str) -> None:
        if not (self.stdin.isatty() and self.out.isatty()):
            raise Stop(
                "this needs a confirmation typed at an interactive terminal, and "
                "this is not one. Run the command in a terminal."
            )
        self.say(question)
        print(f"Type {expected} to confirm: ", end="", file=self.out, flush=True)
        if self.stdin.readline().strip() != expected:
            raise Stop("not confirmed.")


# --- shared ---------------------------------------------------------------------


def current_store(path: Path) -> Store | None:
    """The store, None if there is none yet, or Stop if it cannot be used."""
    if not path.exists():
        return None
    try:
        return read_store(path)
    except StoreError as exc:
        raise Stop(f"the approval store cannot be used: {exc}.") from None


def legacy_unknown_fields(path: str) -> list[str]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return sorted(set(data) - _LEGACY_FIELDS) if isinstance(data, dict) else []


def _clients_line(clients: tuple[str, ...] | None) -> str:
    if clients is None:
        return "any client, including one that reports no name"
    return ", ".join(clients)


def _commit(commit: str | None) -> str:
    return commit[:12] if commit else "not recorded"


def _summary(
    ctx: Context, grant: grants.Grant, origin: str, about: list[tuple[str, str]]
) -> None:
    entry, old = grant.entry, grant.previous
    rows = [
        *about,
        ("Approval name", entry.alias),
        ("Foundry", origin),
        ("Generation", entry.generation_id),
        ("Commit", _commit(entry.commit_sha)),
        ("Destination", entry.disclosure_destination),
        ("Capabilities", ", ".join(entry.capabilities)),
        ("Clients", _clients_line(entry.clients)),
    ]
    width = max(len(name) for name, _ in rows) + 2
    for name, value in rows:
        ctx.say(f"  {name + ':':<{width}}{value}")
    if old and old.state == "active":
        ctx.say("Changes since the previous approval:")
        if old.generation_id != entry.generation_id:
            ctx.say(f"  generation {old.generation_id} -> {entry.generation_id}")
            ctx.say(
                f"  commit {_commit(old.commit_sha)} -> {_commit(entry.commit_sha)}"
            )
        for change in (*grant.reasons, *grant.narrowed):
            ctx.say(f"  {change}")
    elif grant.reasons:
        ctx.say("Needs confirmation: " + "; ".join(grant.reasons) + ".")
    ctx.say(
        "content covers orientation, file paths, a file's declarations and source; "
        "structure adds repository-wide lookup, relationships and traces."
    )
    ctx.say(
        "An approval limits what these MCP tools return. It does not control "
        "access to Foundry. Client names are reported by the client."
    )


def _make(
    ctx: Context,
    path: Path,
    grant: grants.Grant,
    origin: str,
    verify,
    action: str,
) -> None:
    """Ask for what the change needs, then make it."""
    alias = grant.entry.alias
    if grant.unbinds:
        bound = ", ".join(grant.previous.clients or ())
        ctx.confirm(
            "any client",
            f"'{alias}' is bound to: {bound}. Removing the binding lets any "
            "client, including one that reports no name, receive its content.",
        )
    if grant.reasons or action == "import":
        ctx.confirm(alias, f"Approve '{alias}' as shown above?")
    result = changes.commit(
        path,
        grant.entry,
        expected=grant.previous,
        origin=origin,
        action=action,
        increasing=bool(grant.reasons) or action == "import",
        verify=verify,
    )
    ctx.say(f"Done: {action} '{alias}'. It applies from the next call.")
    for other in result.revoked_by_origin:
        ctx.say(f"Revoked, because the Foundry origin changed: '{other.alias}'.")
    if not result.recorded:
        ctx.say("Warning: the audit log could not be written; this is unrecorded.")


def _unchanged_generation(ctx: Context, origin: str, repo_id: str, seen: str | None):
    """A check made under the writer lock (FR-014)."""

    def verify() -> None:
        try:
            now = lookup.ready(ctx.factory, origin, repo_id).generation_id
        except lookup.LookupFailed:
            now = None
        if now != seen:
            raise ChangeAbandoned

    return verify


# --- approve ----------------------------------------------------------------------


def _find(
    ctx: Context, store: Store | None, origin: str, name: str, repo_id: str | None
) -> lookup.Repository:
    rows = lookup.repositories(ctx.factory, origin)
    if repo_id is None:
        # An approval name is what recovery messages give (FR-054).
        for entry in store.entries if store else ():
            if name in (entry.alias, *entry.former_aliases):
                repo_id = entry.repo_id
    if repo_id is not None:
        matched = [r for r in rows if r.repo_id == repo_id]
    else:
        matched = [r for r in rows if name in (r.name, r.display_name)]
    if not matched:
        raise Stop(f"Foundry has no repository called '{name}'.")
    if len(matched) > 1:
        ctx.say(f"More than one repository is called '{name}':")
        for row in matched:
            ctx.say(
                f"  {row.repo_id}  branch {row.branch or 'unknown'}, "
                f"ingested {row.ingested_at or 'unknown'}"
            )
        raise Stop("choose one with --repo REPO_ID.")
    return matched[0]


def approve(ctx: Context, args: argparse.Namespace) -> None:
    path = host.store_path(args.store)
    store = current_store(path)
    if args.origin is not None:
        try:
            origin = parse_origin(args.origin)
        except ConfigError as exc:
            raise Stop(str(exc)) from None
    elif store is not None:
        origin = store.foundry_origin
    else:
        raise Stop("say where Foundry is, the first time: --origin http://HOST:PORT")
    row = _find(ctx, store, origin, args.name, args.repo)
    facts = lookup.facts(ctx.factory, origin, row.repo_id)
    request = grants.Request(
        repo_id=row.repo_id,
        generation_id=facts.generation_id,
        commit_sha=facts.commit_sha,
        default_alias=row.display_name or row.name,
        alias=args.alias,
        destination=args.destination,
        structure=args.structure,
        clients=tuple(args.client) if args.client else None,
        any_client=args.any_client,
    )
    grant = grants.decide(store, request, origin=origin, now=audit.now())
    if grant.action is None:
        ctx.say(f"Nothing to change: '{grant.entry.alias}' is already approved so.")
        return
    missing = facts.files_not_stored
    about = [
        ("Repository", row.display_name or row.name),
        ("Branch", row.branch or "unknown"),
        ("Ingested", facts.ingested_at or row.ingested_at or "unknown"),
        ("Files", str(row.file_count)),
        ("Files not stored", "not reported" if missing is None else str(missing)),
    ]
    _summary(ctx, grant, origin, about)
    verify = _unchanged_generation(ctx, origin, row.repo_id, facts.generation_id)
    _make(ctx, path, grant, origin, verify, grant.action)


# --- import ---------------------------------------------------------------------


def import_(ctx: Context, args: argparse.Namespace) -> None:
    try:
        record = load_approval(args.file)
    except ConfigError as exc:
        raise Stop(str(exc)) from None
    path = host.store_path(args.store)
    store = current_store(path)
    for name in legacy_unknown_fields(args.file):
        ctx.say(f"Warning: the file has an unknown field, ignored: {name}")
    origin = record.foundry_origin
    try:
        ready = lookup.ready(ctx.factory, origin, record.repo_id).generation_id
    except lookup.LookupFailed:
        ready = None
    request = grants.Request(
        repo_id=record.repo_id,
        generation_id=record.generation_id,
        commit_sha=record.commit_sha,
        default_alias=record.alias,
        alias=record.alias,
        destination=record.disclosure_destination,
        structure=record.structural_metadata_approved,
        clients=tuple(args.client) if args.client else None,
        any_client=args.any_client,
    )
    grant = grants.decide(store, request, origin=origin, now=audit.now())
    if grant.action is None:
        ctx.say(f"Nothing to change: '{grant.entry.alias}' is already approved so.")
        return
    state = (
        "could not be checked"
        if ready is None
        else "the one in the file"
        if ready == record.generation_id
        else "a newer one: this approval will need renewing"
    )
    _summary(ctx, grant, origin, [("Ready generation", state)])
    verify = _unchanged_generation(ctx, origin, record.repo_id, ready)
    _make(ctx, path, grant, origin, verify, "import")


# --- revoke, list, history ------------------------------------------------------


def revoke(ctx: Context, args: argparse.Namespace) -> None:
    path = host.store_path(args.store)
    store = current_store(path)
    entry = next(
        (
            e
            for e in (store.entries if store else ())
            if e.state == "active" and args.name in (e.alias, *e.former_aliases)
        ),
        None,
    )
    if entry is None:
        raise Stop(f"there is no active approval called '{args.name}'.")
    result = changes.commit(
        path,
        replace(entry, state="revoked", revoked_at=audit.now()),
        expected=entry,
        origin=store.foundry_origin,
        action="revoke",
        increasing=False,
    )
    ctx.say(f"Revoked '{entry.alias}'. It applies from the next call.")
    ctx.say(
        "Evidence already delivered cannot be recalled from a client, a model or "
        "their records."
    )
    if not result.recorded:
        ctx.say("Warning: the audit log could not be written; this is unrecorded.")


def _entry_lines(entry: Entry) -> list[str]:
    when = (
        f"revoked {entry.revoked_at}"
        if entry.state == "revoked"
        else f"approved {entry.approved_at}"
    )
    return [
        f"{entry.alias}  [{entry.state}, {when}]",
        f"  repository  {entry.repo_id}",
        f"  generation  {entry.generation_id}  commit {_commit(entry.commit_sha)}",
        f"  capability  {', '.join(entry.capabilities)}",
        f"  destination {entry.disclosure_destination}",
        f"  clients     {_clients_line(entry.clients)}",
    ]


def list_(ctx: Context, args: argparse.Namespace) -> None:
    store = current_store(host.store_path(args.store))
    if store is None or not store.entries:
        ctx.say("Nothing is approved.")
        return
    ctx.say(f"Foundry: {store.foundry_origin}")
    for entry in store.entries:
        for line in _entry_lines(entry):
            ctx.say(line)


_SHOWN = {
    "applied": "applied",
    "not_applied": "not applied",
    "unknown": "unknown whether applied",
    None: "no outcome recorded: not a grant",
}


def history(ctx: Context, args: argparse.Namespace) -> None:
    records, damaged = audit.read(audit.log_path(host.store_path(args.store)))
    outcomes = {
        r["change_id"]: r["outcome"] for r in records if r.get("outcome") != "intent"
    }
    for record in (r for r in records if r.get("outcome") == "intent"):
        ctx.say(_history_line(record, outcomes.get(record["change_id"])))
    if damaged:
        ctx.say(f"{damaged} line(s) of the log could not be read.")
    if not records and not damaged:
        ctx.say("No changes are recorded.")


def _history_line(record: dict[str, Any], outcome: str | None) -> str:
    clients = record.get("clients")
    return (
        f"{record.get('time')}  {record.get('action')} '{record.get('alias')}'  "
        f"[{_SHOWN.get(outcome, 'unknown whether applied')}]\n"
        f"  generation {record.get('old_generation_id') or 'none'} -> "
        f"{record.get('new_generation_id')}; "
        f"{', '.join(record.get('capabilities') or [])}; "
        f"to {record.get('destination')}; "
        f"clients {', '.join(clients) if clients else 'any'}"
    )


# --- entry point ----------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="foundry-mcp", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name: str, handler, text: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=text, allow_abbrev=False)
        sub.set_defaults(handler=handler)
        sub.add_argument("--store", metavar="PATH", help="the approval store")
        return sub

    def clients(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--client", action="append", metavar="NAME")
        sub.add_argument("--any-client", action="store_true")

    sub = command("approve", approve, "approve a repository, or renew or change it")
    sub.add_argument("name", help="the repository's or the approval's name")
    sub.add_argument("--as", dest="alias", metavar="NAME", help="approval name")
    sub.add_argument("--repo", metavar="REPO_ID", help="when a name is ambiguous")
    sub.add_argument("--origin", metavar="URL", help="where Foundry is")
    sub.add_argument("--destination", metavar="TEXT", help="where content goes")
    sub.add_argument("--structure", action=argparse.BooleanOptionalAction, default=None)
    clients(sub)

    sub = command("import", import_, "copy a legacy approval file into the store")
    sub.add_argument("file")
    clients(sub)

    command("revoke", revoke, "stop an approval").add_argument("name")
    command("list", list_, "show every approval")
    command("history", history, "show the recorded changes")

    sub = command("doctor", doctor.run, "check the store, the log and Foundry")
    sub.add_argument("--alias", action="append", metavar="NAME")
    sub.add_argument("--client", metavar="NAME")
    sub.add_argument("--approval", metavar="FILE", help="check a legacy file too")
    return parser


def main(
    argv: list[str],
    *,
    stdin: TextIO | None = None,
    out: TextIO | None = None,
    factory: lookup.ClientFactory = ProductClient,
) -> int:
    ctx = Context(stdin or sys.stdin, out or sys.stdout, factory)
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0)
    try:
        return args.handler(ctx, args) or 0
    except (Stop, grants.Refused) as exc:
        ctx.say(f"Nothing changed: {exc}")
    except lookup.LookupFailed as exc:
        ctx.say(f"Nothing changed: {exc}")
    except ChangeAbandoned:
        ctx.say(
            "Nothing changed: the approval or the repository changed while you "
            "were deciding. Run the command again."
        )
    except StoreError as exc:
        ctx.say(f"Nothing changed: the approval store cannot be used: {exc}.")
    except host.LockTimeout:
        ctx.say("Nothing changed: another command is writing the store.")
    except changes.NotRecorded:
        ctx.say("Nothing changed: the audit log could not be written.")
    except changes.WriteFailed:
        ctx.say("Nothing changed: the approval store could not be written.")
    except KeyboardInterrupt:
        ctx.say("\nNothing changed.")
    return 1

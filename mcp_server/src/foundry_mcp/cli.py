"""The commands that manage the approval store (spec 031 FR-070; Phase 0b).

Nothing that discloses more is done without a confirmation typed at an
interactive terminal, after the summary (FR-002). No option, variable or pipe
supplies it. This is not proof that a person is present (FR-004).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, TextIO

from . import audit, changes, clients, doctor, grants, host, install, lookup
from .client import ProductClient
from .config import ConfigError, load_approval, parse_origin
from .store import ChangeAbandoned, Entry, Store, StoreError, read_store

COMMANDS = ("install", "approve", "list", "revoke", "import", "history", "doctor")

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
    run: clients.Runner = clients.run_command
    which: clients.Which = shutil.which

    def say(self, line: str = "") -> None:
        print(line, file=self.out)

    def interactive(self) -> bool:
        return self.stdin.isatty() and self.out.isatty()

    def ask(self, question: str, otherwise: str) -> str:
        """An answer typed at a terminal, in place of a missing option. Without
        a terminal the command stops and says which option to give."""
        if not self.interactive():
            raise Stop(otherwise)
        print(f"{question} ", end="", file=self.out, flush=True)
        answer = self.stdin.readline().strip()
        if not answer:
            raise Stop(otherwise)
        return answer

    def confirm(self, expected: str, question: str) -> None:
        if not self.interactive():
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
    ctx: Context,
    grant: grants.Grant,
    origin: str,
    about: list[tuple[str, str]],
    defaults: dict[str, str],
) -> None:
    entry, old = grant.entry, grant.previous
    rows = [
        *about,
        ("Approval name", entry.alias),
        ("Foundry", origin),
        ("Generation", entry.generation_id),
        ("Commit", _commit(entry.commit_sha)),
        ("Destination", entry.disclosure_destination + defaults.get("to", "")),
        ("Capabilities", ", ".join(entry.capabilities)),
        ("Clients", _clients_line(entry.clients) + defaults.get("clients", "")),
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


def _origin(ctx: Context, args: argparse.Namespace, store: Store | None) -> str:
    given = args.origin
    if given is None:
        if store is not None:
            return store.foundry_origin
        given = ctx.ask(
            "Where is Foundry (http://HOST:PORT)?",
            "say where Foundry is, the first time: --origin http://HOST:PORT",
        )
    try:
        return parse_origin(given)
    except ConfigError as exc:
        raise Stop(str(exc)) from None


def _choose(ctx: Context, store: Store | None, origin: str) -> lookup.Repository:
    """Without a name, list what Foundry holds and take a number or a name."""
    needed = "name the repository: foundry-mcp approve <name>"
    if not ctx.interactive():
        raise Stop(needed)
    rows = lookup.repositories(ctx.factory, origin)
    if not rows:
        raise Stop("Foundry has no repositories.")
    approved = {
        e.repo_id: e.alias
        for e in (store.entries if store else ())
        if e.state == "active"
    }
    for number, row in enumerate(rows, 1):
        note = (
            f"  (approved as '{approved[row.repo_id]}')"
            if row.repo_id in approved
            else ""
        )
        ctx.say(
            f"  {number}. {row.display_name or row.name}  "
            f"branch {row.branch or 'unknown'}, "
            f"ingested {row.ingested_at or 'unknown'}{note}"
        )
    answer = ctx.ask("Which repository (number or name)?", needed)
    if answer.isdigit() and 0 < int(answer) <= len(rows):
        return rows[int(answer) - 1]
    return _find(ctx, store, origin, answer, None)


def _last_destination(store: Store | None) -> str | None:
    """The destination of the approval made most recently."""
    if store is None or not store.entries:
        return None
    return max(store.entries, key=lambda e: e.approved_at).disclosure_destination


def approve(ctx: Context, args: argparse.Namespace) -> None:
    path = host.store_path(args.store)
    store = current_store(path)
    origin = _origin(ctx, args, store)
    if args.name is None:
        row = _choose(ctx, store, origin)
    else:
        row = _find(ctx, store, origin, args.name, args.repo)
    facts = lookup.facts(ctx.factory, origin, row.repo_id)
    existing = next(
        (e for e in (store.entries if store else ()) if e.repo_id == row.repo_id),
        None,
    )
    active = existing is not None and existing.state == "active"
    # An existing entry keeps its destination and binding; defaults are only for
    # what has none, so nothing approved is widened by them.
    defaults: dict[str, str] = {}
    destination = args.destination
    last = _last_destination(store)
    if destination is None and existing is None:
        if last is None:
            destination = ctx.ask(
                "Where will the content go (such as your client's model provider)?",
                "say where the content goes: --destination TEXT, such as the "
                "model provider your client uses",
            )
        else:
            defaults["to"] = "  (as your last approval; --destination changes it)"
    default_clients = tuple(sorted(c.reported for c in clients.registered(path)))
    given = _given_clients(args)
    if not active and given is None and not args.any_client and default_clients:
        defaults["clients"] = "  (installed; --client changes it)"
    request = grants.Request(
        repo_id=row.repo_id,
        generation_id=facts.generation_id,
        commit_sha=facts.commit_sha,
        default_alias=_default_alias(store, row),
        alias=args.alias,
        destination=destination,
        structure=args.structure,
        clients=given,
        any_client=args.any_client,
        default_destination=last,
        default_clients=default_clients or None,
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
    _summary(ctx, grant, origin, about, defaults)
    verify = _unchanged_generation(ctx, origin, row.repo_id, facts.generation_id)
    _make(ctx, path, grant, origin, verify, grant.action)


def _default_alias(store: Store | None, row: lookup.Repository) -> str:
    """The short name, which is what the user typed. The long one (owner/name)
    only when the short one already belongs to another repository."""
    taken = {
        name
        for e in (store.entries if store else ())
        if e.repo_id != row.repo_id
        for name in (e.alias, *e.former_aliases)
    }
    if row.name in taken and row.display_name:
        return row.display_name
    return row.name


def _given_clients(args: argparse.Namespace) -> tuple[str, ...] | None:
    if not args.client:
        return None
    return tuple(clients.reported_name(name) for name in args.client)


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
    default_clients = tuple(sorted(c.reported for c in clients.registered(path)))
    request = grants.Request(
        repo_id=record.repo_id,
        generation_id=record.generation_id,
        commit_sha=record.commit_sha,
        default_alias=record.alias,
        alias=record.alias,
        destination=record.disclosure_destination,
        structure=record.structural_metadata_approved,
        clients=_given_clients(args),
        any_client=args.any_client,
        default_clients=default_clients or None,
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
    _summary(ctx, grant, origin, [("Ready generation", state)], {})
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

    def client_options(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--client", action="append", metavar="NAME")
        sub.add_argument("--any-client", action="store_true")

    sub = command("install", install.run, "register with Claude Code and Codex")
    sub.add_argument(
        "--client",
        action="append",
        choices=[c.key for c in clients.CLIENTS],
        help="only this one; default: every one found",
    )
    sub.add_argument(
        "--alias", action="append", metavar="NAME", help="serve only this approval"
    )
    sub.add_argument(
        "--replace",
        action="store_true",
        help="replace another server registered as 'foundry'",
    )

    sub = command("approve", approve, "approve a repository, or renew or change it")
    sub.add_argument(
        "name", nargs="?", help="the repository's or the approval's name"
    )
    sub.add_argument("--as", dest="alias", metavar="NAME", help="approval name")
    sub.add_argument("--repo", metavar="REPO_ID", help="when a name is ambiguous")
    sub.add_argument("--origin", metavar="URL", help="where Foundry is")
    sub.add_argument("--destination", metavar="TEXT", help="where content goes")
    sub.add_argument("--structure", action=argparse.BooleanOptionalAction, default=None)
    client_options(sub)

    sub = command("import", import_, "copy a legacy approval file into the store")
    sub.add_argument("file")
    client_options(sub)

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
    run: clients.Runner = clients.run_command,
    which: clients.Which = shutil.which,
) -> int:
    ctx = Context(stdin or sys.stdin, out or sys.stdout, factory, run, which)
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

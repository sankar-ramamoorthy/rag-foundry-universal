"""What a requested approval would change, and whether it needs a typed
confirmation (spec 031 FR-002, FR-003, FR-018, FR-044, FR-046). Pure functions.
"""

from __future__ import annotations

from dataclasses import dataclass

from .store import Entry, Store


class Refused(Exception):
    """The request cannot be made into an entry; the message says why."""


@dataclass(frozen=True)
class Request:
    repo_id: str
    generation_id: str
    commit_sha: str | None
    default_alias: str
    alias: str | None = None
    destination: str | None = None
    structure: bool | None = None  # None: leave as it is
    clients: tuple[str, ...] | None = None
    any_client: bool = False
    # Used only where there is nothing to keep (FR-044; owner ruling 2026-12-26).
    default_destination: str | None = None
    default_clients: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Grant:
    entry: Entry
    previous: Entry | None
    action: str | None  # None: nothing would change
    reasons: tuple[str, ...]  # why it needs confirmation; empty if it does not
    narrowed: tuple[str, ...]
    unbinds: bool  # removes a client binding: its own confirmation


def _clients(request: Request, active: Entry | None) -> tuple[str, ...] | None:
    if request.any_client and request.clients:
        raise Refused("give --client or --any-client, not both")
    if request.any_client:
        return None
    if request.clients:
        return tuple(sorted({name.strip() for name in request.clients}))
    if active:
        return active.clients
    if request.default_clients:
        return request.default_clients
    raise Refused(
        "say which clients may use this approval: --client NAME (may be "
        "repeated) or --any-client, or run `foundry-mcp install` first"
    )


def _alias(store: Store | None, request: Request, existing: Entry | None) -> str:
    alias = (
        request.alias or (existing.alias if existing else request.default_alias)
    ).strip()
    if not alias:
        raise Refused("the alias is empty; give one with --as")
    for entry in store.entries if store else ():
        if entry.repo_id != request.repo_id and alias in (
            entry.alias,
            *entry.former_aliases,
        ):
            raise Refused(
                f"the alias '{alias}' belongs to another repository; "
                "choose one with --as"
            )
    return alias


def _entry(store: Store | None, request: Request, existing: Entry | None, now: str):
    active = existing if existing and existing.state == "active" else None
    destination = (
        request.destination
        or (existing.disclosure_destination if existing else None)
        or request.default_destination
        or ""
    ).strip()
    if not destination:
        raise Refused(
            "say where the content goes: --destination TEXT, such as the model "
            "provider your client uses"
        )
    if request.structure is None:
        capabilities = active.capabilities if active else ("content",)
    else:
        capabilities = ("content", "structure") if request.structure else ("content",)
    return Entry(
        alias=_alias(store, request, existing),
        former_aliases=existing.former_aliases if existing else (),
        repo_id=request.repo_id,
        generation_id=request.generation_id,
        commit_sha=request.commit_sha,
        disclosure_destination=destination,
        capabilities=capabilities,
        clients=_clients(request, active),
        approved_at=now,
        state="active",
        revoked_at=None,
    )


def _rebound(
    old: tuple[str, ...] | None, new: tuple[str, ...]
) -> tuple[list[str], list[str]]:
    if old is None:
        return [], ["bound to named clients"]
    return (
        ["added client"] if set(new) - set(old) else [],
        ["removed client"] if set(old) - set(new) else [],
    )


def _compare(old: Entry, new: Entry) -> tuple[list[str], list[str], bool]:
    """(widenings, narrowings, whether a client binding is removed)."""
    wider, narrower, unbinds = [], [], False
    if old.generation_id != new.generation_id:
        wider.append("renewal for a new generation")
    added = set(new.capabilities) - set(old.capabilities)
    if added:
        wider.append(f"new capability: {', '.join(sorted(added))}")
    removed = set(old.capabilities) - set(new.capabilities)
    if removed:
        narrower.append(f"capability removed: {', '.join(sorted(removed))}")
    if old.disclosure_destination != new.disclosure_destination:
        wider.append("changed destination")
    if old.alias != new.alias:
        wider.append(f"renamed from '{old.alias}'")
    if old.clients is not None and new.clients is None:
        wider.append("client binding removed")
        unbinds = True
    elif new.clients is not None:
        more, fewer = _rebound(old.clients, new.clients)
        wider += more
        narrower += fewer
    return wider, narrower, unbinds


def decide(store: Store | None, request: Request, *, origin: str, now: str) -> Grant:
    existing = next(
        (e for e in (store.entries if store else ()) if e.repo_id == request.repo_id),
        None,
    )
    entry = _entry(store, request, existing, now)
    narrower: list[str] = []
    unbinds = False
    if existing is None:
        wider, action = ["new approval"], "grant"
    elif existing.state == "revoked":
        wider, action = ["approve again after revocation"], "grant"
    else:
        wider, narrower, unbinds = _compare(existing, entry)
        renewal = existing.generation_id != entry.generation_id
        action = (
            "renew" if renewal else "widen" if wider else "narrow" if narrower else None
        )
    if store and store.foundry_origin != origin:
        wider.append("the Foundry origin changes: every other approval is revoked")
        action = action if action and action != "narrow" else "widen"
    return Grant(entry, existing, action, tuple(wider), tuple(narrower), unbinds)

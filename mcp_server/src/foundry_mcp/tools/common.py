"""What every tool shares: the authority of one call, and the pin.

There are two sources of authority. ``Deps`` is the approval record read at start
(spec 027). ``StoreDeps`` is one snapshot of the approval store, read for this
call and checked again before the result leaves (spec 031 FR-020, FR-025).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

from .. import store
from ..budget import SINGLE_RECORD_TOO_LARGE, Fewer
from ..client import ProductClient
from ..config import ApprovalRecord
from ..errors import (
    ToolFailure,
    approval_revoked,
    approve_command,
    build_failure,
    revoke_command,
)
from ..registry import ToolClass
from ..scope import effective_scope, visible
from ..validation import invalid_request, require_uuid

NOT_APPROVED = (
    "Structural metadata (symbol names, paths and relationships) is not approved "
    "for this adapter."
)
NOT_APPROVED_RECOVERY = (
    "The operator must add structural_metadata_approved to the approval record "
    "and restart the adapter; no request was made."
)


class Outcome(NamedTuple):
    """A tool's answer: the structured body, the evidence-bearing part of it (for
    the evidence budget) and how to ask for less if a budget is exceeded."""

    body: dict[str, Any]
    evidence: Any
    ask_less: str
    # A paged tool also says how its answer would look with fewer records, so a
    # refusal can name a limit that fits both budgets (FR-090).
    fewer: Fewer | None = None
    records: int = 0
    # The parameter a refusal tells the caller to lower, and what to say when
    # even one record does not fit.
    knob: str = "limit"
    floor: str = SINGLE_RECORD_TOO_LARGE


@dataclass(frozen=True)
class Deps:
    """Authority from the approval record read at start."""

    approval: ApprovalRecord
    client: ProductClient
    needs: ToolClass = ToolClass.CONTENT

    def authorize(self, repo_id: object, generation_id: object) -> tuple[str, str]:
        # Structural approval first, then the pin: the refusal is the same for
        # every caller and reveals nothing (spec 028 FR-080).
        if (
            self.needs is ToolClass.STRUCTURE
            and not self.approval.structural_metadata_approved
        ):
            raise ToolFailure(
                build_failure(
                    "denied", message=NOT_APPROVED, recovery=NOT_APPROVED_RECOVERY
                )
            )
        repo = require_uuid(repo_id, "repo_id")
        gen = require_uuid(generation_id, "generation_id")
        if repo != self.approval.repo_id or gen != self.approval.generation_id:
            raise ToolFailure(build_failure("denied"))
        return repo, gen

    def select(self, alias: object) -> str:
        if alias is not None and alias != self.approval.alias:
            raise ToolFailure(build_failure("denied"))
        return self.approval.alias

    def pin(self) -> dict[str, Any]:
        a = self.approval
        return {
            "repo_id": a.repo_id,
            "generation_id": a.generation_id,
            "commit_sha": a.commit_sha,
        }

    def open_notes(self, still_current: bool) -> dict[str, Any]:
        return {}

    def adapt(self, tool: str, payload: dict[str, Any]) -> dict[str, Any]:
        return payload

    def recheck(self) -> None:
        """The record is read once; revocation is a restart."""


# --- the approval store --------------------------------------------------------


@dataclass
class StoreSession:
    """What one adapter process keeps between calls. No approval is cached."""

    path: Path
    restriction: frozenset[str] | None
    client_for: Callable[[str], ProductClient]
    # aliases this process has given out, with their repository (FR-052, FR-054)
    served: dict[str, str] = field(default_factory=dict)
    # alias -> the generation when this process first opened it (FR-024)
    opened: dict[str, str] = field(default_factory=dict)

    def read(self) -> store.Store:
        try:
            return store.read_store(self.path)
        except store.StoreError:
            raise ToolFailure(build_failure("approvals_invalid")) from None


def _denied() -> ToolFailure:
    return ToolFailure(
        build_failure(
            "denied",
            recovery=(
                "Use the repository id and generation id returned by "
                "open_repository; list_approved_repositories shows what is "
                "approved. For anything else the user must approve it with "
                f"{approve_command()}."
            ),
        )
    )


def _superseded_recovery(alias: str) -> str:
    return (
        "Call open_repository. If still_current is false, the user must renew the "
        f"approval with {approve_command(alias)}; no restart is needed."
    )


def _superseded(alias: str) -> ToolFailure:
    return ToolFailure(
        build_failure("approval_superseded", recovery=_superseded_recovery(alias))
    )


def _no_structure(alias: str) -> ToolFailure:
    return ToolFailure(
        build_failure(
            "denied",
            message=NOT_APPROVED,
            recovery=(
                "The user can approve structural metadata for this repository "
                f"with {approve_command(alias)}. Nothing is returned without it."
            ),
        )
    )


def _changed() -> ToolFailure:
    return ToolFailure(
        build_failure(
            "denied",
            message=(
                "The approval changed while this call was in progress. Nothing "
                "from it is returned."
            ),
            recovery="Call open_repository again and use the pin it returns.",
        )
    )


@dataclass
class StoreDeps:
    """Authority from one snapshot of the store, for one call."""

    session: StoreSession
    snapshot: store.Store
    client_name: str | None
    needs: ToolClass
    entry: store.Entry | None = None  # what this call was authorised against
    opening: bool = False

    @property
    def client(self) -> ProductClient:
        return self.session.client_for(self.snapshot.foundry_origin)

    def scope(self) -> tuple[store.Entry, ...]:
        return effective_scope(
            self.snapshot, self.session.restriction, self.client_name
        )

    def _visible(self, entry: store.Entry) -> bool:
        return visible(entry, self.session.restriction, self.client_name)

    def _of(self, snapshot: store.Store, repo_id: str) -> store.Entry | None:
        return next((e for e in snapshot.entries if e.repo_id == repo_id), None)

    def authorize(self, repo_id: object, generation_id: object) -> tuple[str, str]:
        repo = require_uuid(repo_id, "repo_id")
        gen = require_uuid(generation_id, "generation_id")
        entry = next((e for e in self.scope() if e.repo_id == repo), None)
        if entry is None:
            # Only the holder of a revoked entry's identifiers is told (FR-052).
            held = self._of(self.snapshot, repo)
            if (
                held is not None
                and held.state == "revoked"
                and held.generation_id == gen
                and self._visible(held)
            ):
                # The identifiers alone do not earn the alias (FR-054).
                known = held.alias if held.alias in self.session.served else None
                raise ToolFailure(approval_revoked(known))
            raise _denied()
        if entry.generation_id != gen:
            raise _superseded(entry.alias)
        if self.needs is ToolClass.STRUCTURE and "structure" not in entry.capabilities:
            raise _no_structure(entry.alias)
        self.entry = entry
        return repo, gen

    def select(self, alias: object) -> str:
        scope = self.scope()
        if alias is None:
            if len(scope) > 1:
                raise invalid_request(
                    "Several repositories are approved: name one with alias. "
                    "list_approved_repositories shows them."
                )
            entry = scope[0] if scope else None
        else:
            entry = next((e for e in scope if e.alias == alias), None)
        if entry is None:
            repo = self.session.served.get(alias) if isinstance(alias, str) else None
            held = None if repo is None else self._of(self.snapshot, repo)
            if held is not None and held.state == "revoked" and self._visible(held):
                raise ToolFailure(approval_revoked(held.alias))
            raise _denied()
        self.entry = entry
        self.opening = True
        return entry.alias

    def pin(self) -> dict[str, Any]:
        assert self.entry is not None
        return {
            "repo_id": self.entry.repo_id,
            "generation_id": self.entry.generation_id,
            "commit_sha": self.entry.commit_sha,
        }

    def open_notes(self, still_current: bool) -> dict[str, Any]:
        assert self.entry is not None
        first = self.session.opened.get(self.entry.alias)
        notes: dict[str, Any] = {
            "changed_since_first_open": first is not None
            and first != self.entry.generation_id
        }
        if not still_current:
            notes["next_step"] = (
                "Foundry has a newer generation. The user can renew the approval "
                f"with {approve_command(self.entry.alias)}."
            )
        return notes

    def adapt(self, tool: str, payload: dict[str, Any]) -> dict[str, Any]:
        """The next step for an upstream answer, in terms of the store."""
        if self.entry is None:
            return payload
        alias = self.entry.alias
        if payload.get("upstream_code") == "stale":
            return {**payload, "recovery": _superseded_recovery(alias)}
        if tool == "open_repository" and payload.get("upstream_code") == "unavailable":
            return {
                **payload,
                "recovery": (
                    "The repository has no ready generation (it was deleted or is "
                    "being ingested). Wait, or the user can revoke it with "
                    f"{revoke_command(alias)}."
                ),
            }
        return payload

    def recheck(self) -> None:
        """Immediately before a result leaves: has the entry this call used
        changed? If so the result, success or failure, is discarded (FR-025)."""
        old = self.entry
        if old is None:
            return
        now = self.session.read()
        new = self._of(now, old.repo_id)
        if new is None or not self._visible(new):
            raise _changed()
        if new.state == "revoked":
            raise ToolFailure(approval_revoked(old.alias))
        if new.generation_id != old.generation_id:
            raise _superseded(old.alias)
        if self.needs is ToolClass.STRUCTURE and "structure" not in new.capabilities:
            raise _no_structure(old.alias)
        if (
            new.capabilities != old.capabilities
            or now.foundry_origin != self.snapshot.foundry_origin
        ):
            raise _changed()
        self.session.served[old.alias] = old.repo_id
        if self.opening:
            self.session.opened.setdefault(old.alias, old.generation_id)


# --- what the tools call -------------------------------------------------------


def authorize(
    deps: Deps | StoreDeps, repo_id: object, generation_id: object
) -> tuple[str, str]:
    """Validate the pin and refuse anything but an approved repository and
    generation with the capability this tool needs, before any request is made
    (spec 027 FR-018, spec 031 FR-021, FR-031)."""
    return deps.authorize(repo_id, generation_id)


def pin(deps: Deps | StoreDeps) -> dict[str, Any]:
    return deps.pin()

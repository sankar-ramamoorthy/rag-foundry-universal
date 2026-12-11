"""Persistent gateway settings: approvals and ceilings (spec 022 FR-018 to
FR-020, FR-026, FR-054, FR-055).

One file, ``settings.json`` in the state directory, written atomically under a lock
and read on every use, so a change applies at once to every worker and needs no
restart. While the file is absent the built-in ceilings and the built-in approval
for the standard local Ollama apply. A file that exists but cannot be read refuses
service rather than falling back: approvals cannot be known, and falling back
could loosen a limit.

An update is checked as a whole before anything is written. An invalid one leaves
the previous settings in force.
"""

from __future__ import annotations

import copy
import json
import secrets
import time
from pathlib import Path
from typing import Any, Dict, Optional

from src.gateway import connections, credentials, limits, prices, store
from src.gateway.errors import GatewayError

VERSION = 1
BUILTIN_APPROVAL_ID = "builtin"
_APPROVAL_FIELDS = ("id", "kind", "name", "provider", "address", "approved_at")
_UPDATE_KEYS = ("ceilings", "approve", "withdraw", "local_ollama", "prices")


class SettingsUnreadable(Exception):
    """The settings file exists but cannot be trusted."""


def settings_path() -> Path:
    return credentials.state_dir() / "settings.json"


def _defaults() -> Dict[str, Any]:
    return {
        "version": VERSION,
        "ceilings": dict(limits.BUILTIN),
        "local_ollama": {"enabled": True, "id": BUILTIN_APPROVAL_ID},
        "approvals": [],
        "prices": [],
    }


def _whole_number(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_stored(data: Any) -> Dict[str, Any]:
    """Raise SettingsUnreadable unless ``data`` is a well-formed settings file."""
    try:
        if not isinstance(data, dict) or data.get("version") != VERSION:
            raise ValueError("version")
        ceilings = data["ceilings"]
        # Exactly the expected fields: a file that lacks one is damaged, and the
        # missing limit must not quietly come back as a built-in default.
        if not isinstance(ceilings, dict) or set(ceilings) != set(limits.BUILTIN):
            raise ValueError("ceilings")
        for name, value in ceilings.items():
            if not _whole_number(value) or not 0 < value <= limits.HIGHEST[name]:
                raise ValueError("ceilings")
        local = data["local_ollama"]
        if not isinstance(local["enabled"], bool) or not isinstance(local["id"], str):
            raise ValueError("local_ollama")
        approvals = data["approvals"]
        if not isinstance(approvals, list):
            raise ValueError("approvals")
        for approval in approvals:
            if approval["kind"] not in connections.IDENTITY_KINDS or not all(
                isinstance(approval[f], str) for f in _APPROVAL_FIELDS
            ):
                raise ValueError("approvals")
        # A file that predates prices has none; one that has them must be sound. The
        # same rules check an administrator's input (spec 022 FR-057).
        declared = prices.check_list(data.get("prices", []))
    except (KeyError, TypeError, ValueError) as exc:
        raise SettingsUnreadable("the settings file is malformed") from exc
    return {**data, "ceilings": dict(ceilings), "prices": declared}


def load() -> Dict[str, Any]:
    """The stored settings, the defaults while there is no file, or
    ``SettingsUnreadable``. Only a file that genuinely does not exist means
    defaults; any other failure to read it (permission, a directory in its place,
    damage) refuses, because approvals cannot then be known."""
    if not credentials.state_usable():
        raise SettingsUnreadable("the gateway state directory is not configured")
    try:
        text = settings_path().read_text(encoding="utf-8")
    except FileNotFoundError:
        return _defaults()
    except OSError as exc:
        raise SettingsUnreadable("the settings file cannot be read") from exc
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise SettingsUnreadable("the settings file cannot be read") from exc
    return _check_stored(data)


def view(
    data: Dict[str, Any], registry: Any = None, now: Optional[float] = None
) -> Dict[str, Any]:
    """What the admin route shows: no fingerprints. Each declared price carries its
    status, worked out from one reading of the registry."""
    registry = registry or connections.get_registry()
    moment = int(time.time() if now is None else now)
    return {
        "ceilings": dict(data["ceilings"]),
        "local_ollama": {"enabled": data["local_ollama"]["enabled"]},
        "approvals": [
            {k: a[k] for k in ("id", "kind", "name", "provider", "approved_at")}
            for a in data["approvals"]
        ],
        "prices": prices.view(data, registry, moment),
    }


def _bad(message: str, field: str) -> GatewayError:
    return GatewayError.of("invalid_request", message, field=field)


def _apply_ceilings(data: Dict[str, Any], changes: Any) -> None:
    if not isinstance(changes, dict):
        raise _bad("must be an object", "ceilings")
    for name, value in changes.items():
        field = f"ceilings.{name}"
        if name not in limits.HIGHEST:
            raise _bad("is not a ceiling", field)
        if not _whole_number(value) or value <= 0:
            raise _bad("must be a positive whole number", field)
        if value > limits.HIGHEST[name]:
            raise GatewayError.of(
                "over_ceiling",
                "is above the highest value that can be set",
                field=field,
                limit=limits.HIGHEST[name],
            )
        data["ceilings"][name] = value


def _identities(items: Any, field: str) -> list[tuple[str, str]]:
    if not isinstance(items, list):
        raise _bad("must be a list", field)
    found = []
    for item in items:
        if (
            not isinstance(item, dict)
            or item.get("kind") not in connections.IDENTITY_KINDS
            or not isinstance(item.get("name"), str)
            or not item["name"]
        ):
            raise _bad("each entry needs a kind and a name", field)
        found.append((item["kind"], item["name"]))
    return found


def _apply_approvals(data: Dict[str, Any], body: Dict[str, Any], registry: Any) -> None:
    approvals = data["approvals"]
    for kind, name in _identities(body.get("withdraw", []), "withdraw"):
        remaining = [a for a in approvals if (a["kind"], a["name"]) != (kind, name)]
        if len(remaining) == len(approvals):
            raise _bad(f"{kind} '{name}' is not approved", "withdraw")
        approvals[:] = remaining
    for kind, name in _identities(body.get("approve", []), "approve"):
        fresh = connections.make_approval(kind, name, registry)
        for index, existing in enumerate(approvals):
            if (existing["kind"], existing["name"]) == (kind, name):
                same = (existing["provider"], existing["address"]) == (
                    fresh["provider"],
                    fresh["address"],
                )
                if not same:
                    approvals[index] = fresh  # a new connection: a new identifier
                break
        else:
            approvals.append(fresh)


def _apply_local(data: Dict[str, Any], enabled: Any) -> None:
    if not isinstance(enabled, bool):
        raise _bad("must be true or false", "local_ollama")
    local = data["local_ollama"]
    if enabled and not local["enabled"]:
        local.update(enabled=True, id=secrets.token_hex(8))  # a renewed approval
    elif not enabled:
        local["enabled"] = False


def _apply_all(data: Dict[str, Any], body: Dict[str, Any], registry: Any, moment: int):
    """Every part of an update, in order, to ``data``. One reading of the registry
    serves them all."""
    if "ceilings" in body:
        _apply_ceilings(data, body["ceilings"])
    _apply_approvals(data, body, registry)
    if "local_ollama" in body:
        _apply_local(data, body["local_ollama"])
    if "prices" in body:
        prices.apply_update(data, body["prices"], registry, moment)


def apply_update(
    body: Any, now: Optional[float] = None, *, admin_view: bool = False
) -> Dict[str, Any]:
    """Check and apply an administrator's update as a whole; return the new
    settings or their administrative view. Nothing is written unless every part
    is valid. Prices are checked against the settings the
    update produces, so an approval and its price can be made together and an
    invalid price keeps every other change from being stored."""
    if not isinstance(body, dict):
        raise _bad("the body must be a JSON object", "body")
    for key in body:
        if key not in _UPDATE_KEYS:
            raise _bad("is not a setting", str(key))
    path = settings_path()
    if not body:  # nothing to change: read, never write, never take the lock
        try:
            data = load()
            return view(data, now=now) if admin_view else data
        except SettingsUnreadable as exc:
            raise GatewayError.of(
                "gateway_unavailable", "the settings file cannot be read"
            ) from exc
    try:
        with store.locked(path.with_suffix(".json.lock")):
            data = load()
            registry = connections.get_registry()
            moment = int(time.time() if now is None else now)
            _apply_all(data, body, registry, moment)
            checked = _check_stored(copy.deepcopy(data))
            result = view(checked, registry, moment) if admin_view else checked
            store.atomic_write(path, json.dumps(checked, indent=2, sort_keys=True))
    except SettingsUnreadable as exc:
        raise GatewayError.of(
            "gateway_unavailable", "the settings file cannot be read"
        ) from exc
    except OSError as exc:
        raise GatewayError.of(
            "gateway_unavailable", "the settings could not be saved"
        ) from exc
    return result

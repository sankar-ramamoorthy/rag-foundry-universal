"""Effective scope: state, alias restriction and client binding (spec 031
FR-040, FR-041, FR-044)."""

from __future__ import annotations

import pytest
from store_helpers import revoked, store_data, store_entry

from foundry_mcp import scope, store

pytestmark = pytest.mark.unit

REPO_B = "44444444-4444-4444-8444-444444444444"


def parsed(*entries):
    return store.parse_store(store_data(*entries))


def aliases(loaded, restriction=None, client="claude-code"):
    return [e.alias for e in scope.effective_scope(loaded, restriction, client)]


A = store_entry(alias="a")
B = store_entry(alias="b", repo_id=REPO_B)


def test_every_active_entry_is_in_an_unrestricted_scope():
    assert aliases(parsed(A, B)) == ["a", "b"]


def test_a_revoked_entry_is_out_of_scope_but_still_visible_to_its_holder():
    loaded = parsed(revoked(alias="a"))
    assert aliases(loaded) == []
    assert scope.visible(loaded.entries[0], None, "claude-code")


def test_a_restriction_names_current_aliases_only():
    loaded = parsed(store_entry(alias="a", former_aliases=["old"]), B)
    assert aliases(loaded, frozenset({"a"})) == ["a"]
    assert aliases(loaded, frozenset({"old"})) == []
    assert aliases(loaded, frozenset({"unknown"})) == []


@pytest.mark.parametrize(
    ("client", "expected"),
    [
        ("claude-code", ["a"]),
        ("codex", ["a"]),
        ("Claude-Code", []),
        ("mcp", []),
        ("", []),
        (None, []),
    ],
)
def test_a_bound_entry_is_seen_only_by_a_listed_name(client, expected):
    loaded = parsed(store_entry(alias="a", clients=["claude-code", "codex"]))
    assert aliases(loaded, client=client) == expected


def test_an_unbound_entry_is_seen_by_a_client_that_reports_no_name():
    assert aliases(parsed(A), client=None) == ["a"]


@pytest.mark.parametrize(
    ("restriction", "client"),
    [(frozenset({"a"}), "claude-code"), (None, "someone-else")],
    ids=["restricted", "unbound"],
)
def test_an_entry_outside_scope_is_the_same_as_an_absent_one(restriction, client):
    hidden = store_entry(alias="b", repo_id=REPO_B, clients=["claude-code"])
    if restriction is None:
        both, alone = parsed(A, hidden), parsed(A)
    else:
        both, alone = parsed(A, B), parsed(A)
    assert scope.effective_scope(both, restriction, client) == scope.effective_scope(
        alone, restriction, client
    )

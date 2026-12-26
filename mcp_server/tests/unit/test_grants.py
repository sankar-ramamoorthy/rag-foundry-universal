"""What a change needs before it is made (spec 031 FR-002, FR-003, FR-044, FR-046)."""

import pytest

from foundry_mcp import grants
from foundry_mcp.store import parse_store

from fake_foundry import COMMIT, GEN_ID, NEW_GEN_ID, REPO_ID
from store_helpers import ORIGIN, REPO_B, WHEN, revoked, store_data, store_entry


def store(*entries):
    return parse_store(store_data(*entries))


def request(**over):
    fields = {
        "repo_id": REPO_ID,
        "generation_id": GEN_ID,
        "commit_sha": COMMIT,
        "default_alias": "httpx",
    }
    fields.update(over)
    return grants.Request(**fields)


def decide(current, origin=ORIGIN, **over):
    return grants.decide(current, request(**over), origin=origin, now=WHEN)


BOUND = store(store_entry(clients=["claude-code"]))


def test_a_new_approval_needs_confirmation_and_a_client_choice():
    with pytest.raises(grants.Refused, match="--client"):
        decide(None, destination="d")
    grant = decide(None, destination="d", clients=("codex",))
    assert grant.action == "grant" and grant.reasons
    assert grant.entry.capabilities == ("content",)
    assert grant.entry.alias == "httpx"


def test_a_new_approval_needs_a_destination():
    with pytest.raises(grants.Refused, match="--destination"):
        decide(None, any_client=True)


def test_renewal_keeps_binding_destination_and_capabilities():
    current = store(
        store_entry(clients=["claude-code"], capabilities=["content", "structure"])
    )
    grant = decide(current, generation_id=NEW_GEN_ID)
    assert grant.action == "renew" and grant.reasons and not grant.unbinds
    assert grant.entry.clients == ("claude-code",)
    assert grant.entry.capabilities == ("content", "structure")
    assert grant.entry.alias == "httpx-dev"


@pytest.mark.parametrize(
    "change",
    [
        {"structure": True},
        {"destination": "a remote model"},
        {"clients": ("claude-code", "codex")},
        {"alias": "renamed"},
    ],
)
def test_widening_needs_confirmation(change):
    grant = decide(BOUND, **change)
    assert grant.action == "widen" and grant.reasons


def test_a_new_origin_needs_confirmation():
    grant = decide(BOUND, origin="http://elsewhere.test")
    assert any("origin" in reason for reason in grant.reasons)


def test_removing_a_binding_is_flagged_for_its_own_confirmation():
    grant = decide(BOUND, any_client=True)
    assert grant.unbinds and grant.reasons
    assert grant.entry.clients is None


def test_an_unbound_entry_stays_unbound_without_a_second_confirmation():
    grant = decide(store(store_entry()), any_client=True)
    assert not grant.unbinds and grant.action is None


@pytest.mark.parametrize(
    "current, change",
    [
        (
            store(store_entry(capabilities=["content", "structure"])),
            {"structure": False},
        ),
        (
            store(store_entry(clients=["claude-code", "codex"])),
            {"clients": ("codex",)},
        ),
        (store(store_entry()), {"clients": ("codex",)}),
    ],
)
def test_narrowing_needs_no_confirmation(current, change):
    grant = decide(current, **change)
    assert grant.action == "narrow" and not grant.reasons


def test_nothing_to_change():
    assert decide(BOUND).action is None


def test_approving_again_after_revocation_starts_from_nothing():
    current = store(revoked(capabilities=["content", "structure"]))
    with pytest.raises(grants.Refused, match="--client"):
        decide(current)
    grant = decide(current, any_client=True)
    assert grant.action == "grant" and grant.entry.capabilities == ("content",)
    assert grant.entry.state == "active" and not grant.unbinds


def test_an_alias_of_another_repository_is_refused():
    current = store(store_entry(alias="httpx", repo_id=REPO_B, former_aliases=["old"]))
    for alias in ("httpx", "old"):
        with pytest.raises(grants.Refused, match="alias"):
            decide(current, alias=alias, destination="d", any_client=True)


def test_both_client_options_are_refused():
    with pytest.raises(grants.Refused):
        decide(BOUND, clients=("codex",), any_client=True)

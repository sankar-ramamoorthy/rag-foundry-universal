"""FR-052 / AC-41 and spec 030: exercise the actual startup hook and all
evidence routes, with a repository list and without one."""

import sys
from uuid import UUID

import pytest

from harness import ROOT, docker
from matrix import (
    HUNDRED,
    MALFORMED_POLICIES,
    MALFORMED_POLICY_IDS,
    REPO,
    ROUTES,
    SECOND,
)

sys.path.insert(0, str(ROOT / "scripts"))
import investigation_preflight as preflight  # noqa: E402

OUTSIDE = str(UUID(int=3))


def check_reads(lab, host, repo, permitted, *, with_pass=False):
    targets = []
    for _, _, target, mock in ROUTES:
        if mock == "orch":
            path = target.replace(REPO, repo)
            separator = "&" if "?" in path else "?"
            targets.append(
                f"{path}{separator}repo_id={REPO}&path=%2Fv1%2Frepos%2F{SECOND}"
            )
    assert len(targets) == 4
    mark = lab.mark("orch", "llm", "runtime")
    results = lab.send(
        "c-inv",
        [
            {"id": i, "host": host, "port": 8080, "method": "GET", "target": t}
            for i, t in enumerate(targets)
        ],
    )
    seen = lab.seen_since(mark)
    assert not seen["runtime"] and not seen["llm"]
    forwarded = targets
    if with_pass:
        # Spec 030: same repository, operation and query bytes, on the routes
        # that require a per-run pass.
        forwarded = [
            t.replace("/v1/repos/", "/v1/investigation-evidence/repos/", 1)
            for t in targets
        ]
    assert [r["target"] for r in seen["orch"]] == (forwarded if permitted else [])
    assert [r["status"] for r in results] == [200 if permitted else 404] * 4


def test_unlisted_repository_never_forwarded(lab):
    check_reads(lab, "investigation-gate", OUTSIDE, False)
    check_reads(lab, "investigation-gate", REPO.upper(), False)


@pytest.mark.parametrize("policy", [None, "", "*"], ids=["unset", "empty", "star"])
def test_no_list_admits_every_canonical_id_and_requires_the_pass(lab, policy):
    try:
        lab.gate("open", {}, "gate-open", policy=policy)
        # The preflight compares these files whole; they must be what it expects.
        for name, expected in [
            ("repositories", preflight.KEYS_HEADER + preflight.ANY_REPOSITORY_KEY),
            ("forward", preflight.FORWARD_HEADER + preflight.PASS_FORWARD),
        ]:
            done = lab.exec("open", "cat", f"/etc/nginx/conf.d/{name}.inc")
            assert done.stdout == expected, name
        for repo in (REPO, SECOND, OUTSIDE):
            check_reads(lab, "gate-open", repo, True, with_pass=True)
        for spelling in (SECOND.replace("-", ""), "ABCDEF00" + REPO[8:]):
            check_reads(lab, "gate-open", spelling, False)

        # The other routes are forwarded as before, under their own paths.
        for client, listener, method, target, mock in [
            ("c-inv", 8080, "GET", "/v1/gateway/limits", "llm"),
            ("c-rag", 8081, "GET", "/v1/capabilities", "runtime"),
        ]:
            mark = lab.mark(mock)
            lab.send(
                client,
                [
                    {
                        "id": 1,
                        "host": "gate-open",
                        "port": listener,
                        "method": method,
                        "target": target,
                    }
                ],
            )
            assert [r["target"] for r in lab.seen_since(mark)[mock]] == [target]
    finally:
        lab.remove("open")


def test_policy_recreation(lab):
    for policy in ([REPO], [REPO, SECOND], [SECOND], HUNDRED):
        try:
            lab.gate("policy", {}, "gate-policy", policy=",".join(policy))
            for repo in (REPO, SECOND, OUTSIDE, HUNDRED[-1]):
                check_reads(lab, "gate-policy", repo, repo in policy)
        finally:
            lab.remove("policy")


def assert_invalid(lab, policy, interface="invest0"):
    try:
        name = lab.gate(
            "bad", {}, "gate-bad", policy=policy, healthy=False, interface=interface
        )
        result = docker("wait", name, timeout=10)
        assert result.stdout.strip() == "1"
        logs = lab.logs(name)
        assert "invalid interfaces or repository policy" in logs
        assert REPO not in logs and "CANARY" not in logs
    finally:
        lab.remove("bad")


@pytest.mark.parametrize("policy", MALFORMED_POLICIES, ids=MALFORMED_POLICY_IDS)
def test_malformed_policy_prevents_startup(lab, policy):
    assert_invalid(lab, policy)


def test_unnamed_network_prevents_startup(lab):
    assert_invalid(lab, REPO, "eth9")


def test_network_discovery_rejects_ambiguity(lab):
    # Run the image's parser in isolation against synthetic ip output.
    links = "1: invest0@if5: <UP>\n2: foundry0@if6: <UP>\n"
    inv = "1: invest0 inet 192.0.2.129/25 scope global\n"
    rag = "2: foundry0 inet 198.51.100.1/24 scope global\n"
    for records in (
        inv,
        inv + inv + rag,
        inv + rag.replace("198.51.100.1", "192.0.2.1"),
        inv + rag + "2: foundry0 inet6 ::1/128 scope host\n",
        inv + rag + "3: eth9: <UP>\n",
        inv + rag.replace("198.51.100.1", "127.0.0.1"),
    ):
        result = docker(
            "exec",
            "-i",
            "gate",
            "awk",
            "-f",
            "/etc/nginx/policy.awk",
            input=links + records,
            check=False,
        )
        assert result.returncode == 1, records

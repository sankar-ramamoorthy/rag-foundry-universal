"""FR-052 / AC-41: exercise the actual startup hook and all evidence routes."""

from uuid import UUID

import pytest

from harness import docker
from matrix import REPO, ROUTES

SECOND = str(UUID(int=2))
OUTSIDE = str(UUID(int=3))
HUNDRED = [str(UUID(int=i)) for i in range(1, 101)]


def check_reads(lab, host, repo, permitted):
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
    assert [r["target"] for r in seen["orch"]] == (targets if permitted else [])
    assert [r["status"] for r in results] == [200 if permitted else 404] * 4


def test_unlisted_repository_never_forwarded(lab):
    check_reads(lab, "investigation-gate", OUTSIDE, False)
    check_reads(lab, "investigation-gate", REPO.upper(), False)


@pytest.mark.parametrize("policy", [None, ""])
def test_missing_or_empty_denies_all(lab, policy):
    try:
        lab.gate("empty", {}, "gate-empty", policy=policy)
        check_reads(lab, "gate-empty", REPO, False)
        check_reads(lab, "gate-empty", OUTSIDE, False)
    finally:
        lab.remove("empty")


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


@pytest.mark.parametrize(
    "policy",
    [
        REPO.upper(),
        REPO.replace("-", ""),
        " " + REPO,
        REPO + " ",
        REPO + ",",
        "," + REPO,
        REPO + ",," + SECOND,
        REPO + "," + REPO,
        REPO + ",bad",
        REPO + ";CANARY",
        REPO + "\nCANARY",
        ",".join(HUNDRED + [REPO]),
    ],
    ids=[
        "uppercase",
        "compact",
        "leading-space",
        "trailing-space",
        "trailing-comma",
        "leading-comma",
        "empty-entry",
        "duplicate",
        "partial",
        "syntax",
        "newline",
        "101",
    ],
)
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

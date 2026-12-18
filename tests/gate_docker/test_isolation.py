"""Network membership and cross-listener / cross-network isolation (spec 023
FR-041, FR-045, FR-048, FR-049, AC-11, AC-36, AC-40).

AC-40 checks every source, listener and route against all mock request logs.
"""

import pytest

from matrix import ROUTES, CALLER

CLIENTS = ["c-rag", "c-inv"]
MOCKS = ["orch", "llm", "runtime"]
GATE = "investigation-gate"


def auth(lab, mock):
    token = {"llm": lab.tokens["gateway"], "runtime": lab.tokens["runtime"]}.get(mock)
    return {"Authorization": f"Bearer {token}"} if token else {}


@pytest.mark.parametrize("client", CLIENTS)
@pytest.mark.parametrize("port", [8080, 8081])
def test_source_listener_matrix(lab, client, port):
    # One representative per route, with extra spellings tested by test_allowlist.
    assert len(ROUTES) == 12
    for listener, method, target, mock in ROUTES:
        allowed = port == listener and CALLER[port] == client
        mark = lab.mark(*MOCKS)
        (result,) = lab.send(
            client,
            [
                {
                    "id": 1,
                    "host": GATE,
                    "port": port,
                    "method": method,
                    "target": target,
                    "headers": auth(lab, mock),
                }
            ],
        )
        seen = lab.seen_since(mark)
        actual = [
            (name, r["method"], r["target"])
            for name, rows in seen.items()
            for r in rows
        ]
        assert actual == ([(mock, method, target)] if allowed else []), (
            client,
            port,
            target,
            actual,
        )
        assert result["status"] == (200 if allowed else 404), result
        print(
            "AC40",
            client,
            port,
            method,
            target,
            result["status"],
            *[len(seen[m]) for m in MOCKS],
        )


@pytest.mark.parametrize("client", CLIENTS)
def test_direct_addresses_and_forged_source(lab, client):
    other = "c-rag" if client == "c-inv" else "c-inv"
    fake = lab.ip(other, lab.rag if other == "c-rag" else lab.inv)
    headers = {"Forwarded": f"for={fake}", "X-Forwarded-For": fake, "X-Real-IP": fake}
    local = lab.inv if client == "c-inv" else lab.rag
    for net in (local, lab.rag if local == lab.inv else lab.inv):
        for port, target, mock in [
            (8080, "/v1/gateway/limits", "llm"),
            (8081, "/v1/capabilities", "runtime"),
        ]:
            mark = lab.mark(*MOCKS)
            (result,) = lab.send(
                client,
                [
                    {
                        "id": 1,
                        "host": lab.ip("gate", net),
                        "port": port,
                        "method": "GET",
                        "target": target,
                        "headers": headers | auth(lab, mock),
                    }
                ],
            )
            seen = lab.seen_since(mark)
            print(
                "DIRECT",
                client,
                "local" if net == local else "other",
                port,
                result.get("status", result.get("error")),
            )
            if net != local and result.get("error") in (
                "TimeoutError",
                "OSError",
                "ConnectionRefusedError",
            ):
                assert not any(seen.values())
                continue
            allowed = CALLER[port] == client
            assert result["status"] == (200 if allowed else 404)
            assert [m for m, v in seen.items() for _ in v] == (
                [mock] if allowed else []
            )


def test_loopback_is_not_a_peer(lab):
    mark = lab.mark(*MOCKS)
    for port, path in [(8080, "gateway/limits"), (8081, "capabilities")]:
        response = lab.exec(
            "gate",
            "wget",
            "-S",
            "-O",
            "/dev/null",
            f"http://127.0.0.1:{port}/v1/{path}",
        )
        assert "404" in response.stderr
    assert not any(lab.seen_since(mark).values())


def test_network_membership_matches_the_design(lab):
    inv_members, inv = lab.network_members(lab.inv)
    rag_members, rag = lab.network_members(lab.rag)

    assert inv["Internal"] is True
    assert not rag["Internal"]
    assert inv_members == sorted(["c-inv", "gate", "gatefast", "gatenoup", "runtime"])
    # Foundry's services (the stand-ins) are not on the investigation network,
    # and the runtime is not on the general one.
    assert not {"orch", "llm"} & set(inv_members)
    assert "runtime" not in rag_members
    # The gate is on exactly these two networks.
    nets = set(lab.inspect("gate")["NetworkSettings"]["Networks"])
    assert nets == {lab.rag, lab.inv}


def test_from_the_runtime_network_foundry_services_cannot_be_reached_directly(lab):
    orch_ip = lab.ip("orch", lab.rag)
    llm_ip = lab.ip("llm", lab.rag)
    jobs = [
        {
            "id": i,
            "host": h,
            "port": p,
            "method": "GET",
            "target": "/",
            "headers": {},
            "timeout": 5,
        }
        for i, (h, p) in enumerate(
            [
                ("rag_orchestrator", 8000),
                ("llm_service", 8000),
                (orch_ip, 8000),
                (llm_ip, 8000),
            ]
        )
    ]
    results = lab.send("c-inv", jobs, timeout=120)
    assert all("error" in r for r in results), results


def test_from_the_general_network_the_runtime_cannot_be_reached_directly(lab):
    runtime_ip = lab.ip("runtime", lab.inv)
    jobs = [
        {
            "id": i,
            "host": h,
            "port": 8088,
            "method": "GET",
            "target": "/",
            "headers": {},
            "timeout": 5,
        }
        for i, h in enumerate(["periagent", runtime_ip])
    ]
    results = lab.send("c-rag", jobs, timeout=120)
    assert all("error" in r for r in results), results


@pytest.mark.parametrize("client", CLIENTS)
def test_the_health_listener_is_not_reachable_from_any_network(lab, client):
    results = lab.send(
        client,
        [
            {
                "id": 1,
                "host": GATE,
                "port": 8082,
                "method": "GET",
                "target": "/healthz",
                "headers": {},
                "timeout": 5,
            }
        ],
    )
    assert results[0].get("error") in (
        "ConnectionRefusedError",
        "TimeoutError",
        "OSError",
    ), results


@pytest.mark.parametrize("client", CLIENTS)
def test_gate_does_not_forward_the_health_path_to_any_service(lab, client):
    mark = lab.mark(*MOCKS)
    lab.send(
        client,
        [
            {
                "id": i,
                "host": GATE,
                "port": p,
                "method": "GET",
                "target": "/healthz",
                "headers": {},
            }
            for i, p in enumerate((8080, 8081))
        ],
    )
    assert all(not v for v in lab.seen_since(mark).values())


def test_runtime_has_no_off_link_path(lab):
    """Require a routing failure, not a failed DNS lookup or a silent HTTP server."""
    from harness import docker

    _, inv = lab.network_members(lab.inv)
    assert inv["Options"]["com.docker.network.bridge.gateway_mode_ipv4"] == "isolated"
    assert not inv["EnableIPv6"]
    _, rag = lab.network_members(lab.rag)
    host = rag["IPAM"]["Config"][0]["Gateway"]
    probe = """
import errno, socket, sys
with socket.socket() as s:
    s.settimeout(3)
    result = s.connect_ex((sys.argv[1], int(sys.argv[2])))
    print("blocked" if result == errno.ENETUNREACH else result)
"""

    def connect(client, address, port):
        return docker(
            "exec", lab._name(client), "python", "-c", probe, address, str(port)
        ).stdout.strip()

    ipv6 = lab.exec(
        "runtime",
        "sh",
        "-c",
        "if [ -e /proc/net/if_inet6 ]; then cat /proc/net/if_inet6; fi",
        check=True,
    ).stdout
    assert all(line.split()[-1] == "lo" for line in ipv6.splitlines())
    # Same client can reach the gate, and both mock upstreams really listen.
    assert connect("runtime", lab.ip("gate", lab.inv), 8080) == "0"
    for short in ("llm", "orch"):
        address = lab.ip(short, lab.rag)
        assert connect("c-rag", address, 8000) == "0"
        assert connect("runtime", address, 8000) == "blocked"
    for port in (11434, 8001, 8002, 8003, 8004, 7860, 5434, 8080):
        assert connect("runtime", host, port) == "blocked"

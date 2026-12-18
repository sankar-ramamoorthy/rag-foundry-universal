"""Offline controls for the Linux-only network checks."""

import pytest

from scripts.check_linux_ollama import (
    BRIDGE,
    CLIENTS,
    candidate,
    check_attached,
    check_free,
)

SUBNET, GW = "172.30.219.0/29", "172.30.219.1"
NET = candidate(SUBNET, GW)


@pytest.mark.parametrize(
    "subnet, gateway",
    [("0.0.0.0/0", GW), ("192.0.2.0/29", "192.0.2.1"), (SUBNET, "172.30.219.2")],
)
def test_bad_candidate(subnet, gateway):
    with pytest.raises(ValueError):
        candidate(subnet, gateway)


def test_conflicts():
    check_free(NET, [], [{"dst": "default"}], [])
    with pytest.raises(ValueError, match="bridge"):
        check_free(NET, [{"ifname": BRIDGE}], [], [])
    with pytest.raises(ValueError, match="host route"):
        check_free(NET, [], [{"dst": "172.30.0.0/16"}], [])
    with pytest.raises(ValueError, match="Docker subnet"):
        check_free(NET, [], [], [{"IPAM": {"Config": [{"Subnet": SUBNET}]}}])


@pytest.mark.parametrize("change", ["outsider", "alias", "url", "extra", "stopped"])
def test_client_drift(change):
    name = "demo_ollama-clients"
    network = {
        "Name": name,
        "Driver": "bridge",
        "Internal": True,
        "EnableIPv6": False,
        "Containers": dict.fromkeys(CLIENTS),
        "IPAM": {"Config": [{"Subnet": SUBNET, "Gateway": GW}]},
        "Options": {"com.docker.network.bridge.name": BRIDGE},
    }
    clients = [
        {
            "Id": service,
            "State": {"Running": True},
            "Config": {
                "Env": [],
                "Labels": {
                    "com.docker.compose.project": "demo",
                    "com.docker.compose.oneoff": "False",
                    "com.docker.compose.service": service,
                },
            },
            "NetworkSettings": {"Networks": {name: {}}},
            "HostConfig": {"ExtraHosts": [f"host.docker.internal:{GW}"]},
        }
        for service in CLIENTS
    ]
    check_attached(NET, "demo", network, clients)
    first = clients[0]
    if change == "outsider":
        first["Config"]["Labels"]["com.docker.compose.service"] = "investigation_gate"
    elif change == "alias":
        first["HostConfig"]["ExtraHosts"] = []
    elif change == "url":
        first["Config"]["Env"] = ["OLLAMA_BASE_URL=http://wrong.invalid"]
    elif change == "extra":
        network["Containers"]["stranger"] = {}
    else:
        first["State"]["Running"] = False
    with pytest.raises(ValueError):
        check_attached(NET, "demo", network, clients)

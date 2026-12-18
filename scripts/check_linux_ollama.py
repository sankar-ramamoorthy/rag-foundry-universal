"""Read-only native Linux checks. Run on the local Docker host with exported IPAM."""

import argparse
import ipaddress
import json
import os
import subprocess

BRIDGE = "br-fdy-ollama"
CLIENTS = {"ingestion_service", "llm_service", "rag_orchestrator"}


def read(*args):
    return json.loads(subprocess.check_output(args, text=True))


class Conflict(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Conflict(reason)


def candidate(subnet, gateway):
    net = ipaddress.IPv4Network(subnet)
    private = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    require(
        net.prefixlen == 29
        and any(net.subnet_of(ipaddress.IPv4Network(p)) for p in private),
        "choose an RFC1918 /29",
    )
    require(str(net[1]) == gateway, "use the first usable address for the gateway")
    return net


def check_free(net, links, routes, networks):
    require(all(link["ifname"] != BRIDGE for link in links), "bridge already exists")
    for route in routes:
        dst = route.get("dst", "default")
        if dst not in ("default", "0.0.0.0/0"):
            require(not net.overlaps(ipaddress.ip_network(dst)), "host route conflict")
    for network in networks:
        for pool in network["IPAM"].get("Config") or []:
            if pool.get("Subnet"):
                other = ipaddress.ip_network(pool["Subnet"])
                require(not net.overlaps(other), "Docker subnet conflict")
        require(
            (network.get("Options") or {}).get("com.docker.network.bridge.name")
            != BRIDGE,
            "Docker bridge name conflict",
        )


def check_attached(net, project, network, containers):
    gateway = str(net[1])
    require(
        network["Driver"] == "bridge"
        and network["Internal"]
        and not network["EnableIPv6"]
        and network["Options"]["com.docker.network.bridge.name"] == BRIDGE
        and network["IPAM"]["Config"] == [{"Subnet": str(net), "Gateway": gateway}],
        "unexpected client bridge configuration",
    )
    services = set()
    for container in containers:
        config = container["Config"]
        labels = config["Labels"]
        require(
            container["State"]["Running"]
            and labels["com.docker.compose.project"] == project
            and labels.get("com.docker.compose.oneoff", "").lower() == "false"
            and network["Name"] in container["NetworkSettings"]["Networks"],
            "unexpected client attachment",
        )
        services.add(labels["com.docker.compose.service"])
        hosts = container["HostConfig"]["ExtraHosts"] or []
        require(
            [h for h in hosts if h.startswith("host.docker.internal:")]
            == [f"host.docker.internal:{gateway}"],
            "wrong host alias",
        )
        urls = [v for v in config["Env"] if v.startswith("OLLAMA_BASE_URL=")]
        require(
            not urls or urls == ["OLLAMA_BASE_URL=http://host.docker.internal:11434"],
            "unexpected local Ollama endpoint",
        )
    require(
        len(containers) == len(CLIENTS)
        and services == CLIENTS
        and set(network["Containers"]) == {c["Id"] for c in containers},
        "expected only the three running clients",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", help="verify attachments after operator startup")
    project = parser.parse_args().project
    try:
        net = candidate(
            os.environ["FOUNDRY_OLLAMA_SUBNET"], os.environ["FOUNDRY_OLLAMA_GATEWAY"]
        )
        if project:
            name = f"{project}_ollama-clients"
            (network,) = read("docker", "network", "inspect", name)
            ids = subprocess.check_output(
                ["docker", "ps", "-aq", "--filter", f"network={name}"], text=True
            ).split()
            require(ids, "no clients")
            check_attached(
                net, project, network, read("docker", "container", "inspect", *ids)
            )
        else:
            ids = subprocess.check_output(
                ["docker", "network", "ls", "-q"], text=True
            ).split()
            check_free(
                net,
                read("ip", "-j", "link"),
                read("ip", "-j", "-4", "route", "show", "table", "all"),
                read("docker", "network", "inspect", *ids),
            )
    except Conflict as error:
        parser.exit(1, f"FAIL {error}\n")
    except (KeyError, ValueError, TypeError, OSError, subprocess.CalledProcessError):
        parser.exit(
            1, "FAIL check exported IPAM, local routes, bridge and client attachments\n"
        )
    print(
        "PASS",
        "client configuration" if project else "available bridge and subnet",
        "(no firewall or connectivity assertion)",
    )


if __name__ == "__main__":
    main()

---
title: "Native Linux setup with local Ollama"
date: 2026-12-23
type: note
status: draft
tags: [deployment, linux, ollama, onboarding]
related:
  - "[README](/README.md)"
  - "[Documentation index](/DOCS/index.md)"
  - "[Native Linux network policy](production-docker-compose.md#native-linux-ollama-access)"
---

# Native Linux setup with local Ollama

Use this guide on a **fresh, single-user Linux development host** running
Docker Engine and Ollama on the same machine. You will index three small Python
files and check a caller against the source. No cloud key, private repository
or host Python development environment is needed.

Using Docker Desktop? Follow the [README quick start](/README.md#quick-start)
instead. For an existing deployment, use the [release procedure](production-docker-compose.md).
The development stack uses fixed container names and a local database directory.
Do not run it alongside another Foundry installation on the same Docker host.

## 1. Check the host

Install [Docker Engine](https://docs.docker.com/engine/install/) with the
[Compose plugin](https://docs.docker.com/compose/install/linux/) and
[Ollama for Linux](https://docs.ollama.com/linux). Use a local Docker daemon
with permission to create bridge networks. Have a GPU suitable for your models,
disk space for images and models, and internet access for the initial downloads.
Run the following in a Bash terminal on the Docker host.

```bash
command -v git python3 ip ss curl ollama
docker context show
docker info --format '{{.Name}}'
docker compose version
ollama --version
ss -ltn 'sport = :11434'
```

Check that every command is available and Docker targets this machine. The
Python 3 network check uses the standard library. Migrations run inside Docker.

An Ollama listener on `127.0.0.1:11434` serves the host only. A container's
loopback points back to the container. This guide uses a dedicated Docker
bridge and a foreground Ollama listener on its gateway. If you already have
a wildcard listener or a managed Ollama configuration, review the host policy
before proceeding. Do not start a competing listener on the same address.

## 2. Prepare the checkout and network

Keep this first terminal open. Stop at any failed command.

```bash
git clone https://github.com/sankar-ramamoorthy/rag-foundry-universal.git
cd rag-foundry-universal
cp -n .env.example .env
```

Use the defaults in [the template](/.env.example). Leave `OLLAMA_BASE_URL`
at `http://host.docker.internal:11434`. Keep published ports on loopback.
The product API has no caller authentication. Do not commit `.env`.

With your usual VPNs connected, choose an unused private `/29` subnet and
its first usable address. The values below are examples. Run the check
**before** creating the bridge. Keep your chosen values for later sessions.

```bash
export COMPOSE_PROJECT_NAME=foundry-local
export COMPOSE_FILE=docker-compose.yml:docker-compose.linux.yml
export FOUNDRY_OLLAMA_SUBNET=172.30.219.0/29
export FOUNDRY_OLLAMA_GATEWAY=172.30.219.1
python3 scripts/check_linux_ollama.py
docker compose config --quiet
```

Expect `PASS available bridge and subnet`. For a route conflict, change both
addresses and check again. If `br-fdy-ollama` already exists, identify its
owner before continuing. Do not remove someone else's network. The
[Compose file setting](https://docs.docker.com/compose/how-tos/environment-variables/envvars/#compose_file)
applies the [Linux override](/docker-compose.linux.yml) last in every command.

**Before starting a listener**, review the [host policy and verification
steps](production-docker-compose.md#host-policy-and-verification) with the
host administrator. Only the dedicated client bridge should be allowed to
reach the gateway on TCP 11434. A gateway bind alone does not enforce this.
Keep other inbound paths denied, including the general Docker bridge, LAN and
VPN. The linked UFW preview changes nothing. Any firewall change requires
separate approval. Stop here if you cannot establish that boundary.

## 3. Build and migrate

```bash
docker compose build
docker compose up -d --wait postgres
docker compose run --rm --no-deps ingestion_service uv run alembic upgrade head
ip -4 addr show dev br-fdy-ollama
```

The first build may take several minutes. The migration uses the database
inside Compose. Check that the bridge now has your chosen gateway address.

## 4. Start Ollama and pull the models

If an approved listener already serves the gateway, use it and skip the
foreground server. Otherwise, print the command in the first terminal.

```bash
printf 'OLLAMA_HOST=%s:11434 ollama serve\n' "$FOUNDRY_OLLAMA_GATEWAY"
```

In a **second terminal on the same host**, run the printed command as your
ordinary user. Leave it running. This sets [Ollama's bind address](https://docs.ollama.com/faq)
for that process only. A separate system service may have a different model
store. Use the first terminal for the remaining commands so the CLI talks to
the same listener as Foundry.

```bash
export OLLAMA_HOST="$FOUNDRY_OLLAMA_GATEWAY:11434"
curl --noproxy '*' -fsS "http://$OLLAMA_HOST/api/version"
ollama pull mxbai-embed-large:latest
ollama pull phi4-mini:latest
ollama list
```

Check for both model names. The embedding model produces the 1,024 dimensions
expected by the database. The chat model is the default in this configuration.

## 5. Start Foundry and verify the connection

```bash
docker compose up -d --wait --wait-timeout 600
docker compose ps
python3 scripts/check_linux_ollama.py --project "$COMPOSE_PROJECT_NAME"
```

Expect healthy services, host ports on `127.0.0.1` and `PASS client configuration`.
This checks bridge membership and aliases. Check the actual connection from
each authorized client separately. This sends no inference request and prints
only service names, paths and HTTP status codes.

```bash
for service in ingestion_service rag_orchestrator llm_service; do
  echo "$service"
  docker compose exec -T "$service" python3 - <<'PY'
from urllib.request import ProxyHandler, build_opener
client = build_opener(ProxyHandler({}))
for path in ("/api/version", "/api/tags"):
    with client.open("http://host.docker.internal:11434" + path, timeout=5) as r:
        print(path, r.status)
        if r.status != 200:
            raise SystemExit(1)
PY
done
```

Expect six HTTP 200 results. A successful request from an allowed client
does not prove other paths are blocked. From Gradio, which only joins
the general network, check the same gateway by IP to rule out a DNS failure.

```bash
docker compose exec -T gradio python3 - "$FOUNDRY_OLLAMA_GATEWAY" <<'PY'
import socket, sys
try:
    connection = socket.create_connection((sys.argv[1], 11434), timeout=5)
except OSError as exc:
    print("Connection failed as expected:", exc)
else:
    connection.close()
    raise SystemExit("STOP: Gradio reached the Ollama gateway")
PY
```

Complete the [host policy checks](production-docker-compose.md#host-policy-and-verification)
for this setup, including denial from the general network to the gateway IP.
Stop if an unintended client can reach Ollama. The separate investigation
runtime and its additional isolation checks are outside this local Ask setup.

## 6. Verify a repository query

1. Open [Gradio](http://127.0.0.1:7860). Under **Codebase Ingestion**, select
   `local` and enter `/app/shared/smoke_repo` as **Local Path**. This is a
   path inside the container. Leave **Embedding Provider** blank.
2. Click **Ingest Codebase**. Copy the returned ID into **Codebase Ingestion ID**
   and use **Check Status** until ingestion completes.
3. Click **Refresh Repos**, select the example, and ask **“What functions call
   train_dog?”** with the default model. Check the answer against
   [kennel.py](/shared/smoke_repo/kennel.py#L4), where `run_demo` calls `train_dog`.
   For a check independent of the generated answer, use the
   [reverse trace example](/README.md#trace-your-first-call).

To try React, run `docker compose --profile frontend up -d --build --wait`
and open [localhost:8080](http://127.0.0.1:8080). The [MCP adapter](/mcp_server/README.md)
runs separately on the client. Review the checkout for secrets and approve
the destination before allowing any hosted client to receive source.

## Stop and resume

Run `docker compose --profile frontend stop` in the first terminal. If you
started the foreground Ollama process, press Ctrl+C in its terminal. Leave
managed services alone. The database remains under `volumes/ingestion-db`.

To resume, return to the checkout, repeat the four `export` lines in step 2
with the same values, then run `docker compose up -d --wait postgres`.
Check the bridge address and repeat steps 4 and 5, skipping downloads for
models already present. Use `--project` for an existing bridge. The initial
free-subnet check will reject a bridge already in use. Repeat the optional
React command if needed.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Port or container name in use | Inspect `docker ps -a` and `ss -ltn`. Avoid disrupting another installation. |
| Host works but a client cannot connect | Check the four exports, `ss -ltn 'sport = :11434'`, the bridge address, listener and host input policy. Keep access scoped to the client bridge. |
| Model missing after a successful pull | Check `ollama list` with the gateway `OLLAMA_HOST` from step 4 in the same shell. |
| Startup times out | Inspect `docker compose ps` and `docker compose logs --tail=60 ingestion_service llm_service rag_orchestrator` locally. Check downloads and migrations before retrying. |

## Verification limits

The guide has been checked against the repository's Compose definitions,
network checker, model defaults, migration image and Gradio controls.
A clean native Linux installation, firewall enforcement, model downloads
and first query still require verification on a Linux host.

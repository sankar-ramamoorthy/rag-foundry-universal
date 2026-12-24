---
title: "Mac setup with local Ollama"
date: 2026-12-23
type: note
status: complete
tags: [deployment, macos, ollama, onboarding]
related:
  - "[Documentation index](/DOCS/index.md)"
  - "[README](/README.md)"
  - "[Mac environment template](/.env.mac.example)"
  - "[Local model registry](/llm_service/models.local.yaml)"
---

# Mac setup with local Ollama

Run Ask on an Apple Silicon Mac with Docker Desktop and local Ollama.
No cloud account, private repository or API key is needed for the bundled
example. The original target was a Mac with 32–96 GB of memory. The project
has not established a minimum memory requirement.

Use `qwen3:8b` for generation and `mxbai-embed-large:latest` for the
1,024-dimensional embeddings expected by the database. These are starting
settings. Performance depends on the Mac, model and repository size.

## 1. Install and open the two applications

- Install [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/)
  for Apple Silicon. Open it and wait until its engine is running.
- Install [Ollama for Mac](https://ollama.com/download/mac). Open it and allow
  its command-line tool to be installed when prompted. Keep Ollama running.

Ollama runs directly on macOS to use the Apple GPU. The database and application
run in Docker. Check [Ollama’s Mac requirements](https://docs.ollama.com/macos)
for current OS and GPU support.

Initial builds and model downloads need internet access and substantial disk
space. Allow time for downloads; the first application build can be slow.
Docker also needs memory alongside Ollama and macOS. If containers run out of
memory, increase Docker Desktop's memory allocation while leaving room for
Ollama and macOS; there is no measured universal allocation for this stack.

## 2. Download the project and models

Download the repository ZIP from GitHub and extract it, or clone it:

```bash
git clone https://github.com/sankar-ramamoorthy/rag-foundry-universal.git
cd rag-foundry-universal
```

If you downloaded a ZIP, open Terminal, type `cd `, drag the extracted folder
onto Terminal, and press Return. Run the remaining commands from that folder.

```bash
ollama pull mxbai-embed-large:latest
ollama pull qwen3:8b
ollama list
```

Both names should appear. Check that Docker is running Linux containers and
that Ollama can generate a short response.

```bash
docker info --format '{{.OSType}}'
docker compose version
ollama run qwen3:8b "Say hello in one sentence."
```

## 3. Use the Mac configuration

For a fresh download:

```bash
cp -n .env.mac.example .env
```

This preserves an existing `.env`. If you already have one, compare it with
`.env.mac.example` before proceeding; the commands below expect the Mac settings.
Do not copy another person's `.env`.

The template points to a local-only model registry. The generation model menu
will contain one entry: `default — ollama/qwen3:8b`. No remote or cloud model
entries are registered. `host.docker.internal` in the template means your own
Mac as reached by Docker containers; no server address needs to be supplied.

## 4. Build, prepare the database, and start

Run these commands in order. If a command fails, inspect its error before
continuing. Database migrations run inside Docker, so you do not need to install
Python or uv on your Mac.

```bash
docker compose config --quiet
docker compose build
docker compose up -d --wait postgres
docker compose run --rm --no-deps ingestion_service curl --fail --max-time 10 http://host.docker.internal:11434/api/version
```

Check that the container receives an Ollama version. If it does, apply the
migrations and start the application. Keep the default loopback bindings.
The product API has no caller authentication.

```bash
docker compose run --rm --no-deps ingestion_service uv run alembic upgrade head
docker compose up -d --wait --wait-timeout 600
docker compose ps
```

Open **http://localhost:7860** once services are healthy. The first startup may
download additional Python dependencies. First use of document parsing can
also download parser models; an entirely offline first run is not promised.

## 5. Check the first answer

1. In **Codebase Ingestion**, choose **Source Type** `local` and enter
   `/app/shared/smoke_repo` in **Local Path**. The [example](/shared/smoke_repo/)
   is mounted inside the ingestion container. A Mac folder path requires a
   separate mount.
2. Leave **Embedding Provider** blank and click **Ingest Codebase**. Copy the
   returned ID into **Codebase Ingestion ID** and click **Check Status**.
3. After ingestion completes, click **Refresh Repos** and select the example.
   Leave **LLM Provider** blank and **Model** on `default`.
4. Ask **“What functions call train_dog?”** Check that the answer identifies
   `run_demo`. Inspect the call in [kennel.py](/shared/smoke_repo/kennel.py#L4)
   and the definition in [dogs.py](/shared/smoke_repo/dogs.py#L15).

For another repository, select `git` and paste a public HTTPS Git URL.
Review the checkout first. Code and documents are unscreened for credentials.
For uploads, use **Document Query** with the default model.

To try React, run `docker compose --profile frontend up -d --build --wait`
and open [localhost:8080](http://127.0.0.1:8080). The [MCP adapter](/mcp_server/README.md)
runs separately on the client. A local model menu in Foundry does not prevent
a hosted MCP client from sending tool results to its own provider.

## Investigate (optional)

The steps above set up Ask. Investigate also needs the React frontend, the
investigation gate and a separate runtime, PeriAgent, whose repository is
private, so ask the owner for access. Its install guide
([docs/install.md](https://github.com/sankar-ramamoorthy/periagent/blob/main/docs/install.md))
starts from a working install made with this page.

Once it is installed, use the React UI at **http://127.0.0.1:8080**. Investigate
is not in the Gradio UI on port 7860.

Mac-specific settings and checks follow.

- In `.env`, replace the template's registry with
  `MODELS_CONFIG_PATH=/app/llm_service/models.yaml`. The local-only registry
  declares no model endpoint, so Investigate would list no models. The Ask menu
  then also shows the other entries of the universal registry, including cloud
  providers that fail without their keys.
- The local Ollama connection is listed as `windowsollamalocal`. The name is
  historical; on a Mac it means the Ollama running on your Mac.
- PeriAgent builds for the machine's own processor, `arm64` on Apple Silicon.
  It has not been built or run on a Mac.
- The integrated preflight requires the gate and the orchestrator to carry the
  same Git commit label. The `foundry` command in the install guide sets it.
  After updating this repository, rebuild both with `foundry up --build -d` and
  run the preflight again.

### Stop and resume with Investigate

The commands in the next section cover Ask only. With Investigate installed,
stop PeriAgent first, from its folder, then Foundry, from this one (`foundry` is
the command defined in the install guide; define it again in a new terminal):

```bash
docker compose --env-file /path/to/foundry-runtime.env --env-file /path/to/foundry-policy.env \
  -f compose.yaml -f compose.foundry.yaml stop   # in the PeriAgent folder
foundry stop                                     # in this folder
```

To resume, start Foundry first, then PeriAgent:

```bash
foundry up -d                                    # in this folder
docker compose --env-file /path/to/foundry-runtime.env --env-file /path/to/foundry-policy.env \
  -f compose.yaml -f compose.foundry.yaml up --no-build -d   # in the PeriAgent folder
```

Run the integrated preflight again after resuming.

## Stop and resume whenever convenient

Stop the application:

```bash
docker compose --profile frontend stop
```

The database remains in `volumes/ingestion-db`; Ollama keeps its downloaded
models separately. Do not delete these folders to stop the application.

To resume, open Docker Desktop and Ollama, return to the project folder, and run:

```bash
docker compose up -d --wait --wait-timeout 600
```

Repeat the optional React command if needed. Then reopen **http://localhost:7860**. You do not need to download the models or
repeat migrations on ordinary restarts. After updating the repository, rebuild
and run the migration/start commands in step 4 again.

## If something fails

- **A service is unhealthy on the first start:** several services download their
  Python dependencies when they first start, which can take longer than the
  health check allows ([#41](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/41)).
  Follow `docker compose logs -f rag_orchestrator ingestion_service`; once the
  downloads finish, run the same `up` command again.
- **Ollama command missing:** open Ollama and finish its CLI installation, then
  reopen Terminal.
- **Model missing:** run `ollama list` and repeat the two pull commands above.
- **Application unhealthy:** run `docker compose ps` and
  `docker compose logs --tail=100 ingestion_service llm_service rag_orchestrator`.
- **Ollama connection failure:** confirm Ollama is open. Check the host with
  `curl --fail http://localhost:11434/api/version`. Check the container connection:

  ```bash
  docker compose run --rm --no-deps ingestion_service curl --fail --max-time 10 http://host.docker.internal:11434/api/version
  ```

- **Unexpected cloud models in Ask.** These can appear after enabling Investigate.
  For the local-only setup, confirm `.env` contains
  `MODELS_CONFIG_PATH=/app/llm_service/models.local.yaml`, then run
  `docker compose up -d --build --force-recreate llm_service` and reload the page.
- **Confirm the menu directly:** run `curl --fail http://localhost:8003/v1/models`.
  Expect only the `default` model, with empty `endpoints` and `providers` lists.

## Verification limits

This guide and profile have been checked against the repository's Compose,
Dockerfiles, registry loader, migration entry point, and UI menu construction.
Automated registry tests check that the profile exposes only local Qwen even
when remote environment settings exist. A complete build, ingestion, and query
on an Apple Silicon Mac is still required before calling this handoff Mac-tested.

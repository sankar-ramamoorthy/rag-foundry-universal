---
title: "Windows setup with Docker Desktop and local Ollama"
date: 2026-12-23
type: note
status: draft
tags: [deployment, windows, ollama, onboarding]
related:
  - "[README](/README.md)"
  - "[Documentation index](/DOCS/index.md)"
  - "[Environment template](/.env.example)"
  - "[Model registry](/llm_service/models.yaml)"
---

# Windows setup with Docker Desktop and local Ollama

Use **Windows PowerShell or PowerShell 7** on a Windows PC running Docker
Desktop with Linux containers. You'll start Foundry, index a bundled Python
example and check the answer against the code. Local Ask needs no cloud key,
private repository, host Python installation or separate WSL terminal.

This walkthrough assumes a fresh installation. Foundry uses fixed container
names and a database directory in the checkout. If a stack already exists,
identify its project folder and use [Stop and resume](#stop-and-resume).

## 1. Check the prerequisites

- Install [Git for Windows](https://git-scm.com/download/win).
- Install [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/).
  Follow its WSL 2 prerequisites if using that backend. Start Docker Desktop
  and wait for the engine to be ready.
- Install [Ollama for Windows](https://docs.ollama.com/windows) on the host.
  Plan for a supported GPU and enough memory for both models and Docker.
  The first build and model downloads require internet access and disk space.

Open a new PowerShell window. Run each command separately and resolve any
errors before continuing.

```powershell
git --version
docker info --format '{{.OSType}}'
docker compose version
ollama --version
Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/version'
```

Expect `linux` from Docker and a version from Ollama. If Docker reports
`windows`, switch Docker Desktop to Linux containers before building.

## 2. Get Foundry and prepare the models

From the parent folder where you want to keep the project, run the following.

```powershell
git clone https://github.com/sankar-ramamoorthy/rag-foundry-universal.git
Set-Location -LiteralPath .\rag-foundry-universal
if (Test-Path -LiteralPath .\.env) {
    Write-Warning 'Existing .env preserved. Compare it with .env.example before continuing.'
} else {
    Copy-Item -LiteralPath .\.env.example -Destination .\.env
}
```

Run the remaining commands in the project root. Use the [template](/.env.example)
defaults for this walkthrough. Keep `.env` private and the published ports
on loopback. Foundry's product API has no caller authentication.

Docker Desktop provides [host.docker.internal](https://docs.docker.com/desktop/features/networking/networking-how-tos/).
Leave `OLLAMA_BASE_URL=http://host.docker.internal:11434` in `.env`. Use only
the base Compose file. If you previously used the native Linux guide, check for
a leftover `COMPOSE_FILE` setting before starting.

```powershell
ollama pull mxbai-embed-large:latest
ollama pull phi4-mini:latest
ollama list
```

Look for both tags. The embedder produces the 1,024 dimensions the database
expects. The [general model registry](/llm_service/models.yaml) can show
additional choices. Use the local default for this example.

## 3. Build, check connectivity and start

```powershell
docker compose config --quiet
docker compose build
docker compose up -d --wait postgres
docker compose run --rm --no-deps ingestion_service curl --fail --max-time 10 http://host.docker.internal:11434/api/version
```

The last command should print an Ollama version from inside a container.
If it fails, use [Troubleshooting](#troubleshooting) before proceeding.

Run migrations inside Docker. Wait for a successful migration before starting
the application.

```powershell
docker compose run --rm --no-deps ingestion_service uv run alembic upgrade head
docker compose up -d --wait --wait-timeout 600
docker compose ps
```

Check for healthy services and published ports on `127.0.0.1`. Initial
dependency downloads can take several minutes.

## 4. Check the first answer

1. Open [Gradio](http://127.0.0.1:7860). Under **Codebase Ingestion**, set
   **Source Type** to `local`. Enter `/app/shared/smoke_repo` in **Local Path**.
   This is the [bundled example](/shared/smoke_repo/) as seen inside the
   ingestion container. A Windows drive path will not work here.
2. Leave **Embedding Provider** blank. Click **Ingest Codebase**, copy the
   returned ID into **Codebase Ingestion ID** and click **Check Status**.
3. After ingestion completes, click **Refresh Repos** and select the example.
   Leave **LLM Provider** blank and **Model** on `default`.
4. Ask **“What functions call train_dog?”** Look for `run_demo`. Open
   [kennel.py](/shared/smoke_repo/kennel.py#L4) to check the call and
   [dogs.py](/shared/smoke_repo/dogs.py#L15) to see the definition.

To try another repository, choose `git` and paste a public HTTPS Git URL.
Review the source before indexing it. Code and documents are unscreened
for credentials.

## Optional interfaces

For React, run `docker compose --profile frontend up -d --build --wait`
and open [localhost:8080](http://127.0.0.1:8080). **Investigate** additionally
requires the gate and access to the separate private PeriAgent runtime.
The [MCP pilot](/mcp_server/README.md) runs separately on the client.
Review the destination before approving access. Hosted clients can send
source off the machine.

## Stop and resume

For this development stack, stop the containers from the project root.
Including the frontend profile also stops React if it was started.

```powershell
docker compose --profile frontend stop
```

Your database remains in `volumes\ingestion-db`. Keep that directory.
For an ordinary restart, open Docker Desktop and Ollama, return to the
same project folder and run the following.

```powershell
docker compose up -d --wait --wait-timeout 600
docker compose ps
```

Repeat the optional React command if needed. After a source update, repeat
the build and migration steps before starting the updated application.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| A command is missing | Reopen PowerShell after installation. Run `Get-Command git,docker,ollama`. |
| Docker cannot reach its engine | Confirm Docker Desktop is running and `docker context show` selects the intended local engine. |
| Host Ollama works but the container check fails | Verify the hostname, Docker Desktop networking and local firewall policy. Avoid binding Ollama to all interfaces as a shortcut. |
| Startup timed out | Inspect `docker compose ps` and `docker compose logs --tail=60 ingestion_service llm_service rag_orchestrator` locally. Once downloads finish, repeat the startup command. |
| Port or container name already in use | Check `docker ps -a` and identify the existing installation before making changes. |
| Unexpected model menu | Compare `.env` with `.env.example` and check `ollama list`. The Mac template intentionally selects a different menu. |

## Verification limits

The commands were checked for PowerShell syntax and against the tracked Compose
configuration, model defaults and UI. A clean Windows build, GPU inference and
end-to-end query still require verification.

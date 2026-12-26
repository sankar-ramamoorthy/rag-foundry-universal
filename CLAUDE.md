# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

`rag-foundry-universal` is a **read-only, graph-aware RAG system** for Python, TypeScript/JavaScript, Rust, and Java codebases, plus documents. It is not a coding agent — it never writes or edits the code it ingests. It ingests a Git repo (tree-sitter extraction for the supported languages, with a retained stdlib-`ast` fallback for Python, resolved through one language-agnostic IR + `GraphAssembler`) or arbitrary documents (Docling/OCR chunking), stores everything in Postgres+pgvector, and answers natural-language queries by combining vector similarity search with deterministic graph traversal (BFS over CALL/DEFINES/IMPORTS/INHERITS/OVERRIDES/DOCUMENTS edges). See `README.md` and `README_VISION.md` for the full design rationale before making architectural changes.

## Architecture: independent services over HTTP

```
Gradio UI :7860 → rag_orchestrator :8004 → ingestion_service :8001 → Postgres+pgvector
                                          → vector_store_service :8002
                                          → llm_service :8003
```

- **`ingestion_service`** — owns *all* database access exclusively (hard invariant). Ingests repos (AST graph) and documents (Docling/OCR), builds the artifact graph, exposes `/v1/ingest/file`, `/v1/ingest-repo`, `/v1/graph/repos`, `/v1/graph/docs`, `/v1/chunks`, `/v1/repos`, `/v1/summary`.
- **`vector_store_service`** — pgvector operations only (`/v1/vectors/batch`, `/v1/vectors/search`, `/v1/vectors/search-by-doc`, `/v1/ingestions`). Does not talk to `ingestion_service`.
- **`llm_service`** — thin wrapper around Ollama/OpenAI for generation and summarization (`/generate`, `/v1/summarize/{id}`).
- **`rag_orchestrator`** — coordinates retrieval + generation for two distinct query paths: `/v1/rag` (graph-aware code queries, requires `repo_id`) and `/v1/rag/simple` (flat document RAG).
- **`shared/`** — cross-service code (SQLAlchemy models, chunkers, embedders, retrieval plan types, `config/service_urls.py`). Changes here affect every service; each service also has a `.dockerignore`-scoped Docker build context of `context: .` (repo root) so it can `COPY shared`.
- Services communicate over plain HTTP using Docker network hostnames (`http://ingestion_service:8000`, etc.), configured via env vars in `shared/config/service_urls.py` — never hardcode a service URL.

## Running the stack

```
docker compose build
docker compose up -d --wait postgres
docker compose run --rm --no-deps ingestion_service uv run alembic upgrade head
docker compose up -d
```

`ingestion_service` and `vector_store_service` refuse to start unless the database
is at the migration head of their build (ADR-064).

Requires Ollama running on the host at `http://host.docker.internal:11434` with the embedder and LLM models pre-pulled (embedder: `mxbai-embed-large:latest`, 1024-dim vectors; check `migrations/versions/20260301_update_vector_dimensions_1024.py` if you touch vector dimensions).

`docker-compose.test.yml` spins up an isolated Postgres (`ingestion_test` db, port 5433) plus `vector_store_service`/`ingestion_service` for integration testing; `.env.test` holds the corresponding env vars.

**Production deployment is operator-owned.** Only the repository owner runs
`scripts/prod-refresh.sh --deploy`, `git checkout` on the production host, or
anything else that mutates the running release — read-only `--check` runs are
the only thing an agent may run there, and only if asked. Before any remote
testing against the deployed stack, or any attempt to reconcile local vs.
deployed behavior, read
[DOCS/deployment/agent-execution-and-verification.md](DOCS/deployment/agent-execution-and-verification.md)
(local/deployed execution boundaries, the four SHAs that can differ, and the
limits of HTTP-based verification) and
[DOCS/deployment/production-docker-compose.md](DOCS/deployment/production-docker-compose.md)
(the release procedure itself).

## Separate agent project (LAB / peri-Foundry)

A separate agent project is a *customer* of Foundry's APIs. Do not read its
repository directly, and do not post instructions or requests for it; the
only exchange channel is the owner's `communication-folder`, for information
only. Details: [DOCS/notes/20261120-lab-boundary-and-communication-folder.md](DOCS/notes/20261120-lab-boundary-and-communication-folder.md).

## Dependency management & tooling

Each service (`ingestion_service`, `llm_service`, `rag_orchestrator`, `vector_store_service`, `gradio`) has its **own** `pyproject.toml`/`uv.lock` and is managed independently with `uv`. There is also a root `pyproject.toml`/`uv.lock`. When adding a dependency, add it to the specific service's `pyproject.toml`, not just root.

```
uv sync                          # from within a service directory
uv run ruff check .              # lint (root ruff.toml: line-length 88, py312, E/F/W/C)
uv run pyright .                 # type check (pyrightconfig.json: standard mode)
uv run pre-commit run --all-files
```

Pre-commit runs ruff, pyright, trailing-whitespace, and end-of-file-fixer (`.pre-commit-config.yaml`).

## Environment-specific addresses and raw captures

- **No Tailnet/private addresses in code or config.** Endpoints come from env
  vars or CLI args with no personal default (the Tailscale IP rotates).
  `scripts/check_private_addresses.py` enforces this for code/config outside
  `DOCS/`/`specs/` (pre-commit and CI); docs may mention the tailnet historically.
- **Bulky raw evaluation captures go in `DOCS/test_results/_raw/`** (git-ignored,
  deletable for space). `DOCS/test_results/raw-index.json` records their size and
  sha256 (`scripts/raw_index.py update|verify`); link the index from reports, not
  the raw files. Tests that need raw captures must skip when they are absent.

## Tests

Tests live per-service under `<service>/tests/` and run with `uv run pytest` from inside that service directory (each has its own `pytest.ini`). Markers: `unit` (no DB/Docker), `docker` (needs dockerized Postgres/pgvector), `integration` (needs Postgres+pgvector, sometimes Ollama too).

```
cd ingestion_service && uv run pytest                          # all tests
cd ingestion_service && uv run pytest -m unit                  # unit only, no DB needed
cd ingestion_service && uv run pytest tests/codebase/test_x.py -k test_name  # single test
```

Integration tests assume migrations are already applied against the test DB (`docker compose -f docker-compose.test.yml up -d postgres`, then `alembic upgrade head`, then start the services).

## Core data model — read before touching ingestion or the graph

Everything (code entities, Markdown sections, documents) lives in **two tables** — do not add per-artifact-type tables: `DocumentNode` (`shared/models/document_node.py`, keyed by `(repo_id, canonical_id)`) and `DocumentRelationship` (typed edges).

Before changing ingestion/identity/embedding/persistence behavior, read the relevant ADR — do not assume the list below is complete or a substitute:

- **Canonical IDs** — `DOCS/adr/ADR-031-canonical-identity-model.md`
- **Repo scoping & rebuild determinism** — `DOCS/adr/ADR-030-unified-artifact-graph.md`
- **Call resolution & DEFINES edges** — `DOCS/adr/ADR-032-symbol-resolution-call-graph.md`
- **Pipeline construction (must go through `pipeline_factory.py`)** — `DOCS/adr/ADR-038-pipeline-construction-ownership.md`
- **Embedding unit = artifact, not sub-chunk** — `DOCS/adr/ADR-039-artifact-level-embedding-strategy.md`, `ADR-040-code-intelligence-embedding-strategy.md`
- **Text persisted on `DocumentNode.text` directly** — `DOCS/adr/ADR-041-code-artifact-persistence-embedding-strategy.md`
- **Codebase vs. document ingestion `document_id` ownership (not symmetric)** — `DOCS/adr/ADR-042-double-creation-of-documentnodes-in-codebase-ingestion.md`
- **Hybrid retrieval flow (vector seed → graph expansion, no LLM router)** — `DOCS/adr/ADR-045-hybrid-vector-graph-rag.md`
- **Docs→code linking (`DOCUMENTS` edges, doc→code only)** — `DOCS/adr/ADR-048-Cross-Artifact-Linking.md`

See `DOCS/index.md` for the full documentation map.

## Coding workflow expectations

Per `docs-archive/Rules-to-help-me-coding.md`: this repo follows **Test-Guided Development** — for each issue, define acceptance criteria (observable behavior, not implementation) and write at least a skeletal test before or immediately alongside the first implementation spike, then expand tests as confidence grows. Acceptance criteria should be checkable via HTTP response or DB state.

**Merge gate:** every required CI job (lint, unit, integration, bounded-memory) must be green on the PR's
*current head commit* before any merge, including documentation-only PRs; a docs PR whose branch includes
implementation changes is not exempt. Check `gh pr checks` and merge only on green. Only a completed, passing
result on the current head counts:

- **Pending or queued:** wait; do not merge.
- **Failed:** fix and rerun; do not merge over it.
- **Cancelled, skipped or timed out:** rerun; it is not a pass.
- **Stale** (a result for an earlier commit, or the branch is behind `main`): update the branch and rerun against
  the current head.

A red `main` blocks unrelated PRs, so repair it first (precedent: #415 merged without its integration job,
which failed on a page-column contract test; fixed by #419).

## Documentation map

**README accuracy:** `README.md` describes the current product, not development
status. Check claims against implementation, defaults and relevant validation;
keep milestones, issues and progress in `DOCS/status.md`. Follow
[the README accuracy policy](DOCS/standards/readme-accuracy.md) and record the
applicable check in [.github/pull_request_template.md](.github/pull_request_template.md).
Project license declarations must match `LICENSE` (Apache-2.0).

Start at `DOCS/index.md` for the full map. **Documentation standard:**
new or substantially-edited knowledge-bearing docs under `DOCS/` follow
`DOCS/standards/okf-documentation.md` (OKF v0.2-based frontmatter +
linking). Summary:

- `DOCS/status.md` — the single, continuously-updated current-state
  snapshot (shipped/in-progress/known-broken). Update it in place; never
  create a dated copy. `README.md` links here rather than embedding
  ADR/issue/PR detail itself.
- `DOCS/adr/` — architecture decision records; check each ADR's status before relying on it, and read the relevant one before changing graph/identity/embedding/persistence behavior.
- `DOCS/audit/` — codebase audit findings, scalability/platform/LLM-provider plans, and the roadmap; start at `DOCS/audit/00-Audit-Overview.md`.
- `DOCS/architecture/` — diagrams and deep-dives (e.g. codebase ingestion flow, repo query ASCII flow, extraction hierarchy model).
- `DOCS/deployment/` — operational deployment guidance: `production-docker-compose.md` (the release procedure) and `agent-execution-and-verification.md` (operator-owned deployment boundary, local-vs-deployed execution model, the four SHAs that can differ, and HTTP verification limits). Read before any remote testing against the deployed stack.
- `DOCS/proposals/` — process/tooling proposals under discussion (not yet binding).
- `DOCS/test_results/` — benchmark/verification evidence tied to specific audit findings.
- `DOCS/notes/` — ad hoc working notes.
- `docs-archive/` — superseded design docs from earlier project phases (`rag-foundry`, `docgraph`, and pre-rename dated status snapshots under `status-snapshots-2025-2026/`) — historical context only, not current source of truth.

# RAG-Foundry Universal

[![CI](https://github.com/sankar-ramamoorthy/rag-foundry-universal/actions/workflows/ci.yml/badge.svg)](https://github.com/sankar-ramamoorthy/rag-foundry-universal/actions/workflows/ci.yml)
[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/sankar-ramamoorthy/rag-foundry-universal)

**Explore unfamiliar codebases, trace dependencies and check answers against source.**

Before you change a function, you want to know who calls it, what it depends on
and where to check those relationships. Foundry indexes a repository without
modifying its source. It combines a graph extracted from code with semantic
search over code and documents. Developers and coding agents can read the
indexed source directly, and reviewers can inspect which passages reached the
model when it generated an answer.

[Try a three-file example](#quick-start) · [30-minute engineering review](DOCS/engineering-review.md) · [Connect an MCP client](mcp_server/README.md) · [Documentation](DOCS/index.md)

## See it in action

**Does HTTPX store a single timeout or four separate values?** You can check
the answer here without installing Foundry. Follow the [recorded Codex investigation](DOCS/test_results/2026-12-23-571-t041-codex-httpx-timeout.md)
of `encode/httpx` at revision `e347fb5`.

| Step | Foundry tool | What the agent learned |
| --- | --- | --- |
| 1 | `open_repository` | The approved generation was still current. |
| 2 | `orient_repository` | The index listed 114 files, including 60 Python files. |
| 3 | `find_files` | The pattern `httpx/**/*config*.py` matched one file, `httpx/_config.py`. |
| 4 | `list_declarations` | The `Timeout` class spans lines 72–156. The inventory lists methods and leaves out instance fields. |
| 5 | `read_source` | Lines 101–104 assign `connect`, `read`, `write` and `pool`. Lines 132–138 return those four keys from `as_dict()`. |

**Four values.** A caller can pass one default, which fills omitted values.
Reading the constructor resolves a distinction the declaration list alone
couldn't answer.

[Inspect the tool results](DOCS/test_results/2026-12-23-571-t041-codex-evidence/calls-and-results.json) ·
[Check the answer](DOCS/test_results/2026-12-23-571-t041-codex-evidence/answer.md) ·
[HTTPX license](DOCS/test_results/2026-12-23-571-t041-codex-evidence/NOTICE-httpx-BSD-3-Clause.md)

[Claude Code](DOCS/test_results/2026-12-23-571-t041-claude-code-httpx-timeout.md)
reached the same answer on the same revision. These runs verified tool use
and citations. They did not measure improvements in agent performance.

**What calls `GraphAssembler.assemble` in Foundry itself?**

![Gradio query showing callers of GraphAssembler.assemble and the edges it produces](DOCS/assets/screenshots/graph-aware-rag-query-example.png)

*Recorded against this repository in Gradio with remote Ollama and Qwen3:4b, September 2026.*

## What you can do

| Question | Where to start | What to check |
| --- | --- | --- |
| Where does this service start? | Repository overview and file discovery | Service inventory, manifests and source paths |
| Who calls this function? | Reverse call trace | Recorded callers, unresolved names and traversal limits |
| What might change if I edit it? | Impact analysis | Candidate dependents to inspect and test |
| Does the README match the implementation? | Ask, then read the relevant code and Markdown | Cited passages and exact stored lines |
| What evidence reached the model? | Final-context manifest | Source identities and hashes of selected passages |

### Choose an interface

- **Browser.** Ingest a repository or upload documents in Gradio at [localhost:7860](http://localhost:7860).
  The optional React frontend at [localhost:8080](http://localhost:8080) uses the product API.
- **Applications.** Start with the [supported product API](frontend/openapi/product.openapi.json)
  under `/v1/product`. Use repository readiness to get a generation ID, then pass it
  with navigation requests so a rebuild cannot silently change the source you are reading.
- **Coding agents.** The [MCP pilot](mcp_server/README.md) runs locally over stdio.
  It serves repositories you have approved, each at the approved generation, with
  nine read-only tools:
  - `list_approved_repositories`, `open_repository` and `orient_repository`
  - `find_files`, `list_declarations` and `read_source`
  - `find_symbols`, `get_relationships` and `trace_symbol`, which need the
    `structure` capability (`foundry-mcp approve <name> --structure`)

  The adapter calls no model. A hosted client can send tool results off the machine.
- **Investigate in React.** This optional mode needs the investigation gate and
  [PeriAgent](https://github.com/sankar-ramamoorthy/periagent/blob/main/docs/install.md),
  a separate private runtime requiring access. Ask and the MCP pilot work without it.
  A run can finish without findings. Hosted inference can transmit evidence and incur charges.

## Engineering decisions

The [engineering review guide](DOCS/engineering-review.md) follows a caller
question from a database write to an agent's answer. Start with any of these
three failure modes.

| What could go wrong? | How Foundry handles it | Inspect the evidence |
| --- | --- | --- |
| A rebuild fails halfway through writing the graph | [Graph persistence](ingestion_service/src/core/codebase/codebase_persistence.py) replaces nodes and relationships atomically. | [Rollback and concurrent rebuild tests](ingestion_service/tests/codebase/test_atomic_graph_persistence.py) |
| A cached graph belongs to an older revision | [Graph access](rag_orchestrator/src/retrieval/codebase_utils.py) checks the ready generation before reuse. A rebuild can temporarily make the repository unavailable. | [Generation turnover tests](rag_orchestrator/tests/test_graph_cache_generation.py) |
| Search finds a useful passage but the prompt budget drops it | [The context manifest](rag_orchestrator/src/retrieval/agent_adapter.py#L130) records what survives into the final context. | [Manifest and budget tests](rag_orchestrator/tests/test_wp_t1d_final_context_manifest.py) |

[CI](.github/workflows/ci.yml) checks lint, API contracts, MCP, service behaviour,
the investigation gate, PostgreSQL-backed integration and bounded ingestion memory.
For answer quality, inspect the [evaluation protocols](DOCS/evaluations/) and
[recorded results](DOCS/test_results/) alongside their datasets and settings.

## Architecture

```mermaid
flowchart LR
    G[Gradio] -->|ingest| I[Ingestion]
    G -->|query| O[Orchestrator]
    R[React] --> P[Product API]
    M[Local MCP adapter] --> P
    P -->|handled by| O
    O -->|graph and source| I
    O -->|passages| V[Vector store]
    O -->|generation| L[LLM service]
    I -->|embeddings| V
    I --> D[(PostgreSQL + pgvector)]
    V --> D
    L --> A[Local or remote model]
```

The diagram shows the core ingestion and query paths. Services communicate over
HTTP. The orchestrator has no direct database access. Ingestion extracts code
structure with tree-sitter, uses Ollama for embeddings and can reuse embeddings
for unchanged files while rebuilding the graph. Document processing uses Docling
and OCR where needed. Generation uses LiteLLM.

[Ingestion flow](DOCS/architecture/codebase-ingestion.md) · [Architecture decisions](DOCS/adr/) · [Source navigation contract](DOCS/architecture/source-navigation-api.md)

## Quick start

Choose the guide for the machine running Docker. Each uses local Ollama,
runs migrations in a container and starts with the same three-file example.
Plan for GPU-backed inference and keep the default localhost bindings.
The product API has no caller authentication.

| Platform | Setup guide | Local chat model |
| --- | --- | --- |
| Windows | [PowerShell and Docker Desktop](DOCS/deployment/windows-local-setup.md) | `phi4-mini:latest` |
| Apple Silicon Mac | [Terminal and Docker Desktop](DOCS/deployment/mac-local-setup.md) | `qwen3:8b` |
| Native Linux | [Docker Engine and the Ollama bridge](DOCS/deployment/linux-local-setup.md) | `phi4-mini:latest` |

All three guides use `mxbai-embed-large:latest` for embeddings. The native Linux
bridge is specific to Docker Engine. Leave it out on Docker Desktop. Each guide
records its verification limits. Clean installations still need confirmation.

### Trace your first call

The development stack mounts a [three-file Python example](shared/smoke_repo/)
inside the ingestion container. In Gradio, follow these steps.

1. Under **Codebase Ingestion**, select `local` and enter `/app/shared/smoke_repo`
   in **Local Path**. Leave **Embedding Provider** blank and click **Ingest Codebase**.
2. Copy the returned ID into **Codebase Ingestion ID** and click **Check Status**.
3. Once ingestion completes, click **Refresh Repos** and select the example.

Ask **“What functions call train_dog?”** Check the answer against
[kennel.py](shared/smoke_repo/kennel.py#L4) and [dogs.py](shared/smoke_repo/dogs.py#L15).
You should find that `run_demo()` calls `train_dog()`. You can also query
the recorded call directly without asking a model to generate an answer.

For a second check, ask **“What functions are defined in kennel.py?”** in
**Automatic** mode. For a supported Python file, Foundry can list definitions
from stored source without a model. Select **Standard RAG** to try the same
question with retrieval and generation.

The [product API walkthrough](DOCS/product-api-walkthrough.md) includes a
Python client that pages through the bundled files, reads the call and its
definition, and stops if the indexed generation changes.

<details>
<summary>Inspect the same example over HTTP</summary>

Use the product API to list repositories. Replace `<repo_id>` with the example's
identifier and `<generation_id>` with the value returned by readiness.

```bash
curl -fsS http://localhost:8004/v1/product/repos
curl -fsS 'http://localhost:8004/v1/product/repos/<repo_id>/readiness'
curl -fsSG 'http://localhost:8004/v1/product/repos/<repo_id>/declarations' \
    --data-urlencode 'generation_id=<generation_id>' --data-urlencode 'path=dogs.py'
```

For the reverse trace, use the orchestrator's separate structural query route.
Look for `kennel.py#run_demo` in the result. This route is separate from the
MCP `trace_symbol` tool. Impact analysis is not available through MCP.

```bash
curl -fsSG 'http://localhost:8004/v1/repos/<repo_id>/trace' \
    --data-urlencode 'start=train_dog' --data-urlencode 'direction=reverse'
```

</details>

## Current capabilities and limits

- **Code.** Python, TypeScript/JavaScript, Rust and Java. Static analysis can miss
  runtime dispatch and external dependencies. A trace shows a bounded traversal.
  Impact results identify candidates for review. The graph must fit in memory.
- **Source.** Reads return decoded text from the current completed generation.
  File types, response size and scan work are [bounded](DOCS/architecture/source-navigation-api.md).
  Some configuration files are readable but excluded from Ask search.
- **Disclosure.** Review a checkout before indexing or sharing it. Credential
  screening for configuration is pattern-based and can miss secrets. Code and
  documents are unscreened. Review the destination before enabling hosted models.
- **Documents.** Markdown, PDF, office documents, CSV, text and OCR inputs are
  supported. The simple document query searches the non-code corpus across
  repositories. OCR and table interpretation can be incomplete.
- **Answers.** A model can omit a step or misattribute a citation even when the
  right passage reached it. Inspect the [evidence budget](DOCS/deployment/rag-evidence-budgets.md)
  and cited source before relying on an explanation.

## Testing and deployment

To run ingestion unit tests with Python 3.12 and `uv`, run `uv run pytest -m unit`
from `ingestion_service/`. Database tests use the [isolated test stack](docker-compose.test.yml).
See [development guidance](CLAUDE.md) for the test and lint commands.

For long-lived installations, use the [production deployment guide](DOCS/deployment/production-docker-compose.md).
It covers immutable images, migrations, smoke tests and rollback.

[Project status and known issues](DOCS/status.md) · [Roadmap](DOCS/audit/07-Roadmap.md) · [Release records](DOCS/releases/)

## Contributing and security

A reproducible bug report, a test or a correction to a setup guide is welcome.
[Start with a small offline test](CONTRIBUTING.md#run-a-first-test) or
[see how Han Ming fixed a test race](CONTRIBUTING.md#a-small-fix-worth-reading).
For a suspected vulnerability, [arrange a private report](SECURITY.md)
before sharing any details.

## Project ownership and AI assistance

Human maintainers own architectural decisions, acceptance and releases. ChatGPT,
Claude and OpenAI Codex assist with design, review, implementation, tests and
documentation. The repository records decisions and evaluation evidence so
reviewers can check the reasoning against observable behaviour.

## License

[Apache License 2.0](LICENSE).

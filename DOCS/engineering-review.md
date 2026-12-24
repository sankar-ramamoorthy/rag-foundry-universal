---
title: "A 30-minute engineering review of Foundry"
date: 2026-12-23
type: guide
status: complete
tags: [architecture, engineering, verification, review]
related:
  - "[Project README](/README.md)"
  - "[Product API walkthrough](product-api-walkthrough.md)"
  - "[Documentation index](index.md)"
  - "[Project status](status.md)"
---

# A 30-minute engineering review of Foundry

**If a developer asks who calls a function while a repository is being
rebuilt, what can they trust about the answer?** Follow that question from a
source file through persistence, the API, evidence selection and an external
coding agent. You can do the review on GitHub without installing Foundry.

If you have five minutes, compare the [failed rebuild test](/ingestion_service/tests/codebase/test_atomic_graph_persistence.py#L195)
with the [stale source read test](/rag_orchestrator/tests/test_product_routes.py#L430).
The first checks what survives in storage. The second checks what a reader is
allowed to see. A database can pass the first test while an application still
serves the wrong revision.

## Minutes 0–4 · Establish a fact you can check

Read [kennel.py](/shared/smoke_repo/kennel.py) and [dogs.py](/shared/smoke_repo/dogs.py).
The first file imports `train_dog` and calls it inside `run_demo`. The second
defines `train_dog`. You can now check three independent claims.

| Claim | Evidence to request | What would weaken it? |
| --- | --- | --- |
| The call appears in source | The import, call and definition from one indexed generation | A matching name in an unrelated file |
| Foundry recorded a relationship | The directed CALL edge in the [reverse trace example](/README.md#trace-your-first-call) | An unresolved target, an extraction gap or a traversal limit |
| A generated answer had access to the call | The actual passages retained in its final context | A search result that never reached the prompt |

A source line and a static edge cannot establish which implementation ran
in a particular process. That would require runtime evidence.

## Minutes 4–10 · Try to break a rebuild

Open [the graph write transaction](/ingestion_service/src/core/codebase/codebase_persistence.py#L219).
Find the PostgreSQL advisory lock keyed by repository, then follow the writes
inside the transaction. The lock serializes participating writers for that
repository. The transaction determines what survives a failure.

Read the [rollback test](/ingestion_service/tests/codebase/test_atomic_graph_persistence.py#L195).
It first stores a graph, then supplies a duplicate identity during replacement.
After the database error, the test reads back the original four identities
and three relationships. Checking the previous state makes this a stronger
test than checking only that the write raised an exception.

Next, inspect the [concurrent rebuild test](/ingestion_service/tests/codebase/test_atomic_graph_persistence.py#L222).
Look for a final graph belonging entirely to one writer. Consider the scope
of that result. Atomic replacement of graph rows does not put model calls,
embedding work and the entire ingestion lifecycle in one transaction.

## Minutes 10–16 · Follow a read across a generation change

An ingestion produces a generation ID. The same Git revision can be indexed
again. A client that needs consistent source evidence should carry the
generation ID through its reads.

1. Start at [the supported interface decision](adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)
   and inspect [readiness](/rag_orchestrator/src/api/v1/product_routes.py#L256).
   Look for the response when the repository has no ready generation.
2. Follow [the product source route](/rag_orchestrator/src/api/v1/product_routes.py#L522)
   to [source validation](/rag_orchestrator/src/api/v1/source_routes.py#L145).
   Compare [a partial read](/frontend/fixtures/product/source_partial.json)
   with [a stale response](/frontend/fixtures/product/source_stale.json).
   A stale read must return an error without source text.
3. Check the separate [graph cache path](/rag_orchestrator/src/retrieval/codebase_utils.py#L236).
   The [warm-cache tests](/rag_orchestrator/tests/test_graph_cache_generation.py#L64)
   cover a rebuild and deletion followed by recreation. Ask whether the
   previously cached graph can answer for the new generation.

**Trade-off.** A reader may have to stop and restart after a rebuild. Foundry
does not promise continuous access to an older snapshot. To exercise the
client side, use the [read-only API walkthrough](product-api-walkthrough.md).

## Minutes 16–22 · Inspect what reached the model

Suppose the retriever found `kennel.py`, but the passage containing the
call fell outside the prompt budget. How would a reviewer distinguish that
failure from a model overlooking evidence it actually received?

- Follow [context assembly and the manifest](/rag_orchestrator/src/retrieval/agent_adapter.py#L94).
  Compare the selected chunks with the source identities and hashes recorded
  by `build_final_context_manifest`.
- Read the [budget tests](/rag_orchestrator/tests/test_wp_t1d_final_context_manifest.py#L156).
  One drops a passage. Another fits nothing. Check what the manifest reports
  in each case.
- Examine a [historical six-case investigation](test_results/2026-10-14-code-evidence-e1-results.md).
  Discovery succeeded in all six cases, but the target appeared in the final
  context in only three. The reviewers accepted no full answers in that run.
  Those figures describe the recorded baseline and its settings. They cannot
  be used to estimate current accuracy.

The manifest helps locate a delivery failure. Even when the passage survives,
you still have to check whether the answer attributes the call correctly.

## Minutes 22–27 · Check what an external agent can read

The [MCP adapter](/mcp_server/README.md) is a separate client of the product
API. Start with [the approval check](/mcp_server/src/foundry_mcp/tools/common.py#L29)
and follow [a source read](/mcp_server/src/foundry_mcp/tools/read_source.py#L29).
Find where the adapter checks the approved repository and generation relative
to the first network request.

Compare three kinds of evidence.

| Evidence | What to look for |
| --- | --- |
| [Offline authorization tests](/mcp_server/tests/integration/test_authorization.py) | A mismatched approval causes zero upstream requests. |
| [Isolated live verification](test_results/2026-12-23-571-mcp-pilot-completion.md) | Re-ingestion invalidated the previous approval. The report also records a readable source file containing a synthetic token. |
| [Claude Code](test_results/2026-12-23-571-t041-claude-code-httpx-timeout.md) and [Codex](test_results/2026-12-23-571-t041-codex-httpx-timeout.md) | Compare each client's cited HTTPX lines with the checkout verification. Both clients could use the tools. The runs did not compare performance with and without Foundry. |

**Deployment boundary.** Adapter approval protects requests through that
adapter. The local product API itself has no caller authentication. Keep
[published ports on loopback](deployment/production-docker-compose.md#published-port-binding-spec-023-fr-040).
Review source before approving a hosted destination. Read-only access can
still disclose credentials.

## Minutes 27–30 · Decide what you would verify next

Open the [CI workflow](/.github/workflows/ci.yml) and the
[contract tests](/rag_orchestrator/tests/test_product_openapi.py). Check how
the generated schema is compared with the application, which examples are
validated and where PostgreSQL-backed tests run. CI can catch a changed
response shape even when the example values remain plausible. It cannot
tell you how accurately the parser will resolve your own framework's calls.

For a local check with Python 3.12 and `uv`, run these commands from the
repository root. The two suites below use test doubles and require no running
Foundry services or hosted model. Initial dependency installation can require
network access.

```bash
uv run --locked python -m pytest -q rag_orchestrator/tests/test_product_routes.py rag_orchestrator/tests/test_product_openapi.py
uv run --locked python -m pytest -q rag_orchestrator/tests/test_graph_cache_generation.py rag_orchestrator/tests/test_wp_t1d_final_context_manifest.py
uv run --locked --project mcp_server python -m pytest -q mcp_server/tests/integration/test_authorization.py
```

For a deployment decision, record the revision reviewed, a claim you could
verify, a failure mode you saw handled and one question that still needs
evidence. A useful next check is to repeat the caller investigation on an
approved repository whose dispatch patterns you already understand. Compare
the source, indexed relationships and generated explanation separately.

[Current limitations](status.md) · [Evaluation protocols](evaluations/) · [Architecture decisions](adr/)

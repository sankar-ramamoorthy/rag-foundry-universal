---
title: "MCP-3 capability assessment: evidence retrieval separate from answer generation"
date: 2026-12-24
type: proposal
status: proposed
tags: [mcp, mcp-3, retrieval, evidence, product-api, assessment]
related:
  - "[MCP tracking issue #570](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/570)"
  - "[MCP architecture assessments](/DOCS/proposals/2026-12-22-mcp-architecture-assessments.md)"
  - "[ADR-045, hybrid retrieval](/DOCS/adr/ADR-045-hybrid-vector-graph-rag.md)"
  - "[ADR-053, provenance model](/DOCS/adr/ADR-053-source-authority-provenance-model.md)"
  - "[ADR-059, product API for external agents](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)"
  - "[Spec 023, investigation gate](/specs/023-periagent-investigate-v1/spec.md)"
  - "[Spec 028, MCP-2](/specs/028-mcp-structural-navigation/spec.md)"
---

# MCP-3 capability assessment

**Status: assessment only. No implementation commitment.** The owner deferred MCP-3 on 2026-12-24 in favour of PeriAgent integration; this note records what the code supports so the question does not have to be re-researched.

**Method.** Read-only reading of `main` at `359fa57`. Nothing was run, no query was issued, no hosted model was used, no retrieval-quality measurement was made, and the PeriAgent repository was not read. File and line references below were read at that commit.

**Name.** This is "MCP-3", as the architecture review defined it: *retrieval without answer generation*. It is not subdivided here. Delegated investigation is a different capability and is not assessed.

## 1. The question

The owner's framing is that MCP-3 is worth examining as a **reusable Foundry product capability that separates evidence retrieval from answer generation**, with an MCP tool as only one of its consumers. That is the architecture ADR-059 already states (capabilities in the product API; MCP, the frontend and other consumers reach them through their own interfaces). The questions are:

1. Does the code already separate the two, and how cleanly?
2. What would a supported operation have to add?
3. What constrains it, other than code?

## 2. Short answer

- **The seam exists.** `prepare_rag_evidence` (`rag_orchestrator/src/core/service.py:1220`) embeds the question, runs hybrid retrieval, assembles a budgeted context and builds a per-passage manifest, **with no LLM call**. `run_rag` (`:1593`) calls it and then generates. A second caller, the opt-in execution-policy harness (`core/execution_policy.py:85`, tool `search_evidence`), already returns it as `passages` (manifest row plus text) under a generation fence before and after.
- **No supported operation exposes it.** The product API has `ask` (generation), `locate` (paths only) and the MCP-2 structural routes. Nothing returns retrieved passages by themselves.
- **The separation is not clean in `run_rag`.** Five concerns are interleaved with generation (section 4).
- **Two constraints are not technical and decide the design.** Spec 023 forbids any embedding call on a route the investigation gate allows (section 5), and constitution Principle III requires measured evidence before changing retrieval or context assembly (section 7).
- **Recommendation.** If MCP-3 is ever pursued, expose the existing pipeline unchanged as a retrieval-only product operation, outside the gate, and do not redesign retrieval. Nothing needs doing now. The larger gain for PeriAgent is the MCP-2 operations, which need no security-model change (section 6).

## 3. What exists

| Capability | Where | Notes |
|---|---|---|
| Hybrid retrieval: vector seed, then rule-driven graph expansion | `service.py:900` `hybrid_retrieve` | Seed filter pins `repo_id` and `ingestion_id` (generation). Expansion caps `MAX_EXPANDED_DOCS=20`, `EXPANDED_DOC_CHUNKS=3`, `MAX_TOTAL_CHUNKS=50` (`core/config.py`). Reranker exists, **off by default**. There is **no lexical retrieval** anywhere in the source. |
| Pre-generation assembly | `service.py:1220` `prepare_rag_evidence` | Returns the assembled context, the plan dictionary, the rerank flag, the obligation and the query embedding. Several experimental flags ride in its signature (claim type, structured answers, named-symbol-first, rerank). |
| Budgeted context | `retrieval/agent_adapter.py:94` `assemble_context` | Whole passages only, an oversized passage is skipped and listed in `omitted`; sizes are UTF-8 byte counts, not model tokens. |
| Per-passage manifest | `agent_adapter.py:130` `build_final_context_manifest` | `canonical_id`, ids, `relative_path`, `doc_type`, `start_line`/`end_line` (or a reason), `text_sha256`, `char_count`, sizes, `selection_reason` (`seed` or `expanded via <relation> from <doc>`), `provenance` (ADR-053). **Text and score are not in it.** |
| Structured citations | `core/citations.py` | One per passage; path, canonical id, digest, range or reason, `source_kind`. Built from the manifest. No text. |
| Evidence envelope | `core/envelope.py` | Generation, commit, coverage, limitations. For retrieval it already says "ranked, bounded retrieval: evidence is a subset of the repository". |
| Generation fencing for a retrieval-based call | `api/v1/product_routes.py:673` `ask` | Verifies the requested generation before dispatch, after the answer, and checks every citation's scope. A retrieval-only operation would copy this pattern. |
| Structural evidence without generation | `api/v1/routes.py:430` `POST /v1/repos/{id}/evidence` (#200) | Read-only, generation-fenced. Anchored on a **start symbol** in `orient`/`trace`/`impact` mode, not on a question; an explanation is generated only if `explanation_query` is supplied. Legacy namespace, not in the product API. |
| Other answers without generation | `core/inventory_query.py`, `_structured_overview_answer` | Narrow deterministic fast paths. Not general retrieval. |
| Tests | 36 orchestrator test files reference the retrieval functions; `test_execution_policy.py` covers `search_evidence` with mocked dependencies | Quality of the `search_evidence` path is **unevaluated**: `DOCS/status.md` records the #384 slice as exercised with mocked dependencies, with the quality experiment still awaiting a frozen manifest and model and spending approval. |

## 4. Where retrieval and generation are still entangled

These are the places a retrieval-only operation cannot simply reuse `run_rag`, in order of consequence.

1. **The text is prompt-shaped.** `assembled.text` is one string with `[Source: label]` headers. The structured pieces exist (`assembled.chunks`, the manifest), but a passage record with its text and its citation has to be assembled by the caller. The execution-policy harness already does this by zipping the manifest with the chunks, so the shape is proven but not a contract.
2. **Delivered no longer means model-confirmed.** In `custom` mode `run_rag` trims the cited set to the prefix the serving model confirmed (`_apply_delivery_receipt`, `service.py:1449`). With no serving model, every assembled passage within the budget is delivered. The accounting words (`delivered`, `omitted`) would mean something different and the contract must say so.
3. **Stored passage text is not source-faithful.** The 2026-10-21 oracle (see `DOCS/status.md`, E1) found stored chunks strip indentation and normalise blank lines. MCP-1's contract is exact unmodified text with digests. A passage must therefore be labelled indexed text, with the verbatim range read through `read_source` using the citation's line range. That composes with what exists, and it is a decision, not an accident. Citations from older generations have null ranges with a reason.
4. **Repository-overview behaviour is woven into the path.** `claim_type == "repository_overview"` injects policy text, selects canonical passages and can answer without the model. A product operation should not expose those flags, or they become API.
5. **Budgets disagree.** Ask's default is a 4,096-byte Auto budget (#506), the server ceiling is 32,768 (`MAX_EVIDENCE_BYTES`), and the MCP adapter works to 24 KiB of evidence and 64 KiB on the wire. A retrieval operation needs its own stated budget rules rather than inheriting Ask's by accident.

Two further facts matter for any new route:

- **The graph used for expansion comes from the legacy cache.** `get_cached_graph_with_generation` (`retrieval/codebase_utils.py:236`) has no byte admission; the S0 admission limits (spec 028) live only in the product graph access layer. A route built on `hybrid_retrieve` would reopen the "bypasses admission" gap that S0 closed for product routes, unless admission is added.
- **The seed generation is resolved inside `hybrid_retrieve`**, not passed in. A caller that pins a generation can only check before and after, as `ask` does.

## 5. The investigation gate: a security constraint, not a code one

The gate (`gate/templates/default.conf.template`) allows the runtime exactly four evidence reads, all `GET`, all on the legacy `/v1/repos/{id}/...` family: `orient`, `source/files`, `source/read`, `locate`. Each needs the repository to be on a per-repository list. Spec 023 states:

- **FR-046** (`specs/023-periagent-investigate-v1/spec.md:305`): "No allowed evidence route may cause a model to run, directly or indirectly."
- **AC-34** (`:366`): calling every allowed evidence route makes no generation, **embedding** or summarization request. `rag_orchestrator/tests/test_evidence_routes_make_no_model_calls.py` enforces it with recorded outbound requests and failing sockets.

Retrieval by meaning embeds the question, so **a semantic retrieval route cannot be added to the gate without amending FR-046 and AC-34.** That is a deliberate security-model change (an embedding run is a model run; with the default `EMBEDDING_PROVIDER=ollama` it is local, but the provider is configurable). It is the owner's decision and probably warrants an ADR. The MCP adapter does not sit behind the gate, so it is unaffected.

Consequences to carry into the PeriAgent work, which is a separate task:

- **The MCP-2 operations are deterministic** (no model, no embedding), so FR-046 does not rule them out.
- **They would still not pass the gate as it stands.** They live under `/v1/product/repos/{id}/...`. The route map matches only the four legacy patterns, and `$gate_repository` (`default.conf.template:59`) extracts a repository only from `/v1/repos/<id>/`, so a product path yields no repository and is denied. Both need extending, with tests like the no-model test, and every gate route is `GET`, so a question-bearing retrieval route would also have to fit a query string or add a method class.
- **Through the gate, the runtime can today read** orientation, file lists, source ranges and a path locator. It has no symbol lookup, relationship or trace, and no semantic search. The structural half is the part reachable without changing FR-046.

## 6. Candidate shapes

| | Shape | Reuse | Gate-compatible | Triggers Principle III | Main risk |
|---|---|---|---|---|---|
| A | **Retrieval-only product operation over the unchanged pipeline** (working name `retrieve`; not `evidence`, which the legacy route owns) | High: `prepare_rag_evidence`, manifest, citations, envelope, the `ask` fence | **No** without amending FR-046 | No, if ranking, expansion, budgets and assembly are unchanged | Freezing experimental flags or legacy budgets into the API; admission gap; exposing weak ranking as if authoritative |
| B | Consumers compose existing operations (`locate`, `symbols`, `declarations`, `relationships`, `trace`, `source`) | Complete | Yes, once the product routes are admitted | No | No semantic discovery |
| C | Product version of the #200 structural evidence route | Medium | Yes (no embedding) | No | Overlaps MCP-2 trace and relationships; symbol-anchored only |
| D | New retrieval (lexical, hybrid, rerank, re-chunk) | Low | Depends | **Yes** | The constitution names these explicitly; needs measured evidence first |

Working contract for A, to make the shape concrete (not a decision):

- **Request.** `generation_id`, `question` (bounded), `limit`, an evidence byte budget, optional `language`. Everything else in `prepare_rag_evidence` stays fixed.
- **Response.** Passages, each with the existing `Citation`, `selection_reason`, rank, `char_count`, the indexed text (labelled as such), and enough to call `read_source` for the verbatim range; the existing `EvidenceEnvelope`; budget accounting (requested, effective, delivered, omitted); the plan facts already computed. **No answer, no model fields.**
- **Errors.** The product error envelope; `stale` for a generation change, as `ask` does.
- **Acceptance, observable.** No generation request is made (the AC-34 pattern with the embedder allowed); every citation is inside the requested repository and generation; the passages equal the manifest `/rag` would assemble for the same question and budget (a differential test, as S3 did for trace); a stale generation never publishes a result; the wire size stays inside the stated budget with actionable advice rather than clipped passages.

## 7. What is known about retrieval quality

Nothing in this assessment measures it, and no claim of quality should be made for A.

- The E1 work (`DOCS/status.md`, `DOCS/test_results/2026-10-21-e1-4096-byte-evidence-feasibility.md`) found the evidence cap is not the binding constraint; **granularity** is, and whether a selector can find the right statements without knowing the answer is untested.
- The #359 held-out run on `mealie` (`DOCS/test_results/2026-11-14-359-H-mealie-held-out-results.md`) found a route-grounded strategy did not generalize: 0 of 3 end-to-end, every loss "not discovered", discovery stopping at the entry handler whose onward calls are stored as external symbols. That is an extraction limit MCP-2 reports as unresolved, and it bears on expansion, which follows stored edges.
- Principle III (`.specify/memory/constitution.md`) lists hybrid lexical-plus-vector search, rerankers, chunking changes and context-assembly changes as requiring evidence from the RAG quality methodology. Exposing the current pipeline unchanged does not change retrieval, but any change to ranking, budgets or assembly made along the way does.

## 8. Decisions for the owner (if MCP-3 is revisited)

1. **Gate.** Keep semantic retrieval outside the gate (recommended for a first version), or amend spec 023 FR-046/AC-34 to permit local embedding and not generation?
2. **Disclosure.** The question text goes to the embedder. Local by default; a configured hosted provider would transmit it. Does the operation have to state its embedder destination, as the MCP approval record does for models?
3. **Passage text.** Return indexed text labelled as such plus a `read_source` locator (recommended), or locators only?
4. **Ranking.** Expose rank and `selection_reason` only, or a score? The manifest has no score, and seed and expanded scores are not comparable.
5. **Admission.** Add the S0-style byte admission to the graph load that retrieval uses, before any route is exposed.
6. **Scope.** Code and Markdown sections inside one repository only; documents (`/v1/rag/simple`) stay out.

## 9. If it were approved: a staging sketch

1. **Characterization.** Measure the stage's latency and memory on the pinned repositories; pin its current behaviour with a differential test; no behaviour change.
2. **Extraction.** Move the pre-generation path behind one function with a narrow signature, leaving `/rag` and the harness byte-for-byte equivalent.
3. **Product route, fixtures, OpenAPI.** Under the product API with the `ask` fence and admission.
4. **Adapter tool.** One MCP tool, only if the route is accepted.

Each step is separately reviewable; none is authorised by this note.

## 10. Not assessed

- Retrieval quality, latency, memory or cost; none was measured.
- The PeriAgent runtime or repository (out of bounds; the only channel is the owner's communication folder).
- Delegated investigation, impact analysis (deferred in spec 028), text search, and the evaluation protocol (MCP-4).
- Whether the product frontend's Ask path should share the extracted function; it can, and it is not required.

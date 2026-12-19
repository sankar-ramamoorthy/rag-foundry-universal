---
title: "Foundry — Strategic Preservation Review"
date: 2026-12-19
type: audit
status: complete
revision: 46fe0e7dc0038bb0bd4ba58cdf39480ea09e906c
tags: [strategy, preservation, phase-6]
related:
  - "[Four horizons](/DOCS/strategic-index.md)"
  - "[Roadmap](/DOCS/audit/07-Roadmap.md)"
---

# Foundry — Strategic Preservation Review

- Review date: December 19, 2026
- Repository: rag-foundry-universal
- Reviewed revision: [46fe0e7](https://github.com/sankar-ramamoorthy/rag-foundry-universal/commit/46fe0e7dc0038bb0bd4ba58cdf39480ea09e906c), matching GitHub main
- Disposition: Read-only, for owner review

---

> **Reading this record.** The owner accepted this review as the basis for
> reconciliation. All statements about open PRs, missing records and verification
> describe the reviewed revision. The [strategic index](/DOCS/strategic-index.md)
> records later context, including the independent publication of ADR-059.
> Acceptance of the review does not authorize its research proposals.

## 1. Executive assessment

Foundry's original strategic direction remains sound. The principal risk is that its implementation has advanced faster than its consolidated architectural and product records.

The November and December work has delivered substantial portions of the infrastructure envisioned earlier, particularly generation-aware evidence, source navigation, structural declarations, model configuration, the React product interface and external investigation integration.

However, several intermediate objectives remain scattered across research notes, open pull requests, historical investigations and partially completed issues. Some of the most strategically important decisions are absent from main.

The PeriAgent integration is consistent with Foundry's broader ambitions. It also creates a risk that successful integration becomes the primary measure of Foundry's intelligence.

Foundry has a larger purpose.

> Foundry is intended to provide persistent, trustworthy, inspectable intelligence about repositories and documents, usable by humans and external agents, with independently verifiable evidence.

That interpretation is supported independently by the [Phase 6 roadmap](/DOCS/audit/07-Roadmap.md), [November strategic vision](/DOCS/notes/20261110-full-vision-and-strategic-roadmap.md), [portability and competitive outlook](/DOCS/notes/20261110-code-intelligence-outlook-and-portability-goals.md), and [agent-ready intelligence proposal](/DOCS/proposals/2026-10-11-roadmap-reorientation-agent-ready-intelligence.md).

### Principal findings

| Finding | Preservation concern |
|---|---|
| External agents are explicitly a first-class consumer | Critical |
| Owner-accepted [ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md) remains outside main | Critical |
| Successful investigation does not establish Foundry's independent intelligence value | Critical |
| Structural intelligence has an unfinished operational acceptance record | High |
| Document intelligence has effectively disappeared from recent implementation activity | High |
| Model independence and deployment portability remain incompletely demonstrated | High |
| Several frozen evaluation commitments remain unresolved | High |
| Generation integrity has advanced considerably, but availability and historical intelligence remain incomplete | High |
| The original enterprise vision remains intact, with deliberately deferred implementation | Preserve |

My overall assessment is that Foundry has experienced a shift in implementation emphasis, without evidence of an owner-approved abandonment of the broader strategy.

---

## 2. Review scope and interpretation

I examined the Foundry repository records, including:

- All 31 ADR files currently under DOCS/adr/, including both [ADR-055](/DOCS/adr/ADR-055-node-text-read-endpoint.md) records.
- Earlier ADR lineage in docs-archive/.
- The three October research collections.
- The audit series, strategic assessments and architecture documentation.
- November strategy discussions and December product-direction records.
- Specifications 001–023, with particular attention to 005–023.
- Evaluation protocols, verification reports and deployment records.
- All 229 GitHub issues, comprising 99 open and 130 closed, with targeted examination of descriptions, comments and closure evidence.
- Relevant open and merged pull requests, including architectural records unavailable on main.
- Selected implementation and contract files where documentation appeared to conflict with current behavior.

I respected the LAB boundary. I did not inspect the separate agent repository, contact deployed services, run models, execute benchmarks or modify project records.

### Classification used

| Classification | Meaning |
|---|---|
| Verified | Implementation supported by recorded evidence, within its stated scope. |
| Accepted, unfinished | Owner-approved decision or commitment with outstanding delivery or acceptance. |
| Deferred | Deliberately postponed, with its original intent preserved. |
| Architectural decision | Governing design principle or accepted architectural direction. |
| Research | Hypothesis, experiment or investigation awaiting evidence. |
| Aspiration | Desired future capability without an approved delivery commitment. |
| Superseded | Earlier approach displaced by subsequent decisions or implementation. |

An open issue does not necessarily indicate missing implementation. A closed issue does not necessarily indicate product acceptance.

Both situations occur repeatedly in Foundry.

---

## 3. The four strategic horizons

### Horizon 1 — Code Intelligence V1

**Immediate product completion**

The current product direction combines three complementary capabilities.

| Capability | Intended purpose |
|---|---|
| Navigate and verify | Discover repository structure, locate source, inspect declarations and verify evidence. |
| Ask | Provide economical, direct answers using Foundry retrieval and generation. |
| Investigate | Resolve questions requiring iterative evidence gathering through an external investigation runtime. |

The React product establishes the interface through which these capabilities can become a coherent experience.

#### 3.1 What has been implemented and demonstrated

| Capability | Evidence and qualification |
|---|---|
| Multilingual structural extraction | Python, TypeScript/JavaScript, Rust and Java through the shared IR and graph assembler. Closed issues [#81](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/81), [#83](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/83), [#130](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/130), [#132](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/132), [#134](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/134). |
| Incremental ingestion | Content-based passage and embedding reuse with snapshot lineage. Graph parsing and resolution still run across the repository. [#196](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/196), [spec 006](/specs/006-incremental-ingestion-lineage/spec.md). |
| Structural intelligence | ORIENT, TRACE and IMPACT delivered through [#197](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/197) and [#198](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/198). Static structural evidence remains approximate. |
| Generation consistency | Generation-bound graph exports, cache validation and repeatable-read snapshots implemented under [#335](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/335) and PR [#336](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/336). |
| Embedding-input integrity | [ADR-056](/DOCS/adr/ADR-056-embedding-input-contract.md) and [#337](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/337) establish exact stored-passage embedding, with rejection and splitting instead of silent truncation. |
| Source navigation | Generation-aware discovery and bounded persisted-source reads under [#379](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/379), with deployed HTTP verification. |
| Evidence contracts | Evidence envelopes, structured citations, source ranges and orchestrator read access under specs 011–015. |
| React product | Repository selection, Orient, Locate, Ask and shared verification viewer under [#432](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/432)–[#437](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/437). |
| Declaration navigation | Indexed occurrence storage, multilingual producers and a bounded product endpoint merged through PRs [#470](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/470), [#473](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/473), [#475](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/475) and [#476](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/476). |
| Runtime Ask settings | Endpoint configuration, per-request settings, effective configuration and capture controls under [spec 021](/specs/021-runtime-model-settings/spec.md). |
| Inference gateway | All six [spec 022](/specs/022-tool-capable-gateway/spec.md) implementation slices completed and verified offline under [#516](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/516). |
| Investigate integration | Foundry adapter, contract compatibility, gateway selection, bounded responses, isolation configuration and preflight implemented. |

Primary sources: [Project status](/DOCS/status.md), [source navigation API](/DOCS/architecture/source-navigation-api.md), [specifications (specs/)](/specs), [gateway verification records (DOCS/test_results/)](/DOCS/test_results), [Spec 023 verification](/specs/023-periagent-investigate-v1/verification.md).

These are substantial achievements. They establish a credible product foundation.

#### 3.2 PeriAgent integration and V1 acceptance

There is an important distinction between the successful integration you report and the evidence currently preserved in Foundry.

The latest Foundry records still identify the following as outstanding.

| Gate | Purpose |
|---|---|
| G1 | Runtime network isolation |
| G2 | Compatibility with the real gateway |
| G3 | Compatibility with the real evidence service |
| G4 | Cancellation propagation |
| G5 | Provider accounting |
| G6 | Answer quality |

[Spec 023](/specs/023-periagent-investigate-v1/spec.md) explicitly distinguishes AC-14, the first integrated successful investigation, from complete product acceptance.

Accordingly, I would classify the integration as owner-reported successful, with the corresponding acceptance evidence still requiring reconciliation against Foundry's records.

That distinction matters especially because recent Linux work has changed deployment conditions.

Sources: [Spec 023](/specs/023-periagent-investigate-v1/spec.md), [task ledger](/specs/023-periagent-investigate-v1/tasks.md), [#439](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/439), [#440](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/440), [#535](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/535).

#### 3.3 Accepted product commitments still outstanding

[Spec 023](/specs/023-periagent-investigate-v1/spec.md) preserves a considerably richer product experience than the initial successful investigation.

- User cancellation.
- Idempotent submission and recovery after lost responses.
- Browser-session retention of investigations.
- Model and connection selection.
- Execution settings and budget controls.
- Repository eligibility independent of repository readiness.
- Token and monetary accounting.
- Effective execution configuration.
- Partial findings and truncation disclosures.
- Rejected citations and evidence limitations.
- Restart, replay and regression verification.
- Independently defined answer-quality acceptance.

These are accepted elements of Investigate V1, subject to the authorization boundaries recorded in the specification.

They should remain distinguishable from subsequent enhancements or enterprise features.

#### 3.4 A specification inconsistency worth preserving

[Spec 023](/specs/023-periagent-investigate-v1/spec.md)'s acceptance introduction still refers to AC-01 through AC-42, while the December 18 amendment adds AC-43 for native Linux isolation.

The [task ledger](/specs/023-periagent-investigate-v1/tasks.md) explicitly retains AC-43 as an operational verification requirement.

This is a small documentation discrepancy with potentially important consequences during acceptance.

#### 3.5 Ask still has an independent product purpose

The November 26 architecture assessment and December evaluations preserve an unresolved product question.

Which questions should Ask reliably answer, and which require Investigate?

The current evidence supports retaining distinct responsibilities.

| Question type | Appropriate existing capability |
|---|---|
| What repositories, languages and services exist? | ORIENT |
| Where is a known file or declaration? | Deterministic navigation |
| What functions occur in this Python file? | Verified inventory |
| What does this localized implementation do? | Ask, subject to evidence delivery |
| How does execution cross several components? | Investigate or evidence-backed structural exploration |
| What could be affected by this change? | IMPACT candidates combined with further investigation |

The dedicated repository-explanation action in [#504](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/504) remains an investigation proposal.

The Ask capability-boundary document is still in open PR [#458](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/458).

Preservation conclusion: V1 completion should retain Ask, deterministic navigation and Investigate as complementary capabilities. The historical record contains no accepted decision to retire Ask or make every question an investigation.

---

## 4. Horizon 2 — Intermediate product evolution

This is the horizon most vulnerable to being overlooked during housekeeping and integration work.

The November discussions identify several independent dimensions of progress that deserve continued visibility.

### 4.1 Usability and discoverability

The December 5 OpenWorker evaluation is particularly revealing.

An external Claude Code evaluator successfully explained a Rust main() function through Foundry. It required an already-known path and reading the source file. Ask failed on the same question, and symbol lookup did not return the function's span.

The evaluation required 18 calls, approximately 11 of which the evaluator considered avoidable.

This establishes a meaningful distinction between access to information and discoverable intelligence.

The recorded usability gaps include:

- Honouring explicit file paths during Ask.
- First-class symbol discovery.
- Explaining unavailable or incomplete declaration inventories.
- Exposing generation capabilities.
- Better glob semantics and failure guidance.
- Retrieving a symbol together with its supporting source.
- Machine-readable descriptions of endpoint capabilities and limitations.
- Reporting retrieval and generation latency separately.

Some underlying mechanisms have subsequently improved. The end-to-end experience still requires independent validation.

Source: [December 5 agent-consumer evaluation](/DOCS/notes/2026-12-05-openworker-main-rs-agent-evaluation.md).

#### Overlooked existing commitments

| Issue | Preserved purpose |
|---|---|
| [#409](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/409) | Evaluate Locate against the owner-supplied question set. |
| [#417](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/417) | Improve source-span coverage where same-line prefixes interfere. |
| [#430](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/430) | Make Markdown citations verifiable through source reading. |
| [#450](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/450) | Provide actionable frontend service-unavailable errors. |
| [#504](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/504) | Assess a dedicated repository-explanation experience. |
| [#506](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/506) | Explain the existing 4,096-byte evidence budget and its implications. |

The evidence budget deserves particular attention. The 4,096 limit discussed in these records is an evidence-byte budget. It is distinct from the model's token context window and from generation limits.

### 4.2 Structural intelligence and declaration correctness

One of the most important December architectural directions is preserved in open PR [#465](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/465).

It records four owner-agreed principles:

1. Perform structural analysis during ingestion and reuse it across consumers.
2. Keep structural intelligence independent of retrieval and embedding choices.
3. Distinguish accuracy from completeness.
4. Maintain minimal, extensible, language-independent contracts.

These principles are strategically more consequential than the particular declaration storage implementation.

The December [ADR-030](/DOCS/adr/ADR-030-unified-artifact-graph.md) amendment enables supplemental, generation-scoped declaration occurrences while retaining canonical graph identities.

This allows Foundry to represent overloads and distinct lexical declarations without prematurely redesigning graph identity.

#### Outstanding operational evidence

The implementation has advanced beyond what the open issue states suggest.

However, the handoff in PR [#482](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/482), section 14.7, records an owner-reported storage-churn failure and inconclusive benchmark measures.

The owner deliberately deferred investigation and retained the original acceptance thresholds. The detailed Linux comparison evidence was unavailable to the handoff author.

Consequently:

- Declaration navigation is implemented.
- Its operational acceptance cannot be inferred from the merged PRs.
- Existing Python inventory retirement remains separately gated.
- Exact overload-level graph resolution remains outside the declaration occurrence decision.
- Missing TypeScript containers and ownership coverage remain tracked under [#480](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/480) and [#481](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/481).

Sources: [Accepted declaration roadmap](/DOCS/proposals/2026-12-02-phase-6-declaration-occurrence-roadmap.md), [spec 018](/specs/018-declaration-occurrence-foundation/spec.md), [spec 019](/specs/019-multilingual-declaration-extraction/spec.md), [spec 020](/specs/020-file-declaration-navigation/spec.md), [#471](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/471).

This is one of the clearest examples of a commitment that could disappear during housekeeping.

### 4.3 Reliability and repository lifecycle

The November 10 architecture audit remains relevant despite subsequent implementation.

| Audit finding | Current preservation assessment |
|---|---|
| CI-01 — Graph snapshot consistency | Substantially implemented and tested. |
| CI-02 — Blocking graph operations | Earlier async fixes help, but the structural API responsiveness concern remains distinct. |
| CI-03 — Incremental reuse identity | Partially addressed by [ADR-056](/DOCS/adr/ADR-056-embedding-input-contract.md). Extractor behavior and other derivation identities remain outstanding under [#313](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/313). |
| CI-04 — IMPACT completeness | Depth exhaustion and relationship-basis reporting remain material concerns. |
| CI-05 — Extraction visibility | Skipped files, unsupported constructs and incomplete extraction remain incompletely exposed. |
| CI-06 — Embedding coverage | Accepted and implemented. Evaluation-cache validation remains under [#340](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/340). |
| CI-07 — Complete workload bounds | Whole-graph loading and scalability remain unresolved under [#206](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/206). |
| CI-08 — Behavioral evidence sufficiency | Structural sufficiency does not establish implementation-level correctness. |
| CI-09 — Policy and payload accounting | Improved through capture, model settings and metadata, with remaining diagnostic gaps. |

Sources: [Architecture audit](/DOCS/audit/2026-11-10-code-intelligence-architecture-audit.md), [independent review and response](/DOCS/audit/2026-11-10-code-intelligence-independent-review-and-response.md).

#### Generation consistency versus availability

Foundry now has stronger protection against answering from inconsistent generations.

It still has a separate availability problem.

The November 22 Mealie incident demonstrated that an incremental retag failure could leave the previously usable repository unservable. The immediate timeout problem was repaired, while the broader publication and rollback design remained open.

Relevant commitments include:

- [#286](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/286) — Preserve a usable repository through failed rebuilds.
- [#285](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/285) — Surface sanitized ingestion failure reasons.
- [#287](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/287) — Understand vector-store batch timeouts.
- [#205](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/205) — Durable execution beyond orphan recovery.
- [#206](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/206) — Bounded graph workload.
- [#191](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/191) — Database schema compatibility during deployment.
- [#483](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/483) and [#484](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/484) — Dependency and service configuration consistency.
- [#486](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/486) — Repository deletion performance.

Source: [Retag timeout and generation promotion](/DOCS/notes/20261122-retag-timeout-and-generation-promotion.md).

The original nightly ingestion decision also remains relevant. It recorded an intention to keep the index current, with automation explicitly left undecided.

A trustworthy continuously refreshed intelligence service ultimately depends on this lifecycle work.

### 4.4 Model independence

November's strategy clearly envisioned a Foundry installation that could benefit from improvements in models without redesigning its core intelligence system.

Substantial progress has occurred.

| Layer | Current position |
|---|---|
| Ask generation | LiteLLM-based registry, model settings, endpoint configuration and capture. |
| Investigate generation | Dedicated Foundry gateway with provider-specific adapters, pins and ceilings. |
| Local inference | Ollama support, with recorded historical live experiments. |
| Hosted inference | Multiple supported integrations, with varying levels of live verification. |
| Embeddings | Model-bound index with strict passage-input integrity and dimensional constraints. |
| Model evaluation | Existing diagnostic harnesses and protocols, incomplete comparative qualification. |

#### Commitments that could be mistaken for completed work

- [#488](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/488) was reopened after implementation merged because live NEAR AI verification remained outstanding.
- [#493](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/493) preserves the separate decision and security review for runtime-managed connections and encrypted credentials.
- [#494](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/494) includes an owner direction dated December 7 that execution settings and administrative ceilings should eventually be configurable at runtime for both Ask and Investigate.
- [#516](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/516) closed on offline gateway implementation evidence. Live compatibility moved to [#535](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/535).
- [#525](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/525) preserves enterprise proxy and private CA requirements.

There is also a deliberate scope distinction. [Spec 023](/specs/023-periagent-investigate-v1/spec.md) excludes administrative ceiling editing from Investigate V1. The broader [#494](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/494) ambition survives beyond that release boundary.

Sources: [Provider assessment](/DOCS/notes/2026-12-06-provider-connections-and-model-selection-assessment.md), [spec 021](/specs/021-runtime-model-settings/spec.md), [spec 022](/specs/022-tool-capable-gateway/spec.md), [ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md).

Model selection, provider compatibility, embedding portability and demonstrated answer quality are four separate achievements.

### 4.5 Deployment portability

The November 10 portability discussion contains explicit goals easily missed by reviewing current GitHub milestones alone.

| Original review window | Objective | Evidence found |
|---|---|---|
| December 15–20, 2026 | Deploy outside the existing Linux environment and demonstrate ingestion and querying. | No completed cloud qualification record located. |
| December 2026–January 2027 | Validate Apple Silicon deployment and local inference. | [Mac setup](/DOCS/deployment/mac-local-setup.md) guidance and configuration exist. Full qualification remains unestablished. |
| December 2026–January 2027 | Compare stronger generation and embedding models under controlled conditions. | Partial inference experiments and agent-model diagnostics exist. |
| Q1 2027 | Identify deployment assumptions and portability limitations. | Linux networking and refresh work has exposed several concrete assumptions. |
| January 2027 | Revisit the original strategic forecast against observed progress. | Explicit review point preserved in the planning note. |

The cloud exploration mentioned EC2, RunPod and DigitalOcean as possible environments. No hosting selection or provisioning authorization was recorded.

Recent Linux work under PRs [#537](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/537) and [#538](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/538) advances operational robustness. It does not establish cross-environment portability.

Sources: [Portability goals](/DOCS/notes/20261110-code-intelligence-outlook-and-portability-goals.md), [Mac setup](/DOCS/deployment/mac-local-setup.md), [production deployment](/DOCS/deployment/production-docker-compose.md).

These goals were exploratory and directional. Their review window has arrived, and their original purpose deserves preservation.

---

## 5. Horizon 3 — Foundry as an intelligence service for external agents

### 5.1 This direction predates PeriAgent

The October 11 proposal and October 12 roadmap reconciliation explicitly identify two long-term consumers.

1. Humans investigating repositories and documents.
2. Coding agents consuming structured machine-readable evidence.

The November discussions specifically preserve Claude Code and Codex as agent-alone comparison baselines.

PeriAgent is the most advanced realization of one integration pattern. The strategic intent is broader.

#### The intended relationship

```text
                    Human users
                         │
                 Foundry product UI
                         │
   Claude Code ──┐       │       ┌── PeriAgent
   Codex ────────┼───────┴───────┼── Other agents
   MCP clients ──┘               │
                                 │
              Versioned evidence interfaces
                         │
       ┌─────────────────┼─────────────────┐
       │                 │                 │
  Navigation       Structural facts   Retrieval
  Source reads     Dependencies       Provenance
  Declarations     Trace / Impact     Citations
       │                 │                 │
       └─────────────────┼─────────────────┘
                         │
         Generation-scoped knowledge store
```

This diagram represents the strategic direction. Native Claude, Codex and MCP integrations have not been established by the reviewed evidence.

### 5.2 Critical discovery — [ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)

[ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md) is potentially the most important architectural record currently missing from main.

It exists in open PR [#482](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/482), with owner acceptance recorded on December 4.

Its decision establishes that:

- External agents consume the versioned product API.
- The product API is the supported typed contract for programmatic consumers.
- New declarations access belongs under /v1/product.
- Existing legacy routes retain compatibility.
- New capabilities should extend the product API with versioned schemas and regenerated contracts.

This is independently acknowledged in the merged December 5 OpenWorker evaluation.

#### Conflict with the latest integration

The current investigation gate permits four evidence operations through the older /v1/repos/... family:

- Orient.
- Source file discovery.
- Source reading.
- Locate.

The declaration endpoint exists under /v1/product/.../declarations and is absent from that gate.

Sources: [Gate configuration](/gate/templates/default.conf.template), [product OpenAPI contract](/frontend/openapi/product.openapi.json), [Spec 023](/specs/023-periagent-investigate-v1/spec.md).

The existing gate is an intentional, narrow security boundary. Its current implementation is understandable.

The strategic question is whether this remains a compatibility arrangement or becomes the permanent external evidence interface.

Without reconciliation, Foundry risks maintaining two increasingly different evidence capabilities:

- A richer product API for humans and general programmatic consumers.
- A narrower legacy evidence interface used by the integrated investigation runtime.

The danger is that new structural capabilities become available to one consumer while remaining invisible to another.

Preserve the [ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md) decision independently of any immediate migration or security change.

### 5.3 The original agent-integration program remains unfinished

The roadmap contains an explicit AG0–AG5 sequence.

| Workstream | Original objective | Current assessment |
|---|---|---|
| AG0 | Versioned, machine-readable evidence and source identity. | Substantial implementation. Remaining gaps in completeness, discoverability and contract consistency. |
| AG1 | Narrow read-only MCP proof of value. | Planned, without a demonstrated Foundry MCP implementation. |
| AG2 | Reproducible bug-localization benchmark. | Research and evaluation direction preserved. |
| AG3 | Bounded evidence repair and sufficiency. | Partial structural workflows exist. General ordinary-query repair remains unfinished. |
| AG4 | Conservative patch-impact analysis. | Later, evidence-gated capability. |
| AG5 | Evidence-backed fix proposals. | Aspiration, explicitly uncommitted. |

Source: [Phase 6 coding-agent integration](/DOCS/audit/07-Roadmap.md).

The roadmap explicitly acknowledges that several of these items had no issue.

Their absence from the tracker is therefore expected.

### 5.4 MCP remains strategically relevant

MCP was discussed as a way to make existing Foundry intelligence available to capable agents without building another full coding agent.

Candidate tools included:

- Repository inventory and orientation.
- Symbol resolution and evidence lookup.
- Exact source retrieval.
- Relationship and caller queries.
- Execution tracing.
- Impact analysis.
- Generation discovery and evidence manifests.

These were illustrative tools, without approved API commitments.

The underlying question remains:

> Can an external agent obtain better evidence, reach a correct diagnosis faster, or consume fewer resources when equipped with Foundry?

A successful MCP connection alone would provide little evidence toward that question.

The October sequence placed the narrow MCP pilot after document-quality gates. The November outlook suggested testing MCP early. Neither record establishes an explicit cancellation of the other.

This sequencing tension should remain visible for owner review.

### 5.5 The missing strategic evaluation

The most important uncompleted experiment is the incremental value of Foundry itself.

| Comparison | What it would establish |
|---|---|
| Claude Code with ordinary tools versus Claude Code with Foundry | Incremental value to an existing capable agent. |
| Codex with ordinary tools versus Codex with Foundry | Whether the value transfers across agent implementations. |
| PeriAgent with source navigation versus additional structural tools | Whether Foundry's graph materially helps investigation. |
| Equivalent agent tasks through MCP versus direct HTTP | Whether integration ergonomics affect practical utility. |

These comparisons derive from existing research and planning records. They are not newly authorized experiments.

The original evaluation criteria include correctness, evidence coverage, unsupported claims, tool calls, token consumption, latency and cost.

Sources: [Agent use cases and issue evaluation](/DOCS/notes/2026-11-12-strategy-notes/06-Agent-Use-Cases-and-Issue-Evaluation.md), [experiments and open decisions](/DOCS/notes/2026-11-12-strategy-notes/08-Experiments-Gates-and-Open-Decisions.md).

---

## 6. Horizon 4 — Repository, document and enterprise intelligence

### 6.1 The original long-term vision

The November 10 full strategic discussion describes three possible product identities.

| Vision | Purpose |
|---|---|
| A | Better graph-aware retrieval and generation. |
| B | Repository and document intelligence platform. |
| C | Evidence-grounded investigation platform. |

The discussion expresses a preference for pursuing Vision C through the foundations of Vision B.

That preference explains the current architecture particularly well.

PeriAgent advances the investigation experience. Foundry's repository and document intelligence remain the durable foundations.

The November discussion was exploratory. It did not authorize a wholesale change in product scope.

Source: [Full vision and strategic roadmap](/DOCS/notes/20261110-full-vision-and-strategic-roadmap.md).

### 6.2 Repository intelligence beyond source access

Several ambitions remain beyond the current V1 product.

#### Architecture intelligence

[#203](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/203) preserves the objective of a maintained, mechanically derived architecture fact layer.

Examples include:

- Services and endpoints.
- HTTP calls across services.
- Database and storage dependencies.
- Deployment and configuration relationships.
- Architecture diagrams derived from traceable source facts.
- Cross-service execution explanations.

Closed issues [#220](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/220) and [#221](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/221) delivered useful structural prerequisites.

They do not complete the broader [#203](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/203) commitment.

An architectural diagram should remain a derived view whose claims can be traced to evidence.

#### Temporal intelligence

The earliest [README_VISION.md](/README_VISION.md) describes versioned snapshots and structural change comparison.

Current implementation supports repository and file lineage, generation identity and some incremental reuse.

Those capabilities do not yet establish comprehensive historical graph querying, dependency comparison over time or revision-aware impact analysis.

The original ambition remains strategically useful:

- What changed between revisions?
- Which dependencies appeared or disappeared?
- What callers could be affected by a proposed change?
- Which previous investigations are invalidated by new source?

These are longer-term capabilities requiring explicit lifecycle and retention decisions.

#### Semantic precision

The November strategy records identify limitations of purely syntactic extraction and heuristic call resolution.

The proposed directions include:

- SCIP-assisted semantic enrichment.
- Compiler or language-server definition evidence.
- Explicit confidence and unresolved relationships.
- Query-specific use of graph evidence.
- Better handling of receivers, dynamic dispatch and framework routing.

SCIP remains a research candidate. The evidence does not establish an adoption decision.

Source: [SCIP and graph evidence strategy](/DOCS/notes/2026-11-12-strategy-notes/2026-11-12-scip-semantic-enrichment-and-graph-evidence-strategy.md).

### 6.3 Document intelligence — the largest neglected strategic workstream

This is the most substantial long-term capability at risk of being forgotten.

Foundry's name, original architecture, research program and [Phase 6 roadmap](/DOCS/audit/07-Roadmap.md) all preserve document intelligence as an independent product capability.

Recent investment has overwhelmingly concentrated on code intelligence.

#### Existing foundations

- DocumentNode and DocumentRelationship.
- Markdown section hierarchy.
- Docling preprocessing.
- OCR support.
- Document vector retrieval.
- Repository Markdown-to-code linking.
- An established document evaluation protocol.

#### Known unresolved blocker

The October [document baseline](/DOCS/evaluations/2026-10-12-document-rag-baseline.md) froze four documents and twelve questions.

The first upload failed because the [Markdown extractor](/ingestion_service/src/core/extractors/markdown_extractor.py) returned the newer ExtractionResult representation while run_with_sections() continued to consume legacy dictionary artifacts.

The mismatch remains visible in the current implementation.

Sources: [#338](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/338), [ingestion pipeline](/ingestion_service/src/core/pipeline.py), [Markdown extractor](/ingestion_service/src/core/extractors/markdown_extractor.py), [document baseline](/DOCS/evaluations/2026-10-12-document-rag-baseline.md).

The twelve-question baseline therefore has no established end-to-end quality result.

#### The preserved document program

| Workstream | Intended capability |
|---|---|
| D0 | Frozen document retrieval and reliability baseline. |
| D1 | Bounded, observable ingestion throughout parsing, OCR, chunking, embedding and readiness. |
| D2 | Page and block structure, layout and provenance. |
| D3 | Structure-aware chunking that preserves relationships within documents. |
| D4 | Selective OCR and visual escalation for difficult material. |
| D5 | Provider comparison and optional isolated GPU processing. |

The research specifically identifies complex tables, scanned PDFs, screenshots and structure loss as cases where ordinary extraction can fail.

[#204](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/204) preserves selective OCR. It represents only part of the program.

Sources: [Document intelligence research](/DOCS/research/2026-10-04-document-intelligence-research-lessons.md), [Phase 6 document workstream](/DOCS/audit/07-Roadmap.md), [local ingestion blocker](/DOCS/test_results/2026-10-12-document-rag-local-ingestion-blocker.md).

Document intelligence remains an unfinished product direction with a known blocker. There is no evidence that it was formally abandoned.

### 6.4 Enterprise intelligence

The enterprise plan remains coherent with both the original vision and more recent work.

Its eventual capabilities include:

- Authentication and authorization.
- User, team, tenant and repository isolation.
- Private Git hosting integration.
- Secure credential management.
- Auditable intelligence access.
- Operational monitoring.
- Durable execution.
- Reproducible deployment.
- Richer investigation and architecture views.
- Engineering workflow integration.

The original enterprise demonstration envisaged a private repository being refreshed incrementally, a pull request triggering impact analysis, and a developer investigating the resulting evidence through a web interface.

This remains a useful long-term product description.

#### Current position

[#208](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/208) deliberately defers enterprise implementation, with the [ADR-057](/DOCS/adr/ADR-057-react-typescript-product-frontend.md) frontend exception.

Recent work has delivered useful prerequisites:

- React product interface.
- Versioned product API.
- Gateway credentials and connection controls.
- Network isolation.
- Loopback deployment defaults.
- Capture and log privacy controls.

These do not establish multi-user authorization or an enterprise-ready security boundary.

In particular, [Spec 023](/specs/023-periagent-investigate-v1/spec.md) explicitly retains a single-user model and excludes server-side investigation history, user management and repository grants.

Sources: [Enterprise platform plan](/DOCS/audit/05-Enterprise-Platform-Plan.md), [product access review](/DOCS/notes/20261124-product-api-access-enforcement-review.md), [#519](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/519).

---

## 7. Evaluation commitments that must survive the integration era

A recurring lesson throughout Foundry's history is that successful retrieval, successful execution and correct answers are independently measurable.

### 7.1 Important historical results

| Investigation | Finding | Preserved implication |
|---|---|---|
| [#240](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/240) | Strong frozen repository-overview results on the development repository. | Generalization remains a separate question. |
| [#254](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/254) | Automatic behavior-evidence selection failed its acceptance gate. | Deliberately parked, with failed evidence retained. |
| [#342](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/342) | Implementation questions could receive documentation-only evidence. | Increasing context cannot recover missing candidates. |
| [#345](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/345) | Model behavior varied with inference state and configuration. | Single-run model comparisons are insufficient. |
| [#359](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/359) | Frozen graph selection failed on held-out Mealie questions, including 0/3 end-to-end. | Deterministic preselection alone did not generalize. |
| [#375](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/375)/[#377](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/377) | Source-navigation agents recovered substantially more evidence on revealed questions. | Promising development evidence with limited generalization. |
| [#398](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/398) | Experimental intent routing produced incorrect deterministic choices. | No general router was selected. |
| [#416](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/416) | Verified range coverage increased from 25.8% to 88.4% on Mealie. | Markdown readability and other range limitations remain. |
| December 5 OpenWorker | A known-path source read supported a correct answer while Ask failed. | Source access and semantic discovery require separate evaluation. |

Sources: [#359 final report](/DOCS/test_results/2026-11-14-359-final-report-and-recommendation.md), [#416 live verification](/DOCS/test_results/2026-11-22-416-live-verification.md), [#345 reproducibility report](/DOCS/test_results/2026-11-12-345-round3-repro-and-retrieval.md), [intent-planning results](/DOCS/evaluations/intent-obligations/planning-comparison-results.md).

#### Evidence outside main

The important [#375](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/375) and [#377](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/377) diagnostic results remain in:

- PR [#376](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/376) — source-navigation agent diagnostic.
- PR [#378](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/378) — agent model ladder.

Both are still open.

The merged [November 16 direction note](/DOCS/notes/20261116-direction-after-375-377-agent-over-local-index.md) relies heavily on these experiments.

Their strategic influence exceeds their visibility in the merged evidence archive.

### 7.2 E1 remains unresolved

The E1 program contains two deliberately separated experiments.

| Track | Purpose | Status |
|---|---|---|
| Named-symbol-first | Test whether changing chunk ordering improves delivery. | Control recorded, candidate under [#323](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/323). |
| Statement-level delivery | Evaluate source-faithful statement delivery under the frozen contract. | Contract accepted, implementation and evaluation outstanding. |

The twelve held-out cases across Hatch, Werkzeug and pdfminer.six were selected, independently reviewed, frozen and pinned.

The November control was replayed twice. It did not produce a candidate verdict.

The original owner decision prohibits treating chunk-ordering wins as satisfaction of the statement-level contract.

There is also an unresolved owner decision concerning whether the same twelve cases remain eligible for the later statement-level evaluation after control outcomes have been observed.

Sources: [E1 control and candidate handoff](/DOCS/notes/20261108-e1-control-baseline-and-candidate-handoff.md), [control baseline](/DOCS/test_results/2026-11-08-e1-held-out-control-baseline.md), [#294](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/294), [#323](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/323).

The emergence of PeriAgent may change the relative value of this experiment. It does not retrospectively resolve it.

### 7.3 The graph's evolving role

The [November 16 direction note](/DOCS/notes/20261116-direction-after-375-377-agent-over-local-index.md) proposes moving away from expecting the graph to preselect every necessary piece of implementation evidence.

Instead, graph capabilities could support investigation through:

- Candidate navigation.
- Route inventory.
- Reverse dependency discovery.
- Caller analysis.
- Evidence completeness checks.
- Verification of source relationships.

This is a promising research direction that aligns naturally with PeriAgent.

It still requires comparative evidence.

The unresolved question is whether graph-enabled investigation improves correctness, completeness, cost or latency compared with an equally capable agent using ordinary source search and reads.

[#373](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/373) remains paused. The earlier evidence does not establish that graph intelligence is unnecessary.

### 7.4 Evaluation assets must survive housekeeping

The following materials have continuing strategic value:

- Frozen case manifests.
- Source and corpus hashes.
- Generation identifiers.
- Independent ground truth.
- Failed experimental candidates.
- Historical negative results.
- Provider request metadata.
- Model, runtime and configuration identities.
- Comparison scripts.
- Evidence manifests and raw-capture indexes.

The raw-artifact policy correctly separates bulky or sensitive material from Git. However, a hash index alone cannot reproduce an experiment after the underlying evidence has disappeared.

This distinction matters for [#514](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/514) and the proposed enforcement work in [#518](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/518).

The governing sources remain [ADR-054](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md), [evaluation research](/DOCS/research/2026-10-04-evaluation-and-experimental-method-lessons.md), [evaluation methodology](/DOCS/audit/08-RAG-Quality-Evaluation-Methodology.md) and [retrieval decision gates](/DOCS/audit/09-Retrieval-Technique-Decision-Gates.md).

---

## 8. Architectural decision reconciliation

### 8.1 ADR preservation register

The following consolidates the complete current ADR series and its historical lineage.

| ADR | Subject | Preservation assessment |
|---|---|---|
| 030 | Unified artifact graph | Foundational. December declaration-occurrence amendment is important. |
| 031 | Canonical identity | Foundational. Distinguish graph identity from individual declaration occurrence. |
| 032 | Symbol and call resolution | Accepted. Static approximation and semantic gaps remain. |
| 033–037 | Persistence, repository inputs, embeddings, rebuilds and logging | Earlier foundational records with mixed status wording. Later decisions refine their implementation. |
| 038 | Pipeline construction ownership | Accepted, implementation gap remains recorded in [#165](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/165). |
| 039 | Artifact-level embedding | Explicitly superseded. |
| 040 | Code-intelligence embedding | Phase 1 accepted. Later [ADR-056](/DOCS/adr/ADR-056-embedding-input-contract.md) materially refines embedding behavior. |
| 041 | Persistent artifact text | Remains essential for navigation, verification and reconstruction. |
| 042 | DocumentNode creation ownership | Preserves distinct code and document ingestion responsibilities. |
| 043 | Markdown extraction | Accepted. Consumer compatibility defect remains relevant. |
| 044 | Shared graph models | Accepted. |
| 045 | Hybrid vector and graph retrieval | Governs ordinary retrieval. External investigation is a separate execution path. |
| 046 | Uploaded document graph | Accepted, with outstanding operational and quality gaps. |
| 047 | Docling preprocessing | Accepted. Format support does not establish end-to-end document quality. |
| 048 | Cross-artifact linking | Important foundation for repository and design-document intelligence. |
| 049 | Ingestion ownership and recovery | Accepted. Durable execution remains a distinct ambition. |
| 050 | Repository lifecycle | Accepted and amended. Atomic generation publication remains unresolved. |
| 051 | Generation-aware graph cache | Accepted and amended through snapshot work. |
| 052 | Evidence delivery and context selection | Accepted. Continued relevance to Ask and evaluation. |
| 053 | Source authority and provenance | Proposed, despite useful implementation already delivered. |
| 054 | Evaluation isolation | Accepted and strategically essential. |
| 055 | Batch node-text access | Accepted decision, implementation deferred under [#282](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/282). |
| 055 supplement | Deterministic source navigation | Accepted and implemented. |
| 056 | Embedding-input contract | Accepted and implemented. |
| 057 | React product frontend | Accepted. Creates the frontend exception to [#208](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/208). |
| 058 | Route registration identity | Proposed record, while corresponding behavior shipped through [#459](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/459)/[#460](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/460). |
| 059 | Supported external-agent interface | Owner acceptance recorded in open PR [#482](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/482). Missing from main. |
| 060 | Gateway authentication, pins and ceilings | Accepted and implemented within the recorded offline scope. |

Source collection: [DOCS/adr (DOCS/adr/)](/DOCS/adr).

The archived ADRs preserve the earlier DocumentNode, relationship-aware retrieval, OCR escalation, service isolation and orchestrator responsibility discussions. They provide useful lineage where current research revisits similar ideas.

Their historical status should remain separate from the current Foundry decisions.

---

### 8.2 Decisions overtaken or qualified by implementation

#### A. Artifact-level embedding

Earlier architectural guidance describes embeddings at artifact granularity.

[ADR-056](/DOCS/adr/ADR-056-embedding-input-contract.md) now specifies exact passage-level embedding inputs and bounded windows.

Artifact identity continues to matter. The embedding unit and graph identity are no longer interchangeable concepts.

#### B. The graph as the universal answer mechanism

The original vision placed considerable confidence in graph traversal for behavioral questions.

The [#359](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/359) experiments demonstrated material limitations in that assumption.

The graph remains valuable for structural intelligence. Its incremental value to agent-based investigation remains to be established.

#### C. Internal agent versus external investigation

[#207](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/207) explicitly defers a general Foundry-built investigator until other capabilities and evaluation gates justify it.

The [December 6 assessment](/DOCS/notes/2026-12-06-investigate-roadmap-and-issue-breakdown-assessment.md) considered Foundry-owned execution and identified the conflict with [#207](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/207).

[Spec 023](/specs/023-periagent-investigate-v1/spec.md) subsequently selected an external PeriAgent runtime with a Foundry-owned product and gateway boundary.

The later accepted architecture effectively displaces the December 6 internal-engine proposal for V1.

It does not automatically authorize a future internal investigation engine or resolve the original [#207](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/207) research gate.

Sources: [December 6 assessment](/DOCS/notes/2026-12-06-investigate-roadmap-and-issue-breakdown-assessment.md), [Spec 023](/specs/023-periagent-investigate-v1/spec.md).

#### D. Database ownership

CLAUDE.md describes ingestion as the exclusive owner of database access.

The project constitution and implementation recognize direct vector-store access to its own database tables.

The surviving architectural principle is service-specific ownership and controlled interfaces between services. The blanket wording in the agent guidance is broader than the implementation permits.

Source: [Project constitution](/.specify/memory/constitution.md).

#### E. Frontend deferral

The enterprise roadmap originally deferred richer product UI work.

[ADR-057](/DOCS/adr/ADR-057-react-typescript-product-frontend.md) created an explicit exception, and React implementation has advanced considerably.

The richer UI decision is settled. Broader enterprise access control remains deferred.

#### F. Reranking

The original quality gate returned a NO-GO for prioritizing reranking.

A reranker was subsequently built deliberately to enable comparison.

Its implementation does not establish evidence for enabling it by default. That decision remains deferred.

Source: [Reranker decision record](/DOCS/notes/20260915-reranker-built-ahead-of-evaluation-gate-decision.md).

---

## 9. Research hypotheses that remain valuable

These ideas recur throughout the research collections and strategy discussions. None should be silently converted into an implementation commitment.

| Hypothesis | Current strategic standing |
|---|---|
| Exact-symbol retrieval combined with lexical and vector candidates | Worth evaluating against observed discovery failures. |
| Claim-specific source authority | Partially implemented, broader policy remains undecided. |
| Evidence-aware routing | Experimental results insufficient for general adoption. |
| Multipass evidence gathering | Plausible benefit for complex questions, requires controlled comparisons. |
| Graph-assisted agent verification | Particularly relevant after PeriAgent integration. |
| SCIP semantic enrichment | Potential improvement to structural precision. |
| Alternative graph databases | Conditional on demonstrating a storage bottleneck. |
| Larger or stronger local models | Requires controlled hardware and quality comparisons. |
| Specialized embedding models | Requires index compatibility and controlled retrieval evaluation. |
| Shared investigation infrastructure for code and documents | Exploratory architecture. |
| Persistent investigation memory | Requires generation-aware invalidation and provenance decisions. |
| Multi-agent delegation | Future hypothesis following evidence from bounded single-agent execution. |
| Selective visual document processing | Supported by document research, with resource and provider constraints. |

The November discussions explicitly retain PostgreSQL/pgvector as the control against which other graph engines would need to demonstrate a measurable advantage.

No adoption decision was found for Apache AGE, Neo4j, HelixDB, Grafeo, SurrealDB or another graph engine.

Sources: [November strategy collection (DOCS/notes/2026-11-12-strategy-notes/)](/DOCS/notes/2026-11-12-strategy-notes), [graph-engine discussion](/DOCS/notes/2026-11-12-strategy-notes/07-Graph-Storage-and-Engine-Decisions.md), [future agent architecture](/DOCS/notes/brainstorm-20261116-future-agent-architecture.md).

---

## 10. Consolidated preservation register

The following is a register of existing intentions and unresolved decisions. Its ordering indicates the risk of losing their historical context. It does not prescribe an implementation sequence.

| ID | Item to preserve | Classification | Principal reference |
|---|---|---|---|
| P01 | External agents as first-class consumers | Architectural direction | Phase 6, [ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md), PR [#482](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/482) |
| P02 | Supported typed external evidence API | Accepted, incompletely recorded | PR [#482](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/482) |
| P03 | Investigate product acceptance beyond first success | Accepted, unfinished | [Spec 023](/specs/023-periagent-investigate-v1/spec.md) |
| P04 | Independent purpose and quality boundary of Ask | Unresolved product decision | [#457](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/457), PR [#458](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/458), [#504](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/504) |
| P05 | Structural intelligence independent of retrieval | Owner-agreed direction | PR [#465](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/465), [ADR-030](/DOCS/adr/ADR-030-unified-artifact-graph.md) amendment |
| P06 | Declaration operational benchmark failure and inconclusive measures | Deferred investigation | [#471](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/471), PR [#482](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/482) §14.7 |
| P07 | Reliable rebuild publication and recovery | Unfinished | [#286](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/286), [#205](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/205) |
| P08 | Extraction and query completeness reporting | Unfinished | CI-04, CI-05, [#309](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/309), [#478](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/478) |
| P09 | Model settings and ceilings across Ask and Investigate | Accepted future direction | [#494](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/494) |
| P10 | Provider qualification and embedding portability | Unfinished / research | [#488](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/488), [#535](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/535), [ADR-056](/DOCS/adr/ADR-056-embedding-input-contract.md) |
| P11 | Cloud and Apple Silicon validation | Directional goal | November 10 outlook |
| P12 | January 2027 strategic review | Explicit review point | November 10 outlook |
| P13 | MCP integration proof of value | Planned, unscoped | AG1 |
| P14 | Claude and Codex incremental-value comparisons | Research | AG2, November strategy |
| P15 | Graph contribution to investigation | Research | [#359](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/359), [#375](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/375), [#377](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/377) |
| P16 | Frozen E1 experiments and control eligibility | Unfinished | [#294](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/294), [#323](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/323), [#276](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/276) |
| P17 | Deferred behavioral evidence and overview evaluations | Deferred | [#254](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/254), [#243](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/243) |
| P18 | Document ingestion compatibility and frozen baseline | Blocked | [#338](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/338), D0 |
| P19 | Structured document and selective OCR intelligence | Planned / research | D1–D5, [#204](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/204) |
| P20 | Architecture facts and derived views | Existing commitment | [#203](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/203) |
| P21 | Historical and revision-aware intelligence | Aspiration | README_VISION, November vision |
| P22 | Enterprise authorization and workflow integration | Deliberately deferred | [#208](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/208), enterprise plan |
| P23 | Adaptive investigation architecture, memory and delegation | Research / deferred | [#207](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/207), November brainstorm |
| P24 | Preservation of negative results and reproducibility evidence | Architectural obligation | [ADR-054](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md), [#514](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/514), [#518](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/518) |

---

## 11. Matters for owner review

These are the questions exposed by reconciliation. They do not require immediate decisions to preserve the underlying strategy.

### 1. What constitutes Code Intelligence V1 completion?

The existing records support a distinction between successful technical integration, product controls, operational reliability and demonstrated answer quality.

The owner may ultimately accept limitations in any of these areas. Those limitations should remain explicit.

### 2. Is Foundry's product API still the intended universal programmatic interface?

[ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md) indicates that it is. The current PeriAgent gate uses the legacy evidence interface.

The long-term relationship between these two contracts remains unresolved in the merged architectural record.

### 3. What must Foundry demonstrate independently of PeriAgent?

The original discussions establish a compelling criterion.

Can Foundry improve the performance of an already capable agent on unfamiliar repository tasks?

That criterion remains relevant regardless of which agent provides the investigation experience.

### 4. Does the earlier document-first sequencing still apply to MCP?

The October roadmap and November portability discussion express different scheduling preferences.

The document program itself remains unfinished under either interpretation.

### 5. Which original evaluation commitments still warrant execution?

E1, [#254](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/254), [#243](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/243), [#373](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/373), [#400](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/400) and the proposed graph-tool comparison address different technical questions.

Some may have reduced strategic value after the integration. Retirement would be a deliberate decision, with the original evidence and reasoning preserved.

### 6. How should the December portability goals be assessed in January?

The historical outlook explicitly anticipated this review.

It identified March 2027 for a strong demonstration, May 2027 for a useful agent-connected engine, and November 2027 for competitiveness in selected areas.

These were aspirations with acknowledged uncertainty. They provide a useful historical reference for assessing actual progress.

---

## 12. Final assessment

The strategic progression that emerges from Foundry's own records is:

| Horizon | Enduring objective |
|---|---|
| 1. Code Intelligence V1 | Deliver a usable, trustworthy product combining navigation, Ask, investigation and verification. |
| 2. Intermediate evolution | Establish reliability, usability, model independence, evaluation discipline and deployment portability. |
| 3. External intelligence service | Demonstrate measurable value to Claude, Codex, PeriAgent and future MCP consumers through reusable evidence services. |
| 4. Intelligence platform | Extend persistent intelligence across repositories, documents, architecture, revisions and enterprise engineering workflows. |

The strongest strategic lesson from the review is that Foundry's enduring value lies in the quality and accessibility of its accumulated intelligence.

Models will change. Investigation runtimes will change. Coding agents and integration protocols will change.

Foundry's durable assets are its representation of source and documents, structural understanding, generation integrity, evidence fidelity, provenance, controlled retrieval and ability to demonstrate what is known and what remains uncertain.

PeriAgent gives those assets an important new consumer. The earlier strategic discussions envisioned several more.

Our housekeeping should preserve that distinction.

---

Review complete. No issues were created or changed, no roadmap or repository files were modified, no deployment was contacted, and no project scope was changed. The working tree remains clean.

---
title: "Ask and Investigate on py-coding-agent — repository purpose and cross-file evidence"
date: 2026-12-20
type: test-result
status: diagnostic
tags: [code-intelligence, repository-overview, evidence-survival, source-navigation, investigate]
related:
  - "[Project status](/DOCS/status.md)"
  - "[October evaluation of the same repository](/DOCS/test_results/2026-10-10-py-coding-agent-real-repo-verification.md)"
  - "[Evaluation isolation and generalization](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md)"
  - "[Strategic preservation review](/DOCS/audit/2026-12-19-strategic-preservation-review.md)"
---

# What did Foundry know about the repository, and what reached the model?

**The index contains a clear description of the project. Neither reported
broad Ask answer established it, and all four broad Investigate runs ended
without findings.** Naming the root README brought its path into Ask's
passage list. Hosted Qwen still reported seeing only a heading. In contrast,
hosted DeepSeek answered a precise cross-file Python question in both action
modes. The native answer cited the import more precisely.

These observations expose three questions for Code Intelligence V1. Can a
consumer read the relevant file? Does the useful passage survive retrieval
and assembly? Can the product use the existing overview mechanisms on this
repository? Each question needs separate evidence.

## Scope and provenance

| Item | Recorded value |
| --- | --- |
| Indexed repository | [py-coding-agent at f854303e6e44](https://github.com/sankar-ramamoorthy/py-coding-agent/tree/f854303e6e44ff95d94792d24868442a28080ba2) |
| Generation | `56341374-5930-4867-aec3-db87b0bd17ac`, indexed 2026-12-05 19:44:51 as displayed |
| Overview | Partial coverage, 277 of 288 files indexed. Inventory counts were 178 Markdown, 99 Python, 3 TOML, 1 YAML and 7 other. Those counts describe 288 files. |
| Structural inventory | Three Python project manifests at the root, in `kb-template/` and in `mcp_servers/datetime/`. Compose services `datetime-mcp` and `py-coding-agent`. |
| Developer stack | React, orchestrator, model service and gate at Foundry `a123d8a` ([#541](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/541)). Ingestion and vector services retained `46fe0e7`. The deployed PeriAgent image remained at `9ac3f16`. |
| Evidence | Owner-supplied React output, read-only inspection of the same ready generation, source API checks and direct calls to the existing policy functions. No new inference, ingestion or deployment during review. |

The pasted output identifies consulted paths, sometimes without ranges. It
does not preserve the final provider request or per-stage passage IDs. The
order below follows the display. Repeated paths can represent different
passages. Missing settings, times and costs are unknown. No raw prompts,
credentials, signed run URLs or provider captures are included.

Under [ADR-054](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md)
this is a development and diagnostic corpus. These observations do not
change the frozen #240 result, establish a model ranking, demonstrate
generalization or close any [Spec 023 gate](/specs/023-periagent-investigate-v1/spec.md).

## Ask — four observations

**A.** “what is this repo about?”

**B.** “What is the purpose of this repository according to its root README.md?”

| Question | Provider and model | Answer assessment |
| --- | --- | --- |
| A | NEAR `Qwen/Qwen3.8-27B` | Named the Python coding-agent project and qualified the limited context. Focused on the knowledge-base scaffold, its tests, skills and documentation. Missed the agent's core behavior. |
| A | Ollama `qwen2.5-coder:7b-instruct-q5_K_M` | Treated the knowledge-base scaffold as the repository's purpose. Overgeneralized from a component. |
| B | Ollama `Qwen3:4b` | No answer text in the supplied extract. Whether the response was empty or omitted during copying remains unresolved. Do not score this as a model failure. |
| B | NEAR `Qwen/Qwen3.8-27B` | Declined to infer purpose, reporting only a README reference or heading. A plausible abstention. The precise input remains unverified. |

Both models for each question showed the same six paths in the same order.

| Position | A | B |
| --- | --- | --- |
| 1 | `specs/001-kb-template/tasks.md` | `README.md` |
| 2 | `docs/SESSION_LOG.md` | `specs/001-kb-template/plan.md` |
| 3 | `specs/001-kb-template/research.md` | `specs/001-kb-template/plan.md` |
| 4 | `specs/001-kb-template/research.md` | `specs/001-kb-template/plan.md` |
| 5 | `docs/SESSION_LOG.md` | `specs/001-kb-template/tasks.md` |
| 6 | `docs/SESSION_LOG.md` | `specs/001-kb-template/plan.md` |

No passage had a verified line range. A showed no root README, manifest
or implementation passage. B devoted five slots to the template specification.
Passage counts alone cannot establish the share of bytes per file.

The hosted A response reported 4,021 of 4,096 requested bytes delivered.
Both B responses reported 4,052 of 4,096. The local A extract omitted those
figures. The expanded records showed LiteLLM, a 120-second timeout, fallback
disabled and a 2,048-token output limit. Provider context capacity was
unverified. The byte allowance for retrieved evidence is distinct from model
context tokens, generated tokens and Investigate's cumulative budget.

### What the README index actually contains

The [root README](https://github.com/sankar-ramamoorthy/py-coding-agent/blob/f854303e6e44ff95d94792d24868442a28080ba2/README.md)
describes a Dockerized Python coding agent that uses an LLM to reason, call
tools and perform tasks in a sandbox. It explores dynamic execution and
self-extension. That gives a direct criterion for judging A and B.

Read-only counts for exact relative path `README.md` found 29 document nodes
and 97 vector passages. One module contributed 22 passages and 28 sections
contributed 75. The stored module text was 15,662 bytes.

| Canonical ID | Stored chunk index | Bytes | Relevant content |
| --- | ---: | ---: | --- |
| `README.md#readme_md` | 0 | 12 | Only `## README.md` |
| `README.md` | 0 | 822 | Opening project description |
| `README.md#py_coding_agent` | 0 | 822 | Opening project description |

The [Markdown extractor](/ingestion_service/src/core/extractors/markdown_extractor.py)
creates both a module and heading sections. An isolated heading can therefore
coexist with useful introductory passages. **We cannot identify the first
passage delivered in B from the filename alone.** The 12-byte passage is a
candidate explanation. The UI and model answer do not establish its selection.

## Investigate — broad question

The owner asked “what is this repo about” without the final question mark.
All four runs left the question open. The local extracts did not include
action mode, elapsed time or the full effective settings.

| Provider and model | Recorded stop | What the stop establishes |
| --- | --- | --- |
| NEAR `Qwen/Qwen3.8-27B`, native, 15.231 s | Context limit | Either conservative fit estimation or a provider limit prevented progress. The output cannot distinguish them. Both root manifests were unavailable to the reader. |
| Ollama `Qwen3:4b` | Invalid action | The service rejected model output. Compose source was unavailable. |
| Ollama `Qwen3:4b` | Token budget | The next call's reservation would exceed the remaining allowance. Measured provider consumption is unknown. |
| Ollama `qwen2.5-coder:7b-instruct-q5_K_M` | Invalid action | The service rejected model output. No supported findings. |

The hosted run reported no provider context size. A planning allowance of
16,384 and output limit of 8,192 do not establish the provider's actual
window or the prompt length. The rejected actions, context stop and budget
stop are separate outcomes. No trace establishes a common cause.

## Investigate — cross-file control

> How is get_current_datetime_tool registered, and which implementation supplies its return value? Cite the relevant source lines in both server.py and tool.py

| Provider and model | Mode | Seconds | Execution, actions and answer |
| --- | --- | ---: | --- |
| NEAR `deepseek-ai/DeepSeek-V4.1-Flash-1214` | Native | 9.793 | Finished with four supported findings and no reported gaps. Distinguished registration, import and delegation, implementation, and extra startup context. |
| Same DeepSeek | JSON | 10.074 | Finished with two near-duplicate findings and no reported gaps. Correct relationship, incomplete citation coverage of the import. |
| Ollama `qwen2.5-coder:7b-instruct-q5_K_M` | JSON | 45.931 | Repeated an action. The runtime stopped it with no findings and left the question open. A pagination hint was present. It does not establish why the action repeated. |

The two hosted results demonstrate sufficient action execution to finish.
The output does not establish that every intermediate action was valid.
One pair of timings cannot establish a speed advantage.

### Independent check of the citations

- [server.py, lines 14–33](https://github.com/sankar-ramamoorthy/py-coding-agent/blob/f854303e6e44ff95d94792d24868442a28080ba2/mcp_servers/datetime/datetime_mcp/server.py#L14-L33)
  imports `current_datetime` on line 14. Inside `main()`, line 21 creates
  FastMCP, line 23 applies `@mcp.tool`, line 24 defines the tool and line 26
  returns `current_datetime()`. Lines 29 and 32–33 establish HTTP startup
  and the main guard.
- [tool.py, lines 10–12](https://github.com/sankar-ramamoorthy/py-coding-agent/blob/f854303e6e44ff95d94792d24868442a28080ba2/mcp_servers/datetime/datetime_mcp/tool.py#L10-L12)
  implements the function and returns the current UTC time in ISO format.

The indexed texts of both Python files matched the pinned GitHub blobs
by SHA-256 after UTF-8 encoding. Native cited
server lines 20–25, 14, 24–26 and 27–33, plus tool lines 10–12. Both JSON
findings cited server lines 16–29 and tool lines 10–12. The JSON ranges
omit the import on line 14. A verified range can exist while leaving a
claim unsupported. Count distinct claims separately from finding count.

### Execution settings and accounting

The three detailed cross-file runs and the hosted broad run reported the
same limits of 8 model calls, 8 tool calls, 128,000 model bytes, 2 refusals,
16,384 planning tokens, 300 seconds overall, 8,192 output tokens per call and
240 seconds per call. Actual call counts are unknown. Hosted
reasoning was default. The local cross-file run reported reasoning off,
temperature 0, seed 7, top P 1 and 16,384 provider context tokens.

No token or money budget appeared in those four records. A suggested
100,000-token setting was never confirmed effective. The separate local
budget stop above had no detailed accounting in the extract. Do not infer
zero usage or an invoice from missing fields. The
[accounting contract](/specs/023-periagent-investigate-v1/spec.md#accounting)
ties reporting to budgets. Reporting provider usage independently of a budget
is an owner observation for future discussion.

Earlier [developer smoke runs](/specs/023-periagent-investigate-v1/runtime-model-selection.md)
used different settings and did report token accounting. Keep those separate
from this series. Earlier informal comparisons also reported unusable local
LFM2.5 Thinking 1.2B JSON output (11.49 s), invalid local Qwen3 4B native
actions (111 s and 98 s) and a successful hosted Qwen JSON answer (about
26 s). Comparable settings and generation pins were unavailable for those
summaries. They are excluded from the tables above.

## Three separate questions for review

### 1. Which files can consumers read?

On the pinned generation, the ingestion API's generation-scoped source read
returned HTTP 422 `SOURCE_UNAVAILABLE` for all three paths below. The product
source view also returned unavailable for the README. The file-level records
differ materially.

| Root path | Exact file record type | Stored file text, bytes | Vector passages across this path |
| --- | --- | ---: | ---: |
| `README.md` | `markdown_module` | 15,662 | 97 |
| `pyproject.toml` | `manifest` | 0 | 0 |
| `docker-compose.yml` | `file` | 0 | 0 |

Compose also had two service records with zero text. At the same commit the
[root manifest](https://github.com/sankar-ramamoorthy/py-coding-agent/blob/f854303e6e44ff95d94792d24868442a28080ba2/pyproject.toml)
contains 578 bytes and the
[Compose file](https://github.com/sankar-ramamoorthy/py-coding-agent/blob/f854303e6e44ff95d94792d24868442a28080ba2/docker-compose.yml)
contains 1,332 bytes. The stored README matched its GitHub blob by SHA-256
after UTF-8 encoding. No root Dockerfile
record appeared in this check. Other configuration and architecture files
need their own checks before drawing conclusions.

The [reader](/ingestion_service/src/core/source_navigation.py) requires an
exact file identity, a supported type and stored text. Its five types are
Python, TypeScript, JavaScript, Rust and Java. The
[source navigation contract](/DOCS/architecture/source-navigation-api.md)
explicitly permits discovery of structural records without readable source.
This is consistent with [#379](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/379)
and the [ADR-055 supplement](/DOCS/adr/ADR-055-source-navigation-supplement.md).
The deferred batch node-text API is separate. [#478](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/478)
concerns reporting ingestion omissions.

For Markdown, verify fidelity and line boundaries across more files
before treating it as citable source. For the two root manifests, widening
the reader's type list alone would yield no body. Review persistence as well.
Parsing structure, retaining bounded source and making it available to
authorized readers are separate decisions. Any extension needs to preserve
generation checks, exclusion of sensitive files, read limits and citation
integrity across navigation, Investigate and potential MCP consumers.

### 2. Where did the relevant passages go?

The [September localization work](/DOCS/test_results/2026-09-20-issue-240-orientation-failure-localization.md),
[November evidence record](/DOCS/notes/20261111-code-intelligence-retrieval-failure-evidence.md)
and [retrieval diagnostics](/DOCS/test_results/2026-11-12-retrieval-mechanism-diagnostics.md)
provide a method for locating a loss. Similar symptoms do not establish the
same cause. Follow [ADR-052](/DOCS/adr/ADR-052-evidence-delivery-context-selection.md)
and distinguish stored ordinals from fetch positions. Use the
[evidence trace](/DOCS/audit/WP-T1-retrieval-evidence-trace.md) where available.

For each of the three README candidates above, record the first stage at
which it disappears. Retain canonical ID, document ID, chunk ID, stored
index, rank and bytes where available.

1. Check initial vector results, filters and scores. Was the useful source
   absent from the initial results or ranked below the cutoff?
2. Compare seed and expanded document order, graph relations, caps and
   per-document passage fetches. Was the document retained but its opening
   passage absent?
3. Compare passage ordering, any reranking, per-document limits, repeated
   paths and whole-passage packing under the original 4,096-byte allowance.
4. Compare the final manifest with the exact text delivered to the model
   using an authorized, private capture if available. Record gaps explicitly.
   Only then assess whether the answer overlooked supplied evidence.

A larger budget might admit useful material or more competing passages.
Hold it fixed for the initial comparison. No historical trace was recovered
that establishes a ranking, expansion, packing or generation failure.

### 3. What overview intelligence reaches React?

[React Ask's product adapter](/rag_orchestrator/src/api/v1/product_routes.py)
constructs a standard RAG request. It leaves
[`claim_type` at its default](/rag_orchestrator/src/api/v1/models.py).
The [orchestrator](/rag_orchestrator/src/core/service.py) guards overview
selection behind `claim_type=repository_overview`. The visible structural
overview is a separate product view. Its presence does not establish
inclusion in Ask's generation context.

The [October controls](/DOCS/notes/20261010-issue240-per-request-overview-controls.md)
document an explicit Gradio mode and independent request controls.
The [frozen comparison](/DOCS/test_results/2026-10-08-issue-240-http-structured-comparison.md)
and [October follow-up on py-coding-agent](/DOCS/test_results/2026-10-10-py-coding-agent-real-repo-verification.md)
already separated overview routing, named-source selection, implementation
authority and unresolved graph edges. The [preservation review](/DOCS/audit/2026-12-19-strategic-preservation-review.md)
records the limited generalization of [#240](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/240).
[ADR-053](/DOCS/adr/ADR-053-source-authority-provenance-model.md) remains proposed.

A direct, offline check of the deployed [policy functions](/rag_orchestrator/src/retrieval/repository_overview_policy.py)
gave the following results. These are hypothetical policy inputs. The React
runs above did not invoke this overview path.

| Input | Evidence obligation | Canonical selection for that obligation |
| --- | --- | --- |
| “what is this repo about” with or without a question mark | `current_structure` | None |
| Exact question B | `explicit_source` | None |
| “what is this repository about?” | `repository_purpose` | `CLAUDE.md#claude_md.what_this_project_is` |

An exact graph lookup returned zero nodes for that last identifier on this
repository. An empty canonical selection does not preclude ordinary retrieval.
Simply switching on overview mode cannot guarantee a useful answer here.
Compare the modes explicitly before considering product changes. No automatic
intent classifier, repository-specific ranking rule or roadmap change is approved.

## Proposed next evaluation

The owner's discussion suggested reviewing source access first, passage
selection and survival second, and overview integration third. This order
is provisional. Source navigation and Ask have different data paths.

Use the same model and generation for each pair where possible. Record the
actual provider, model tag, settings, mode, budget, duration, stop reason,
sources, citation coverage, action validity and answer quality separately.
Keep unavailable settings explicit. The tests below are proposed comparisons,
not additional completed runs.

| Same prompt for Ask and Investigate | Evidence to check |
| --- | --- |
| What is the purpose of this repository according to its root README.md? | Opening project description, distinct from the template |
| What dependencies are declared in the root pyproject.toml? | Exact root file, with nested manifests excluded |
| What services are defined in docker-compose.yml? | Compare file content with the two services in the inventory |
| How is get_current_datetime_tool registered, and which implementation supplies its return value? Cite the relevant source lines in both server.py and tool.py | Decorator, import, delegation and UTC implementation |
| What happens when the coding agent receives a user request? | Entry point, dispatch and execution path with any unresolved edges |

Retain the original broad question as a control. Useful variants ask about
component interactions, the primary Python entry point and whether
`kb-template` is the principal application. Compare a request explicitly
asking for README evidence with the broad wording. Keep Gradio overview
controls, model switches, JSON/native changes and budget changes in separate
comparisons. Mealie has [prior exposure in #359](/DOCS/test_results/2026-11-14-359-H-mealie-held-out-results.md).
Use it for product evaluation and account for that history when choosing an
independent corpus.

Other observations for later review include duplicate findings, citations
that omit part of a claim, local action reliability, clearer defaults versus
ceilings, reusable settings and operator-configured provider addresses.
No implementation, acceptance decision or new backlog is implied.

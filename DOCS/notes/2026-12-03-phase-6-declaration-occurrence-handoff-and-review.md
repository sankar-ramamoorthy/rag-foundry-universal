---
title: "Phase 6 declaration occurrences: handoff from Codex to Claude, independent review, and #471 benchmark plan"
date: 2026-12-03
type: note
status: proposed
summary: "Current state, independent review findings and proposed (not yet agreed) operational tolerances for the declaration-occurrence stack. Nothing is merged or deployed."
tags: [handoff, phase-6, declaration-occurrences, source-navigation, issue-468, issue-471, issue-472, issue-464]
related:
  - "[Phase 6 declaration occurrence roadmap (accepted)](/DOCS/proposals/2026-12-02-phase-6-declaration-occurrence-roadmap.md)"
  - "[ADR-030 amendment](/DOCS/adr/ADR-030-unified-artifact-graph.md)"
  - "[ADR-031 canonical identity](/DOCS/adr/ADR-031-canonical-identity-model.md)"
  - "[P1-P4 architecture discussion](/DOCS/notes/2026-12-02-structural-intelligence-architecture-discussion.md)"
  - "[P5: preserve distinct declarations](/DOCS/notes/2026-12-02-preserving-distinct-declarations.md)"
  - "[Storage layout benchmark](/DOCS/test_results/2026-12-02-postgresql-declaration-storage.md)"
  - "[Python inventory equivalence report](/DOCS/test_results/2026-12-03-python-inventory-equivalence.md)"
  - "[Operational acceptance protocol (#471)](/DOCS/evaluations/declaration-survival/operational-acceptance.md)"
  - "[Review evidence scripts](/DOCS/test_results/data/phase6-review-2026-12-03/)"
  - "[Agent execution and verification boundaries](/DOCS/deployment/agent-execution-and-verification.md)"
---

# Phase 6 declaration occurrences: handoff and independent review (2026-12-03)

Written so that a person or another agent (Claude Code, Codex) can resume from the
repository alone. Codex built the stack and ran out of tokens on 2026-12-03; Claude
(Windows host) took over for review, methodology and PR/CI management. Facts below are
labelled **verified** (I observed it, with the method stated) or **inferred/unverified**.
If this note disagrees with `gh pr list` or the issues, those win; this will go stale.

## 1. Where things stand

**Nothing is merged to `main` and nothing is deployed.** A handoff message claimed the
design was "merged"; that is wrong. #469 is still open.

| PR | Base | Head (2026-12-03) | State | CI on that head |
| --- | --- | --- | --- | --- |
| #469 ADR-030 amendment + roadmap | `main` | `c296ad9` | ready for review | 5/5 green after one rerun (attempt 1 hit the #176 ANN flake) |
| #470 occurrence storage, Java overloads (#468, #471) | #469 branch | `b7ffa7e` | draft | 5/5 green |
| #473 multilingual producers (#472) | #470 branch | `bfbe991` | draft | 5/5 green |
| #475 product navigation API | #473 branch | `79d0570` | draft | 5/5 green (handoff says one rerun of the vector-search test was needed) |
| #476 operational acceptance (#471) | #473 branch | `86063b6` | draft | 5/5 green |

**#475 and #476 are siblings on #473, not a linear stack.** They touch no common files
(verified with `git diff --name-only` against `bfbe991`), but the integrated result
(#469 + #470 + #473 + #475 + #476) has never run CI as one. Separate green results do not
replace verifying the integrated release.

The checkout used for this review was `diagnostic/471-occurrence-costs` (#476's branch).

### Issue map

- **#468** persist and page occurrences with Java overload evidence (foundation).
- **#472** multilingual extraction (Java, Python, Rust, TypeScript, JavaScript).
- **#471** lifecycle and operational cost verification. **This is the release gate for
  public exposure.** Open, no comments, no tolerances recorded.
- **#464** diagnostic that measured survival (15/20 in the original graph, 20/20 now, on
  frozen fixtures only: not a claim of general extraction completeness).
- **#176** post-delete ANN recall collapse. The intermittent integration failure lives
  here (see section 3).
- Inherited and relevant: **#286** (a failed re-ingest leaves no servable generation),
  **#417** (same-line prefix source-span verification), **#309** (skipped directories).

### What was built (verified by reading the diff `origin/main...origin/019-multilingual-declaration-extraction` and the #475 diff)

- `declaration_blocks` table: JSONB blocks of at most 64 entries per file artifact,
  `ON DELETE CASCADE` from `document_nodes`; `document_nodes.occurrence_count` and
  `occurrence_coverage` (migration `20261202_occurrence_blocks`, down-revision
  `20261121_node_source_span`, the only child of that revision).
- Extractors (`ingestion_service/src/core/extractors/`) emit `DeclarationOccurrence`
  (qualified name, kind, owner ordinal, verified span or None) plus a per-file
  `DeclarationCoverage` (status `partial` or `verified_empty`, scope, reason) in the same
  parse pass as the graph. `GraphAssembler` carries them on `RepoGraph.occurrences`.
- `CodebaseGraphPersistence._replace_occurrences` deletes **all** of the repository's
  blocks and re-inserts them inside the same advisory-locked transaction that upserts
  nodes. There is no block reuse (the roadmap allows "regeneration first").
- Reader: `ingestion_service/src/core/declaration_navigation.py` reads under the
  ready-generation fence with the shared `Budget` (queries, scan bytes, deadline).
  Page size is 1 to 64; the cursor encodes repo, generation, path and ordinal.
- #475 adds ingestion `GET /v1/repos/{id}/source/declarations`, orchestrator
  `GET /v1/product/repos/{id}/declarations` (product API 0.5.0), shared
  `shared/declaration_navigation.py`, and the generated frontend contract.
- The existing orchestrator Python inventory (`rag_orchestrator/src/core/execution_policy.py`
  `inventory`) is **unchanged and still serves customers** (WP4 deliberately deferred).

## 2. Rules and boundaries for whoever resumes

- The owner decided: review first; **no fixes, merges, deploys or benchmark runs without
  explicit authorization**; architecture and scope changes are discussed with the owner
  first; **do not change coverage semantics yet** (record the conflation in section 4 as a
  finding only).
- Merge gate (CLAUDE.md): every required CI job green on the PR's current head. #469's red
  integration job is the known flake, not a regression, but it must still be green on the
  head being merged.
- Production deployment is operator-owned. Linux host is a second dev machine
  ([agent boundaries](/DOCS/deployment/agent-execution-and-verification.md)).
- Division of labour agreed 2026-12-03: **Windows Claude** does implementation review,
  benchmark methodology, acceptance criteria, PR and CI management. **Linux Claude** does
  environment verification, benchmark execution after approval, raw measurement
  collection and live operational verification. Both must follow one written protocol
  (the operational-acceptance document plus the decisions recorded in #471). Isolate
  benchmark data from the deployed corpus and services.
- Raw benchmark captures go to the **main checkout's** `DOCS/test_results/_raw/`, never a
  worktree, with an entry in `DOCS/test_results/raw-index.json`.
- Do not `uv sync` in `ingestion_service`; use the root `.venv` for tests and probes.

## 3. Step 1: the #469 integration failure (verified)

The failure is the known intermittent
`vector_store_service/tests/core/vectorstore/test_ann_index_usage.py` failure, tracked in
**#176** (evidence comment:
<https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/176#issuecomment-7395998809>).

| Run | PR | Result | Observed |
| --- | --- | --- | --- |
| 45907121728, job 140206412507 | #456 | 3 failed, 9 passed | `assert 0 > 0`, `assert 3 == 5`, `assert 0 > 0` |
| 47014910457, job 143941841056 | #465 | 3 failed, 9 passed | `assert 0 > 0`, `assert 0 == 5`, `assert 0 > 0` |
| 47037410101 attempt 1, job 144016969354 | #469 | 3 failed, 9 passed | same as #465 |
| 47037410101 attempt 2 | #469 | all 5 jobs passed | diagnostic rerun |

Facts: the three failing tests are exactly the ones that run `similarity_search` with a
`metadata_filter`; the nine EXPLAIN-only tests pass. In each failing run the existing
"Diagnose post-delete ANN failures" CI step ran `VACUUM (ANALYZE)` and re-ran the file in
the same job and it passed (12 passed). That step also re-executes the tests, so vacuum
is not separated from re-execution. **The cause is not established.** The store already
sets `hnsw.iterative_scan = relaxed_order` and `hnsw.max_scan_tuples = 20000` for
filtered searches (issue #150), so a missing setting is not the explanation. Do not
weaken the test. Append each future occurrence to #176 with its run ID.

## 4. Step 2: independent review findings

Scope of the review: the diffs of #470, #473 and #475 against the roadmap, spec 018, ADR-030
and P1-P5; the extractors, persistence, reader and endpoint code; the tests that exist.
**Not reviewed in depth:** `source_span.verified_range` internals, the frontend OpenAPI
artifact, `scripts/compare_python_inventory.py`, specs 019 and 020 beyond headings, and the
Python parity harness.

### Verified directly

1. **Graph compatibility.** The same exported tree (`3fcdb07` subset: `ingestion_service`,
   `shared`, `rag_orchestrator`, `vector_store_service`, `scripts`, 398 `.py` files) was built with
   baseline `c296ad9` code and candidate `3fcdb07` code (`RepoGraphBuilder.build()`).
   Entities (selected fields plus text hash) and relationships are **identical**:
   9,846 entities and 22,465 relationships in both. The candidate additionally produced
   3,710 occurrences in 415 files. This was an in-memory build, not a database ingest.
2. **Coverage histogram on that tree:** 362 files `partial | AST equivalence unverified`,
   35 `verified_empty | Only trivia in module`, 8 `partial | Anonymous callbacks omitted`,
   5 `partial | Syntactic inventory; macros are not expanded`, 4 `partial | Local and
   anonymous types are outside extraction scope`, 1 `partial | Parser recovered from errors`.
3. **Occurrences by language:** `.py` 3,647, `.rs` 34, `.java` 16, `.ts` 12, `.js` 1. The
   largest file has 45. Only 9 occurrences (all TypeScript) have an unknown location.
   **The corpus is about 98% Python**, so it says little about the other four languages.
4. **P1 (parse once):** the new endpoint reads persisted blocks; no request-time
   parsing is introduced.
5. **Bounded work:** a page reads at most 2 blocks; the payload-size sum is checked
   against `MAX_SCAN` (1 MiB) *before* the JSONB payload is selected; a page costs 4
   queries (`MAX_QUERIES` is 32); tests assert the query count and that a late page
   reads one block.
6. **Lifecycle tests that exist and pass in CI:** 0/1/64/65 occurrence handling (65 in the
   persistence test), owner-order validation with rollback, stale-cursor rejection
   (400 for a cursor on another path, 409 after a new generation), an in-flight reader
   keeping the old generation while a replacement publishes (`completed` and `failed`
   terminal states), a 640 to 512 occurrence shrink leaving exactly 8 blocks, oversized
   entries rejected with 413, and a Java worker lifecycle (unchanged, shrink, rename,
   delete) plus a five-language readback through the real worker.

### Confirmed defect

**D1. TypeScript `abstract class` and overload signatures are dropped, and the members
of an abstract class receive no owner.**
Probe (`probe_extractors.py`, `probe_nodes.py`): tree-sitter parses `abstract class Ab {...}`
as `abstract_class_declaration`, which `symbols_ts.scm` and `_classify` do not capture.
`function_signature` (function overloads) and class `method_signature` (class overloads)
are not captured either. Result: `Ab` is absent and its concrete method is emitted as
top-level `overload` (no owner, no `Ab.` prefix). This is inherited from the existing
graph extraction (the graph uses the same classifier) but the inventory now surfaces it,
and its stated scope ("Named classes, functions, methods ...") over-claims. Severity:
moderate; the frozen TypeScript fixture does not exercise it. Not fixed.

### Architectural and contract concerns

- **C1. Coverage conflates three different things** (owner asked this be recorded):
  *extraction completeness* (what the producer's scope omits), *source fidelity*
  (`verified_span`, checked against retained source) and *product equivalence* (whether
  the ingestion inventory matches the request-time Python inventory, a WP4 release
  gate). Both Python extractors set `partial` for every non-empty file with the reason
  "Product equivalence unverified" (AST path, `python_extractor.py:134`) or "AST
  equivalence unverified" (tree-sitter path, `treesitter/python.py:266`). Consequences:
  a Python file can never read as complete; the customer-visible reason is an internal
  gate note and differs by parser path for the same file; a module with only a
  docstring or imports reads `partial` with zero declarations (`verified_empty` is only
  for comment-only or empty modules). The Java/Rust/TypeScript reasons are genuine scope
  statements but are also fixed strings applied to every non-empty file. Do not change
  semantics until the owner decides.
- **C2. Skipped files are invisible.** `repo_graph_builder.py` (`except Exception: continue`
  around extraction) drops a file whose extractor raises. Java, TypeScript and Rust raise
  `ValueError("tree-sitter parse errors ...")` on any syntax error, so such a file gets no
  module node and no coverage, and navigation answers 404 `FILE_NOT_FOUND`, identical to a
  file that does not exist. P3 lists "skipped files" as a distinct state. Tree-sitter
  Python recovers instead (`partial | Parser recovered from errors`), so languages
  differ. Pre-existing behaviour, newly visible through the product contract.
- **C3. `unavailable` has two causes.** A legacy generation ("Inventory unavailable for
  this generation") and a non-source node such as Markdown ("Unsupported language") share the
  `unavailable` status and differ only in free-text `reason`; the orchestrator maps both
  to envelope coverage `unknown`. A client cannot branch on it. Spec 018 requirement 3
  asks that these be distinguishable. **Correction (see section 8):** a file with no
  extractor at all (for example `.go`) never gets a node, so it returns 404, not
  "Unsupported language"; that branch is reachable only for non-source nodes.
- **C4. Python has two inventories with different completeness claims** until WP4:
  locate returns the verified request-time inventory, the new endpoint returns `partial`.
  Equivalence was shown on 489/489 parseable files (3,999 function rows) but tree-sitter
  recovers declarations from malformed source that the reference rejects.
- **C5. A failed re-ingest hides the previous generation's inventory** (404, test
  parameter `failed`). This is inherited issue #286, not new.
- **C6. Block regeneration on every ingest.** `_replace_occurrences` deletes and
  re-inserts every block for the repository on every ingest, including an unchanged one.
  The WAL and dead-tuple cost of "unchanged" is therefore about the same as "full" for
  these tables. Expected, allowed by the roadmap, and the thing #471 should quantify.

### Known limitations (documented behaviour or accepted scope)

Unknown location when a declaration shares a line with preceding code (#417); TypeScript
namespace members lose their owner; object-literal methods in JS/TS appear as owner-less
`METHOD`; anonymous callbacks are omitted ("Anonymous callbacks omitted"; members of
callbacks show no owner); Java enum-constant-body methods are attributed to the enum
(inconsistent with "anonymous types out of scope"); Rust macro-generated items are
omitted; Java anonymous and local types omitted; no write-side cap per file or per entry
(one entry over 1 MiB persists but makes that file's pages permanently 413).

### Unverified assumptions

- No test found for repository deletion removing `declaration_blocks` (relies on the FK
  cascade) and none for `verified_empty` end to end through PostgreSQL and the API (only
  extractor unit tests and a mocked orchestrator mapping test).
- The integrated stack has never run CI together (siblings #475/#476).
- Memory growth of `RepoGraph.occurrences` on very large repositories is not covered by
  the `bounded-memory` job; the #160 bounded-memory priority applies.
- `ready_generation` runs `SELECT DISTINCT ingestion_id ... WHERE repo_id = ? LIMIT 2`
  over a repository's nodes on every page; its cost on large repositories is unmeasured.
- The graph-compatibility result is in memory only; edge sets, document UUIDs, vector
  reuse and citation provenance through the database are covered by existing incremental
  tests but were not diffed against a baseline by me.
- The failure-after-graph-transaction-before-readiness case is covered by the
  `failed` terminal-status variant of the concurrent-replacement test via a `publish()`
  helper, not by crashing the real worker mid-ingest.

### Optional improvements (should not block release)

A write-side per-file occurrence and byte cap with an explicit coverage state; a
machine-readable `unavailable` subtype; a distinct "extraction failed" state for skipped
files; a `verified_empty` end-to-end test; a repository-delete orphan-block test; removing
the branch-specific CI smoke step in #476 (`if: github.head_ref == 'diagnostic/471-occurrence-costs'`)
before merge; a reusable-blocks optimisation only if #471 shows the regeneration cost is
unacceptable.

## 5. Benchmark plan for #471 (nothing has been run)

Candidate revision `3fcdb07` is deliberate and sound: after it, the stack head differs
only in CI workflow, two scripts and docs (verified: no change under `ingestion_service/src`,
`shared` or `migrations`). The #475 head additionally changes the API layer
(`source_navigation.py`, `product_routes.py`, `source_routes.py`,
`shared/declaration_navigation.py`), which matters for query cost but not ingestion cost.
Baseline is `c296ad9` (parent of the foundation). The runner is
`scripts/measure_occurrence_ingestion.py`; it is **Linux-only** (`ru_maxrss`) and accepts only
databases named `occurrence_baseline_test` / `occurrence_candidate_test` on loopback.

Before representative benchmarking: run a **one-file dry run on each of baseline and
candidate** (owner requirement). All four harness helpers the runner imports exist at
`c296ad9` (verified by grep).

Methodology points to settle:
- **WAL requires a dedicated Postgres instance**, not only a dedicated database, or other
  clients' WAL pollutes `pg_current_wal_insert_lsn()` deltas.
- Foundry source is about 98% Python. Decide whether to add a second pinned corpus with a
  real TypeScript/Java/Rust mix, or accept Foundry-only for the release decision.
- The runner measures worker RSS only; sample database and vector-service memory
  separately if they matter for the deployment ceiling.
- The late-page EXPLAIN, vacuum-after-churn and bounded-read measurements are **not** in
  the runner and need separate procedures.

### Proposed operational tolerances, first draft (status: SUPERSEDED by section 8.7)

This first draft is kept for traceability. Section 8.7 revises it after the owner's review
(wall-time AND-combination, real payload size). The owner has not approved either version. Grounding: the layout benchmark measured **40.8 bytes
per occurrence** stored and about **20 B of WAL per occurrence** for load (and 18 B per
occurrence for the 10,000-entry file replacement); the graph already rewrites 22,465
relationship rows each ingest against 3,710 occurrences. Rule: at least 5 alternating
paired trials, compare medians, report ranges, retain raw per-trial data, ignore absolute
deltas below the noise floor (250 ms, 5 MiB, 64 KiB).

| Measure | Proposed tolerance | Justification |
| --- | --- | --- |
| Wall time per stage (full / unchanged / edited), mock embedder | <= +10% and <= +2 s | One extraction pass; the mock embedder removes provider latency so the relative overhead is overstated, i.e. conservative |
| Peak worker RSS | <= +5% and <= +50 MiB; also report KiB per occurrence | Small frozen dataclasses; bounded memory is a red priority (#160) |
| Occurrence storage | <= 100 B per live occurrence; <= 5% of the repository's relation growth | 2.5x the measured 40.8 B to allow longer real names |
| Storage after 20 add/remove edits and ordinary vacuum | <= 1.5x a fresh load | Bounds bloat from delete-and-reinsert |
| WAL per full, unchanged and edited ingest | <= 150 B per occurrence and <= +5% of total | About 7x the measured ~20 B |
| Page read on the densest file | <= 4 queries, <= 2 blocks, <= 1 MiB scanned; warm p95 <= 50 ms; late page <= 2x first page; EXPLAIN of `ready_generation` recorded | Matches existing test assertions; tests the inherited DISTINCT scan |
| Equivalence | Canonical IDs, edges, embedded-artifact counts and vector reuse identical to baseline; unchanged ingest embeds 0 artifacts in both | Already true in memory; repeat through the database |

A failed tolerance is an owner decision, not an automatic release block. Record the agreed
figures in #471 before any measured run.

## 6. Next steps (in order; each needs explicit owner authorization where noted)

1. Owner discussion: settle section 5 tolerances and the second-corpus question; record in #471.
2. Linux Claude: environment verification, then the one-file baseline and candidate dry
   runs; then the representative paired runs (full, unchanged, edited, bounded reads).
3. Write up results against the agreed tolerances (`DOCS/test_results/`), comment on #471.
4. Run the integrated stack once (merge #475 and #476 into one candidate and run CI).
5. Merge in order only on green current heads and with owner authorization: #469, then
   retarget and merge #470, #473, then #475 and #476. Retarget each after its base merges.
6. Deploy (owner) and verify multilingual navigation over HTTP (read-only).
7. Update `DOCS/status.md`, reconcile #464, #468, #471, #472 (check merged PRs, because
   "Tracked by" wording has left issues open before), and decide the follow-ups C1-C3 and
   D1 as separate issues.
8. Python request-time inventory retirement (WP4) stays independent and deferred.

## 7. Reproducing the review evidence

Scripts are in [`DOCS/test_results/data/phase6-review-2026-12-03/`](/DOCS/test_results/data/phase6-review-2026-12-03/).
They are read-only diagnostics, not product code, and were written for a Windows host with
the root `.venv`.

- `probe_extractors.py <repo-root>`: edge-case sources through the Java, TypeScript/JavaScript,
  Rust and Python (tree-sitter and AST) extractors; prints each occurrence, owner and span.
  Source of the D1, C1 and limitation observations.
- `probe_nodes.py <repo-root>`: dumps the tree-sitter node types for an abstract class and
  function overloads (D1).
- `probe_ts_owners.py <repo-root>`: TypeScript constructs (abstract class, class expression,
  namespace, object literal, overloads, callbacks) with occurrence names beside graph symbol
  paths (section 8.1).
- `probe_sizes.py <code-tree> <corpus>`: real payload bytes per occurrence, longest name and
  largest block (section 8.5).
- `graph_dump.py <code-tree> <corpus> <out.json>` and `spans.py <code-tree> <corpus>`:
  graph comparison and unknown-span counts. To reproduce the baseline-versus-candidate graph
  comparison: `git archive c296ad9 ingestion_service shared | tar -x -C base`,
  the same for `3fcdb07` into `cand`, export the corpus the same way, then from inside
  each tree's `ingestion_service` directory run `graph_dump.py` with
  `DATABASE_URL=postgresql://u:p@127.0.0.1:1/none` set (a dummy; nothing connects) and
  `PYTHONDONTWRITEBYTECODE=1`, and compare the two JSON files.

Pitfall seen: running `cd` inside a shell call can leave the session in a subdirectory;
use absolute paths.

## 8. Classification assessment and revised protocol (owner request, later 2026-12-03)

The owner reviewed section 4, did **not** authorize the benchmark or any merge, and asked for
the smallest corrective option for five findings, a reconciliation of the test gaps against
WP1b, and a revised measurement protocol. Nothing below is implemented or approved. The
owner's guiding distinction: *incorrect answers* undermine trust; *incomplete but honestly
qualified answers* are acceptable; *missing future capabilities* need not block release.
No broad extractor rewrite or ingestion redesign is in scope.

### 8.1 TypeScript ownership and omissions

**Evidence** (`probe_ts_owners.py`; occurrence names and graph symbol paths are identical in
every case, so the ownership error originates in the graph's `symbol_path`, not in the
occurrence layer):

| Construct | Occurrence emitted | Verdict |
| --- | --- | --- |
| `abstract class Ab { concrete() {} }` | `concrete`, owner None; `Ab` absent | **Incorrect** (named owner lost) |
| `const K = class { m() {} }` | `m`, owner None | **Incorrect** |
| `export default class { m() {} }` | `m`, owner None | Incorrect-ish (owner has no name to carry) |
| `namespace N { export function nf() {} }` | `nf`, owner None (`N` absent; `N.NC.z` loses `N`) | **Incorrect** |
| `const o = { m() {} }` | `m` as owner-less METHOD | **Incorrect** |
| `abstract am(): void;` | nothing | Omission |
| function overload signatures, class overload signatures | nothing (only the implementation) | Omission |
| `declare module 'x' { ... }` | nothing | Omission |
| callbacks, IIFEs (`forEach(() => { function cb() {} })`) | `cb`, owner None | Accurate under "nearest named captured declaration" (no name is lost); documented as "Anonymous callbacks omitted" |

Rule that separates the cases: **harm occurs when a *named* container is not captured and its
members are emitted as if top level.** Anonymous containers lose no name.
Same family in Java: enum-constant-body methods are attributed to the enum (`A.E.f`) and the
constant's name is lost. Python and Rust walk all scopes and are not affected.

- *Violates an approved contract?* Not a literal acceptance criterion (the frozen TypeScript
  fixture passes). It violates P5 (lexical ownership must survive) and P3 (the scope string
  "Named classes, functions, methods..." over-claims). Treat as a correctness defect.
- *Smallest correction, occurrence layer only (graph untouched):*
  **A (needed to stop incorrect answers, a few lines):** in the TS/JS extractor, suppress an
  occurrence that has a named, uncaptured container ancestor (`abstract_class_declaration`,
  class expression, `internal_module`/namespace, object literal) and say so in the coverage
  reason and scope ("members of abstract classes, class expressions, namespaces and object
  literals are omitted; overload signatures are not captured"). Java: treat an enum-constant
  body as a body marker (one condition in `_is_locally_nested`).
  **B (optional coverage, about 20-30 lines plus a `.scm` line and tests):** capture
  `abstract_class_declaration` (CLASS), `abstract_method_signature` (METHOD), class
  `method_signature` and `function_signature` overloads (METHOD/FUNCTION) as occurrences,
  using an occurrence-specific owner lookup that includes abstract classes. Occurrence names
  would then be `Ab.concrete` while the graph path stays `concrete`; the divergence is the
  point of the ADR-030 amendment (occurrences carry no graph authority) and must be documented.
- *Effect on graph semantics:* none for A or B. **Do not** add abstract classes to the graph
  classifier here: the canonical ID is `file#symbol_path` (ADR-031), so doing so changes the ID
  of every abstract-class member.
- *Issue / decision:* one Phase 6 follow-up issue under #472 for A (and B if the owner wants it).
  The graph-level ownership defect (wrong `symbol_path` for abstract-class members) needs a
  **separate** issue and an ADR-031 decision; not Phase 6.

### 8.2 Python coverage semantics

- *Contract:* the roadmap (WP1a) asks for "the reason for partial or unavailable results", and
  spec 018 requirement 3 says parser recovery must not imply completeness. The current reason
  ("Product equivalence unverified" on the AST path, "AST equivalence unverified" on the
  tree-sitter path) is a release-gate note, not an extraction reason. **No test asserts the
  string** (`git grep` finds it only in the two extractors), and the frontend fixture uses
  different text.
- *Mapping of the three dimensions:* **completeness** = `status` + `scope` + `reason`;
  **fidelity** = per-occurrence `verified_span` (null means location unknown); **product
  equivalence** = not part of the per-file contract; it belongs to the WP4 gate (the
  [equivalence report](/DOCS/test_results/2026-12-03-python-inventory-equivalence.md) and #471/WP4).
- *Smallest correction:* replace both literals with one shared, truthful reason, for example
  "Static class and function statements only; definitions created at run time are not
  represented", and keep `status = partial`. Do **not** introduce a verified-complete state:
  P3 forbids completeness claims without an independent denominator. Optional and separate:
  `verified_empty` is narrower than true emptiness (a module with only a docstring or imports
  reads `partial` with zero declarations).
- *Graph effect:* none. Nothing is deployed, so no stored coverage JSON needs migration.
- *Issue / decision:* fold into the #472 follow-up; owner approves the wording; no ADR.

### 8.3 Skipped files and unsupported files read as nonexistent

**Verified** (reading `repo_graph_builder.py`, `source_navigation.py`; no database run):
document nodes exist only for files whose suffix has an extractor *and* whose extraction
succeeded (`_walk_repo` filters by `EXTRACTORS`; extraction exceptions are swallowed).
Locate, read and declarations are all node-based. So three of the owner's states collapse into
`404 FILE_NOT_FOUND` ("File not found in generation"): nonexistent, unsupported suffix
(`.go`, `.vue`, `.kt`) and extraction failed (Java, TypeScript and Rust raise on any syntax
error; Python tree-sitter recovers). The structural inventory is services and directories
(ORIENT), not files. This is pre-existing for the whole navigation family, and the message
says "in generation", i.e. not indexed, so no approved contract is violated; but the roadmap's
WP3 criterion that "unsupported language" be distinguishable is not met for genuinely
unsupported files.

- *Smallest correction (no ingestion change):* state in the API documentation and error
  `details` that 404 means "not indexed in this generation (absent, unsupported or failed
  extraction)". Honest, and adds no new facts.
- *Real distinction* needs ingestion to persist a per-generation record of skipped files with a
  reason code. That is the file-level sibling of **#309** (skipped directories), must obey the
  ADR-030 "no new per-artifact tables" rule, needs bounded size (counts by suffix plus a capped
  list of failed paths) and an HTTP surface. **That is a lifecycle change plus an architectural
  decision, not a contract tweak.** Creating nodes for failed files is rejected: it changes
  graph semantics.
- *Recommendation:* ship with the wording correction; open a separate issue (extend #309 or a
  sibling) for the record; do not redesign ingestion for this release. Making Java/TypeScript/Rust
  recover from syntax errors like Python is a separate, larger extractor change.

### 8.4 Legacy versus unsupported, programmatically

The `coverage` enum has three values (`partial`, `verified_empty`, `unavailable`). The reader
returns `unavailable` for a source node without a profile (legacy/not inventoried) and for a
non-source node (Markdown); only free-text `reason` differs; the orchestrator maps both to
envelope `unknown`. Spec 018 requirement 3 (distinguishable) is met only in prose.
- *Smallest correction:* add an optional nullable `reason_code` (for example
  `legacy_generation`, `unsupported_input`) populated for `unavailable`. Additive, so it stays
  safe after release and extends cleanly if 8.3's record later adds `extraction_failed` or
  `unsupported_suffix`. A new `coverage` enum member would break exhaustive switches in the
  generated TypeScript union; that is cheap only **before** the product API ships (it is still
  0.5.0 and undeployed).
- *Touches:* `shared/declaration_navigation.py`, the ingestion reader, the orchestrator
  passthrough, the OpenAPI/`schema.d.ts`/fixtures (the frontend-contract CI drift check) and
  tests. No graph effect. Lives on the #475 branch; needs the owner's decision on the field
  shape. A test for the unsupported branch does not exist today.

### 8.5 Oversized persisted occurrences

**Measured** on the Foundry tree (`probe_sizes.py`): 3,710 occurrences, 232,431 JSON bytes
(**62.6 B per occurrence**), longest qualified name **110 characters**, largest block
**3,160 B** against the 1,048,576 B scan limit (about 330x headroom) and the 262,144 B
response limit. Overflow needs an average name of about 8 KiB across a 64-entry block, or one
name over 1 MiB: generated or adversarial source only.
Today the file persists and any page touching that block returns 413 (`SCAN_LIMIT_EXCEEDED`
or `RESPONSE_TOO_LARGE`) for that generation; pages that do not touch it still work, and the
response-limit case can be avoided with a smaller `limit` while the scan-limit case cannot.
Spec 018 requirement 5 ("bounded explicit outcome") **is satisfied** and tested.
- *Smallest correction:* none for release; document the behaviour. Optional hardening: reject
  at write time and store an explicit state (`unavailable`, reason code `size_limit`) rather
  than a persistent 413. Needs the owner's size policy and the 8.4 `reason_code` decision.
  Track as an issue; no graph effect.

### 8.6 Reconciliation with WP1b / WP1a / WP3 acceptance criteria

| Criterion (from the roadmap) | Status | Evidence or gap |
| --- | --- | --- |
| Normal ingestion and read paths on isolated PostgreSQL | Partial | Java lifecycle and five-language readback go through the real worker; most other lifecycle tests use the `publish()` helper |
| Full, unchanged, changed ingest compared | Partial | Java test covers unchanged and changed; baseline comparison is #471 |
| Shrink ten blocks to eight | Covered via helper | 640 to 512 occurrences leaves exactly 8 blocks; not through the worker |
| Rename and delete files | Covered | Java worker lifecycle |
| **Delete a repository** | **Gap** | No test; relies on `ON DELETE CASCADE` |
| Identical paths in two repositories | Covered via helper | `repos` fixture with an independent repository |
| Failure inside the graph transaction | Covered | owner-order `ValueError` rolls back (atomic persistence test) |
| **Failure after the graph transaction, before readiness** | **Partial** | simulated by the `failed` status in `publish()`; no real-worker crash |
| Race readers with competing ingests | Covered via helper | in-flight reader keeps the old generation; stale cursor 409/404 |
| No cross-repo or orphan blocks | Partial | cross-repo covered; orphan after repo delete is the gap above |
| Canonical IDs, UUIDs, edges, embedding reuse, citations vs a baseline | Partial | UUID stability and no re-embed asserted; graph identical in memory only; **no database-level baseline diff** |
| Agree tolerances before measuring | Open | this section |
| **Verified-empty survives persistence and API** | **Gap** | extractor unit test and a mocked orchestrator test only |
| **Unsupported-language result** (WP3) | **Gap** | branch exists, no test; unsupported files 404 (8.3) |
| 0/1/64/65 occurrences, duplicates, cross-block owners, missing range | Covered | persistence and Java tests |
| Bounded first and late page, oversized entry, byte and time limits | Covered | 4 queries per page, one block on a late page, 413 cases |
| **Integrated stack CI** | **Gap** | #475 and #476 never ran together |

Proposed verification set (needs authorization): repo-delete orphan test; verified-empty
end to end (DB, endpoint, orchestrator); unsupported-node test; a real-worker failure
injection between graph persistence and readiness (and a competing ingest during it); a
database-level baseline-versus-candidate graph and vector diff inside the benchmark; and a
throwaway **integration branch/PR** merging #475 and #476 onto #473 (pushing it needs
authorization) so CI runs on the combined head before any merge. Fixes to #473 or #475 force
the sibling PR to be rebased and re-run; plan the order accordingly.

### 8.7 Revised measurement protocol (not executed; runner changes need authorization)

**Question:** the *declaration-specific* overhead (candidate minus baseline) of extraction and
persistence under a mock embedder. It is **not** the cost of real production ingestion; do not
quote it as such. If the owner wants the share of production time, add one calibration: either
stage timings from the worker's progress stages, or one real-provider unchanged and edited run.

1. **Corpora.** C1 Foundry at `3fcdb07` (Python-heavy: 3,647 of 3,710 occurrences). C2 a second
   pinned multilingual corpus with real TypeScript, Java and Rust (the KB has no such corpus: the
   pinned ones are Python plus Vue/TypeScript; the owner chooses, e.g. a composite of small pinned
   subtrees, fixed by commit SHA and the runner's corpus digest; downloading sources needs the
   owner's approval). C3 the frozen fixtures for correctness only. Add a **synthetic dense file**
   (about 10,000 occurrences, as in the layout benchmark): Foundry's densest file has only 45, so it
   cannot exercise a late page.
2. **Isolation.** A dedicated Postgres **instance** (container or data directory, same major
   version as the deployed stack, to be verified) on loopback with no other clients; one stage at
   a time, never concurrent. A separate vector-service process per implementation on a non-default
   loopback port, pointing at that instance, with `EMBEDDING_PROVIDER=mock`, `VECTOR_DIMENSION=1024`.
   Checkouts exported outside the main checkout; raw output written to the main checkout's
   `DOCS/test_results/_raw/` and indexed in `raw-index.json`.
3. **Trials.** At least 5 alternating pairs per corpus (ABBA...); a fresh database per trial pair at
   each implementation's migration head; baseline and candidate **one-file dry runs first**;
   stages full, unchanged, then a fixed edit sequence, each in a **fresh process**; `CHECKPOINT`
   before each stage; retain every raw trial; report medians and ranges.
4. **Measures.**
   - *Wall time:* the runner's `elapsed_seconds` around the worker call (extraction, graph
     persistence, mock embedding, vector HTTP writes, readiness).
   - *Peak RSS:* `ru_maxrss` of that stage's own fresh process, so it is **independent per trial
     and per stage**. It includes harness and pytest imports (equal in both arms) and excludes the
     vector service and PostgreSQL; sample those separately if they matter for the ceiling.
   - *Storage:* declaration-specific storage = `pg_total_relation_size` (heap, indexes and TOAST)
     of `ingestion_service.declaration_blocks` **plus** the candidate-minus-baseline difference in
     `document_nodes` (the two new columns), and the all-tables difference as a cross-check; per
     occurrence using the runner's `occurrences`; also dead tuples and size after 20 add/remove edits and
     ordinary vacuum.
   - *WAL:* **incremental** = candidate minus baseline for the same corpus and stage, from both
     the LSN difference and `pg_stat_wal` (`wal_records`, `wal_fpi`, `wal_bytes`); total WAL is
     reported separately. Full-page images dominate small tables, hence the `CHECKPOINT`, the noise
     floor and the dedicated instance (`pg_stat_wal` is cluster-wide).
   - *Bounded reads* (not in the runner): first, middle and late page on the densest real and the
     synthetic file, query count and bytes from `Budget`, at least 200 warm reads for p95, and
     `EXPLAIN (ANALYZE, BUFFERS)` of the block fetch **and** of the `ready_generation` DISTINCT query.
   - *Equivalence:* database-level diff of canonical IDs, surviving document UUIDs, relationship
     sets, vector counts and provenance; the unchanged stage embeds 0 artifacts in both arms.

**Revised tolerances (PROPOSED, NOT AGREED).** Noise floors: 500 ms, 5 MiB, 64 KiB. The
owner's correct point is that combining a percentage and an absolute cap with AND tightens as
repositories grow (a 2 s cap is 0.33% of a ten-minute ingest), so each bound below is the
**larger** of a relative and an absolute allowance. The same flaw affects the first draft's RSS
and WAL rows, so those change too.

| Measure | Tolerance | Justification |
| --- | --- | --- |
| Wall time per stage and corpus | delta <= max(10% of baseline median, 500 ms) | Owner's form; one extraction pass; mock embedder overstates the relative cost |
| Peak worker RSS | delta <= max(5%, 50 MiB), and <= 2 KiB per occurrence | Relative plus floor for small runs, plus a guard that scales with occurrence count; #160 |
| Occurrence storage | <= 150 B per live occurrence (declaration_blocks total plus `document_nodes` delta), and <= 5% of repository relation growth | Real JSON payload is 62.6 B (not the synthetic 40.8 B), so about 2.4x |
| Storage after 20 edits and vacuum | <= 1.5x a fresh load | Accepted by the owner |
| Incremental WAL per full, unchanged or edited ingest | delta <= max(5% of baseline WAL, 64 KiB), and <= 200 B per occurrence for corpora of at least 1,000 occurrences | Whole-repo block rewrite on every ingest; FPI noise dominates tiny corpora |
| Database read work | <= 4 queries, <= 2 blocks, <= 1 MiB scanned | Hard limits for the tested path; owner accepted |
| Warm page p95 | <= 50 ms (provisional) | Owner accepted provisionally |
| Late page | <= max(2x first page, first page + 2 ms) | Owner accepted with a noise allowance |
| Graph, UUID, edge and embedding equivalence | identical | Mandatory |

A failed tolerance is an owner decision, not an automatic block. Record agreed figures in #471
**before** any measured run.

### 8.8 Classification summary and decisions the owner still owes

Owner's proposed dispositions are accepted as the working basis except where noted.

| Finding | Recommended disposition |
| --- | --- |
| TS incorrect ownership | **Release blocker**: correction A (omit uncaptured named-container members, honest scope). B optional |
| TS overloads / abstract members omitted | Not a blocker once the scope text is honest; capture is optional (B) |
| Python coverage reason | **Release blocker**, two-line wording fix, no new states |
| Skipped files read as nonexistent | **Not a blocker** with the wording correction; real record is a separate lifecycle issue (with #309) |
| `unavailable` ambiguity | **Narrow fix before the API ships**: `reason_code` |
| Oversized entries | Not a blocker; document; optional write-side hardening |
| Failed re-ingest hides inventory | Inherited (#286); matches the existing generation contract (404 `GENERATION_UNAVAILABLE`) |
| Verification gaps in 8.6 | **Mandatory**, per WP1b |
| Block rewrite on every ingest | Measure first (#471) |
| Integrated stack | **Mandatory** before release |
| Rust macros, namespaces, anonymous | Document; defer |

Decisions needed: (1) TypeScript A only, or A plus B; (2) Python reason wording; (3) skipped
files: wording-only now plus a separate issue, or a bigger change; (4) `reason_code` versus a new
status value and its codes; (5) second corpus choice and permission to fetch it; (6) permission to
extend the runner (stage timings, `pg_stat_wal`, DB-level graph diff) and to push an integration
branch.

## 9. Owner decisions (2026-12-03) and implementation tracking

The owner answered the six decisions in 8.8. Implementation is authorised; the representative
Linux benchmark is not (results are reviewed first).

| # | Decision | Where it lands |
| --- | --- | --- |
| 1 | TypeScript **A + B**: omit uncaptured named-container members, and capture abstract classes, abstract methods and overload signatures as occurrence-only entries. Preserve graph semantics and canonical identities. | #477 (new), on the #473 branch |
| 2 | Python stays `partial`. Reason text: "Completeness within the declared extraction scope has not been independently established." Keep specific parser-recovery reasons. Product equivalence stays a WP4 concern. | #472 (#473 branch) |
| 3 | Skipped files: wording correction now (404 means "not indexed in this generation"). The per-generation file-coverage record is tracked separately, related to #309. | wording in #474 (#475 branch); record in #478 (new) |
| 4 | Add a nullable `reason_code`. Prefer `inventory_not_available` over `legacy_generation` unless a legacy generation can be positively established. | #474 (#475 branch) |
| 5 | Second corpus: a pinned composite of representative TypeScript, Java and Rust repositories, with revisions, licences and selection rationale recorded. Claude selects and fetches. | #471 |
| 6 | Runner extension, the outstanding acceptance tests, and an integration branch (push allowed). | #471 (#476 branch) |

Tolerances: section 8.7 stands with three adjustments. (a) 2 KiB per occurrence of peak memory
is a **diagnostic** metric, not a hard limit. (b) Normalised storage and WAL figures must be read
with PostgreSQL allocation overhead (page and TOAST granularity, full-page images after a
checkpoint) accounted for. (c) UUID stability is judged **within incremental ingestion** (same
database, unchanged files keep their UUIDs); UUID **equality across independently created
databases** is a separate check and must not be assumed.

## 10. Implementation results (2026-12-03/04)

Done after the owner's decisions in section 9. Nothing is merged or deployed; the representative
benchmark has not been run. All commits are local except the integration branch.

**Issues filed:** #477 (TypeScript/Java ownership and abstract/overload capture, under #472) and
#478 (per-generation record of skipped and unsupported files, related to #309).

**Where each change sits**

| Change | Commit | Belongs on |
| --- | --- | --- |
| TypeScript A+B, Java enum-constant bodies, Python reason (#477, #472) | `474e302` | #473 branch `019-multilingual-declaration-extraction` |
| `reason_code`, 404 wording, OpenAPI, fixtures (#474) | `86c4cb4` (+ merge of 019) | #475 branch `020-file-declaration-navigation` |
| Runner extension, reads measurement, comparison tool, C2 corpus, acceptance tests, acceptance doc (#471) | `integration/phase6-occurrences` | #476 branch `diagnostic/471-occurrence-costs` (the three new DB tests also relate to #470/#471) |

None of the three PR branches has been pushed. Only `integration/phase6-occurrences` (draft PR #479,
not for merge) is on GitHub. Its CI is green on every required job, which is the first run of the
combined stack, including the extended runner and reads smoke on a one-file corpus.

**Decisions as implemented**
- TypeScript: members of class expressions, namespaces, `declare module`, enums and named object
  literals are omitted (an object literal passed as an argument is not a named container). Abstract
  classes, abstract methods, and function and method overload signatures are occurrence-only entries.
  Graph classifier untouched. Consequence: occurrence names for members of an abstract class
  (`Ab.concrete`) now differ from their graph symbol path (`concrete`), because the graph has no node
  for abstract classes; that graph defect stays a separate ADR-031 question.
- Java: members of enum-constant bodies are omitted from occurrences; the graph still groups them.
- Python: one shared reason, `COMPLETENESS_NOT_ESTABLISHED`; `Parser recovered from errors` kept.
- `reason_code`: optional nullable string on the declaration page (default null so an orchestrator
  reading an older ingestion response still validates). Codes: `inventory_not_available`,
  `unsupported_language`. No `legacy_generation`, because a legacy generation cannot be positively
  established. The set is open; clients treat unknown codes as opaque. API version stays 0.5.0
  (unreleased since 0.4.0).
- 404 wording: "File is not indexed in this generation (not present, unsupported file type, or not
  extractable)", shared by the read and declaration endpoints.

**Graph invariance on real code (evidence, not only unit fixtures).**
`DOCS/test_results/data/phase6-review-2026-12-03/graph_equiv.py` digests symbols, imports and calls per
file (order-insensitive, because calls that start at the same byte come out in a nondeterministic
order in the existing extractor). Over the 1,042 TypeScript, Java and Rust files of the C2 corpus, at
`bfbe991` against `474e302`: **0 files differ** (two runs of the old code also differ in 0 files).
Occurrences changed in 34 files: 11,398 to 11,340 (net -58, -0.5%): TypeScript -31, Java -27. The
largest drops are namespace members (`standard-schema.ts` -13, `util.ts` -10) and Java enum-constant
bodies (`FieldNamingPolicy.java` -7); `types.ts` +26 is overload and abstract capture. Open question
for the owner: namespaces such as `StandardSchemaV1` hold many real interfaces; capturing a namespace
as an occurrence container (a new kind) would restore them, but that is beyond A+B.

**Acceptance tests added (WP1b gaps)**: repository deletion leaves no orphan block and spares a sibling
repository; verified-empty survives the database and the HTTP API and differs from unavailable;
unsupported-type and missing-file outcomes; the real worker failing after the graph commit leaves both
generations unservable (`GENERATION_UNAVAILABLE`) and a recovery run serves the current inventory with
no orphan blocks. Still open from 8.6: a competing ingest during that failure, and the database-level
baseline-versus-candidate diff, which now exists as the runner's `identity` digests but has not been
run on two real implementations.

**Tooling for the benchmark** (all in `scripts/`; unit-tested pieces in `tests/`):
`measure_occurrence_ingestion.py` (CHECKPOINT, phase timings, `pg_stat_wal` with full-page images,
live payload and allocation breakdown, dead tuples, identity digests, UUID survival via
`--identity-state`, `--vacuum`, cluster facts); `measure_occurrence_reads.py` (first, middle and last
page, warm p95, EXPLAIN ANALYZE BUFFERS); `build_occurrence_corpus.py` (C1 Foundry, C2, dense);
`compare_occurrence_runs.py` and `occurrence_cost_lib.py` (the agreed tolerances as code);
`DOCS/evaluations/declaration-survival/corpus-c2.json`. The C2 composite is zod, gson and tracing
(MIT, Apache-2.0, MIT), pinned by commit, 1,046 source files; its export digest was observed on
Windows with `core.autocrlf=false` and the Linux host must reproduce it.

**Not done at the time of writing (superseded by section 11):** a multi-trial driver that creates databases and vector services (the runbook in the
acceptance document describes the sequence; the Linux side runs it); the churn edit sequence beyond
the runner's `--vacuum` flag; the competing-ingest test; any representative run.

## 11. Owner decisions of 2026-12-04 and the Linux handoff

**Decisions.** (1) Namespace capture is deferred and tracked as #480 (net -58 occurrences on C2 is
the measured cost). (2) The occurrence-versus-graph divergence for abstract-class members
(`Ab.concrete` against graph path `concrete`) is accepted; the graph ownership defect is tracked as
#481 and needs an ADR-031 decision. (3) PR branches may be pushed and the remaining work ported to
#476. (4) A documentation PR is approved. (5) The C2 corpus selection is accepted.

**Done.** #473 and #475 are pushed. #476 now sits on #475 instead of #473, because the bounded-read
measurement uses the navigation reader and the acceptance tests exercise the API, so the cost
tooling has to be stacked on the API branch. It carries the runner, the comparison tool, the C2
corpus builder, the acceptance tests, the agreed tolerances and the runbook. Integration PR #479
merges the same content for the combined CI run.

**Competing-ingest test.** `test_competing_ingest_and_delete_are_refused_while_a_failing_attempt_owns_the_repository`
holds ownership as the HTTP path does, makes the worker fail after the graph commit, and from inside
that window checks that a competing ingest is refused with `AdmissionBusy`, a competing delete with
`RepositoryBusy`, neither leaves rows behind, both generations stay `GENERATION_UNAVAILABLE`, and a
recovery run is admitted once ownership is released and serves the current inventory.

**Driver decision.** A multi-trial driver is worth having: the schedule is 33 database lifecycles
with a vector service, alternating order and a fixed edit sequence, which is error-prone by hand
and where a slip silently invalidates a trial. `scripts/run_occurrence_acceptance.py` only
sequences the measurement scripts and decides nothing; without `--execute` it prints the plan and
touches nothing (plan and run share one control flow, so the plan is what will run). It checks
that the edit added exactly one occurrence and stops otherwise. It is unit-tested for schedule,
edit and safety properties, but its first real execution is the authorised run.

**Handoff.** The preconditions, the run, the comparison, the stop conditions and the known limits
are in [operational-acceptance.md](/DOCS/evaluations/declaration-survival/operational-acceptance.md).
The representative benchmark is not authorised until the owner has reviewed that handoff.

## 12. Methodology review decisions of 2026-12-04 and the pinned handoff

**Decisions.** (1) A noise criterion with bounded repetition and explicit `inconclusive` outcomes:
a measure needs five paired trials and is inconclusive when its paired values straddle the bound
with a spread larger than the bound; up to ten trials per corpus, after which it stays
inconclusive for the owner. One clarification was added and is open to rejection: values all on one
side of the bound are decided however wide their spread. (2) The churn criterion is
`declaration_blocks` alone (heap, indexes and TOAST), at most 1.5x its own fresh size, taken from
the churn lifecycle's own fresh load. (3) The runbook's description of incremental regeneration was
wrong and has been corrected.

**Correction.** The first handoff draft said an edit rewrites only the changed file's blocks and that
an unchanged ingest costs nothing for untouched files. The implementation does the opposite, as
finding C6 of this note already recorded: `_replace_occurrences` deletes and re-inserts every block
of the repository on every ingest. The runbook now says so. Consequences: `unchanged` and `edited`
WAL are the cost of rewriting the whole inventory and are normalised by all occurrences (an earlier
remark that this was lenient is withdrawn); churn accumulates dead space on every corpus; and per-file
replacement is the remedy to consider only if the WAL tolerance fails (not implemented, a new issue
and an owner decision).

**Pin.** Candidate `bf03b6b3761ed190b411f509c3141126cd2e0f8e` (PR #476, all five jobs green); the
head of the #476 branch is a later commit that changes only the runbook. Baseline `c296ad9`.
Linux preparation, the pre-flight and the run are separate steps and are not authorised.


## 13. Linux pre-flight defects, the corrected pin and the declaration API assessment (2026-12-04)

**Pre-flight result (reported by the Linux session).** The Python pre-flight completed in 30
seconds with equivalence and UUID stability passing. C1 and C2 built, and the C2 digest matches the
Windows manifest. Two driver defects blocked the rest.

**Defect 1: the Java edit added two occurrences.** The Java snippet declared a class and a method.
The driver requires the edited stage to hold exactly one more occurrence than the full stage, so every
Java trial was rejected: C2 (its edit target is Gson's `RawCollectionsExample.java`) and the dense
corpus (`Dense.java`). Reproduced against the real extractors (Java +2; Python, TypeScript and Rust +1).
The snippet is now one empty class. A regression test in the ingestion suite pins every language's edit
to the extractors, and the fixed edit adds exactly one occurrence to the generated 10,000-declaration
dense file. The test fails on the old snippet. Not run: the real Gson file (only on the Linux host); its
shape is represented by a packaged, imported public class.

**Defect 2: stale-vector cleanup ignored `--vector-url`.** Confirmed in code.
`_background_ingest_repo` builds the post-completion cleanup store from
`settings.VECTOR_STORE_SERVICE_URL` (`codebase_ingest.py`, #166), not from the injected pipeline, so it
used the default `http://vector_store_service:8002`. The runner now sets `VECTOR_STORE_SERVICE_URL`
for every stage process, and the stage worker patches the setting in process and refuses to run unless
it equals `--vector-url` and is loopback. Tests cover both. What the leak could do: send
`delete_by_ingestion_id` for generations read from the benchmark database to whatever host the name
resolved to. Those ids exist only in the benchmark database, so it breached isolation but could not
name a production generation.

**Scope: harness-only trigger, with a latent application seam.** The product path is consistent: the
pipeline and the cleanup both resolve `settings.VECTOR_STORE_SERVICE_URL`, so a deployment cannot
split them. The divergence appears only where something injects a pipeline without setting it, which is
what the harness and the test helpers do. Evidence of how far that reaches:

- Only `test_incremental_equivalence.py` patches the setting (its comment records the same finding).
  `test_incremental_ingest.py`, `test_incremental_deletes.py`, `test_repo_generation_lineage.py` and
  `test_incremental_performance.py` inject a store and do not, so their cleanup goes to the default host
  and, where that name does not resolve, is silently skipped (best effort, non-fatal). They are not
  checking real cleanup, and on a host where the name resolves they would call that service.
- The other scripts that build a store (`benchmark_bounded_ingestion.py`) do not run the background
  ingest, so they are unaffected.
- Separate configuration drift, not a leak: `shared/config/service_urls.py`, which CLAUDE.md names as
  the source of service URLs, is imported by nothing. Each service hardcodes its own Docker hostname
  default, and the same dependency has two names (`VECTOR_STORE_SERVICE_URL` in ingestion,
  `VECTOR_STORE_URL` in the orchestrator and the shared module).

Not changed here: making the cleanup use the pipeline's own store would remove the seam, but it is
ingestion product code in an open stack, so it needs its own issue first. The harness fix does not
depend on it.

**Pin (supersedes section 12).** Candidate `79e27ade5a80012d9bf81956b2cf7e7908311972` (PR #476).
`bf03b6b3761ed190b411f509c3141126cd2e0f8e` must not be used: its Java edit invalidates C2 and dense.
The head of the #476 branch is a later commit that changes only the runbook. Baseline `c296ad9`
unchanged. Linux repeats the Java and Python pre-flights on the new candidate; neither the pre-flight
nor the run has been executed on it.

### Declaration navigation: product API or a separate endpoint (assessment only)

Read at the owner's instruction: `communication-folder/from-lab.md`, SHA-256
`3CCD2A7A554FF12D2B7437D4A79B0D03A1B22086ABB7B5FE4DCB4CB789A55000` as read 2026-12-04, entry of
2026-12-04T09:55. Used for this assessment only; not copied here. The LAB states a requirement and
leaves the route to Foundry.

**Recommendation: external agents consume the existing product API,
`GET /v1/product/repos/{repo_id}/declarations`. A separate repository navigation endpoint is not
justified for per-file declarations.**

1. **The surface already exists and meets the stated requirements.** It is generation-fenced (the
   generation is required), returns `ProductError` with the same closed codes as the product source
   read, carries the evidence envelope, is bounded and paged, and reports `partial`, `verified_empty`
   and `unavailable` with a nullable `reason_code`. It is in the published OpenAPI artifact (product
   API 0.5.0, #474) with contract fixtures.
2. **A parallel endpoint would duplicate that contract.** Two namespaces would carry the same
   generation, error and paging rules, and every later change would be made twice. The legacy
   `/v1/repos/{id}/...` family returns untyped bodies and passes ingestion error bodies through; the
   spec for the product API chose additive product routes precisely so existing callers keep their
   contracts. The candidate correctly added nothing to the legacy family.
3. **The cost to the LAB is an allowlist entry, not a new capability.** Its client permits four GETs
   by pattern (the legacy `orient`, `source/files`, `source/read`, `locate`). Product routes need one
   addition on its side, which is its decision. The generation id the product route requires is
   already in the `files` and `orient` responses.
4. **"Browser-facing" is a description, not a restriction.** The product API's own wording ties it to
   the browser, and the plan marks external exposure pending a review of caller-access enforcement. That
   review concerns exposure through a browser gateway; neither family authenticates callers today, so a
   server-side agent gains nothing from the legacy family. It does argue for one sentence in the
   product API documentation stating that it is the supported typed contract for programmatic consumers.

**What the LAB raised that this does not settle.** Two needs are not per-file declarations, and a new
endpoint is justified only if they cannot be met additively:

- *Which files have an inventory, and why not* (requirement 6). The files listing could carry the
  persisted `occurrence_count` and `occurrence_coverage` per file, additively (product API 0.6.0). That
  answers "indexed, with or without a verified inventory", but not "skipped by an extractor failure":
  such files are absent from the graph altogether (the 404 ambiguity of #478; section 8.3). That needs
  an ingestion-time record of skipped files and is a separate decision.
- *Call count.* A path-scoped read needs one call per file after a listing, against a default budget of
  8 tool calls and a maximum of 30. Folding coverage into the listing removes the need to probe files
  that have none; a repository-wide inventory read would be a new, larger contract and should be
  decided only after the acceptance results show what bounded reads cost.

Neither is started. Both would need an issue with a roadmap phase, and the first a product API version
bump and regenerated contract artifacts. Linux operational acceptance remains the priority.

**Owner decisions (2026-12-04).** (1) The cleanup dependency seam, with its four affected test helpers,
is filed as #483. (2) Service URL configuration drift is filed as #484. Both sit in Phase 6 track O of
the roadmap; neither is to be implemented now. (3) The product declaration API is accepted as the
supported interface for external agents:
[ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md). The decision
was communicated to the LAB through the communication folder as information. The Linux pre-flight
proceeds on candidate `79e27ade5a80012d9bf81956b2cf7e7908311972`.

## 14. Merge readiness, merge order and deployment sequence (2026-12-04)

Owner objective: merge, deploy and use Phase 6. No new performance investigation, no optimisation of
occurrence persistence, no change to acceptance thresholds, no new functionality. Everything below was
checked against git and GitHub on 2026-12-04; nothing was merged, marked ready or deployed.

### 14.1 The stack is the benchmarked candidate

Candidate `79e27ade5a80012d9bf81956b2cf7e7908311972` has the heads of #469, #470, #473 and #475 as
ancestors, and every base in the chain is an ancestor of its child. The head of #476
(`bf3c02c2`) differs from the candidate by one line of
`DOCS/evaluations/declaration-survival/operational-acceptance.md` (the pin); no implementation file
differs. #479 (`integration/phase6-occurrences`) has the same application code as the candidate. It
differs only in the CI `if` that lets it run the smoke test and in lacking the two pre-flight tooling
fixes (the acceptance driver, the stage worker, their tests), so it is not a copy of what was benchmarked.
The stack merges into `main` (`bc1c2d5`) without conflict (checked with `git merge-tree`).

### 14.2 Readiness of the five PRs

| Order | PR | Base | Draft | CI on current head (5 jobs) | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | #469 | `main` | no | pass | One commit on `main`, which it already contains. Governance and ADR-030 amendment. |
| 2 | #470 | #469 branch | yes | pass | Carries the migration and the ORM change. |
| 3 | #473 | #470 branch | yes | pass | Multilingual producers. |
| 4 | #475 | #473 branch | yes | pass | Declaration route (ingestion and product API 0.5.0). |
| 5 | #476 | #475 branch | yes | pass | Benchmark tooling and runbook. Its `ci.yml` step runs only for its own branch name, so after the merge that step is dormant. |

No PR has a review decision. `main` is not protected and GitHub has no required reviews, so the
governance that applies is the CLAUDE.md merge gate (all required jobs green on the current head; a branch
behind `main` is stale) and constitution Principle VII (branch plus PR). There is **no genuine blocker** in
the stack itself.

**Migration.** One new revision, `20261202_occurrence_blocks`, with `down_revision` `20261121_node_source_span`,
which is production's head, so the chain stays linear. No other open PR adds a migration. The upgrade adds two
nullable columns to `document_nodes` (no default, no rewrite) and creates `declaration_blocks`; the downgrade
drops both. It is additive, so existing data is untouched. Existing repositories have no inventory until they are
re-ingested, and the declaration route then answers `unavailable` with a `reason_code`; re-ingestion is a separate
operation and is not part of deployment.

### 14.3 Merge order and retargeting

Use **merge commits**, never squash or rebase: a squash rewrites the commits the next PR is built on and
turns every child into a conflict. The repository allows merge commits and does not delete branches on merge,
so a child PR is not retargeted automatically. Do not delete a base branch before its child is retargeted.

1. Merge #469 into `main` (it is ready, current, and already contains `main`).
2. For each of #470, #473, #475, #476, in that order: retarget to `main`
   (`gh pr edit N --base main`); bring it up to date (`gh pr update-branch N`), because after the previous merge it
   is one merge commit behind `main`, which the merge gate treats as stale; mark it ready (`gh pr ready N`);
   wait until all five jobs pass **on the new head**; then `gh pr merge N --merge`. A retarget alone does not start CI.
3. Leave #479 open and unmerged. Its code is already in the stack, so once #476 merges it is redundant; closing it
   is the owner's decision.

Each step is one CI round (about two minutes). Stop at the first failing job and follow the gate: fix and rerun,
never merge over it. A flaky job needs a rerun and a note, not an exemption; see 14.5.

### 14.4 Related PRs: none is a required dependency

- **#466** (declaration survival diagnostic): not an ancestor of the stack, four files, no overlap with the stack,
  merges into the stack tip cleanly. Independent.
- **#465** and **#482** (docs only): independent of the stack. #482 links to files that exist only once the stack is
  merged, so it should merge after it. #465's last run failed in `test_ann_index_usage.py` (the ANN flake already
  tracked under #176) and has not been rerun.
- The stack's own tests read `DOCS/evaluations/declaration-survival/fixture.json`, which is already on `main`.

### 14.5 Flaky job seen while checking

#482's first run failed `tests/codebase/test_artifact_paging.py::test_hard_kill_after_vector_ack_retains_data_and_recovers`
(`reconcile_ingestions` returned 0, expected 1) on a documentation-only branch. The rerun of the failed job passed,
as did the runs before it. It is a nondeterministic test in the integration job and could interrupt a merge in the
sequence above. No fix is proposed here; if it recurs, rerun and record it.

### 14.6 Deployment sequence (operator-owned) and a correction

`scripts/prod-refresh.sh` **never runs database migrations** (`DOCS/deployment/production-docker-compose.md`), so a
second `--deploy` will not apply the new revision. This matters because the new `DocumentNode` model maps the two
new columns; code deployed before the migration is expected to fail on queries that select them. Because the
migration is additive and nullable, the safe order is to migrate first (the running code ignores the new columns) and
then deploy:

1. Merge the stack (14.3) and record the approved SHA: the head of `main`.
2. Stop the benchmark PostgreSQL container **without removing it or its volume** (`docker stop <name>`; never
   `docker rm -v`, `docker volume rm` or `docker compose down -v`). Keep the raw run records under `DOCS/test_results/_raw/`
   and refresh `DOCS/test_results/raw-index.json` with `scripts/raw_index.py update` and `verify`.
3. Take a fresh backup of the production ingestion database into `dbbackup/`, named for #471 and the pre-migration
   state (custom format, `pg_dump -Fc`), check it with `pg_restore --list`, and record its size and SHA-256.
4. Apply the migration from the approved revision (`alembic upgrade head`, the way `20261121_node_source_span` was
   applied). Check: head is `20261202_occurrence_blocks`; `declaration_blocks` exists and is empty; the two new
   columns are NULL on every row; the `document_nodes` row count is unchanged (242,768 before the first deploy attempt).
5. Deploy the approved SHA with `scripts/prod-refresh.sh --deploy` (owner). Then the read-only checks: `/health` and
   `/version` on the four API services show the approved SHA, and the declaration route on a known file of an
   un-reingested repository answers `unavailable` with a `reason_code`.
6. Re-ingestion of a chosen repository, to see declarations, is a separate decision.

Rollback: a code rollback works against the new schema (additive); restoring the backup is only for a data problem.

### 14.7 Benchmark report: owner decision, report not yet written

**Owner decision (2026-12-04).** Investigation of the storage-churn failure and of the measures that came out
inconclusive is deferred. The acceptance thresholds are unchanged, occurrence persistence is not optimised, no
new investigation starts, and the original verdicts stand as produced by `compare_occurrence_runs.py`; nothing is
re-graded. The statement of what failed comes from the owner. **The run records and the comparison output are on
the Linux host and are not in this checkout, so the per-corpus results, the verdict table and the list of
inconclusive measures have not been written up and no figure is asserted here.** The report is completed when
the comparison output (and the run manifest with both revisions) is available to the author.

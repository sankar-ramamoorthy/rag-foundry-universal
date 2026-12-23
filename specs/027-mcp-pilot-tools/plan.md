# Implementation Plan: Read-only MCP Pilot (MCP-1)

**Branch**: `spec/571-mcp-pilot-tools` | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Tracking Issue**: #571 (parent #570)

**Roadmap Context**: Phase 6 A, AG1

**Input**: [spec.md](spec.md), the owner's architecture direction of 2026-12-22,
[ADR-061](/DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md) (draft)

## Summary

A new top-level package, `mcp_server/`, is a client-launched stdio process built
on the official MCP Python SDK. It exposes five read-only tools and translates
each into one GET against the existing product API 0.11.0. All of Foundry's
retrieval, graph and generation logic stays where it is. The adapter adds an
approval record, a generation pin, input and upstream validation, byte budgets
and error mapping. No Foundry endpoint, contract, table or service changes.

## Technical Context

**Language/Version**: Python 3.12 (the repository's `ruff` target and CI interpreter).

**Primary Dependencies**: the official `mcp` package, 2.x line, release `2.4.1` selected
after a compatibility check (research R1; fallback `1.30.0`), `httpx` for the product API,
`pydantic` for validation.

**Storage**: N/A. No state, no cache, no copy of repository content.

**Testing**: `pytest` with anyio; a fake Foundry over `httpx.MockTransport` that records
every method and path; the SDK's in-memory `Client(server)` for tool tests; one stdio
subprocess test for protocol hygiene.

**Target Platform**: the operator's workstation (Windows, Linux, macOS), launched by
the client. Not part of the Docker Compose stack.

**Project Type**: a command-line executable that speaks MCP over stdio.

**Performance Goals**: no throughput target. Each call is bounded in time (default
30 s, configurable) and in size (spec FR-024).

**Constraints**: read-only; one fixed origin; no redirects; stdout reserved for the
protocol; no logging of paths, text, secrets or cursors.

**Scale/Scope**: one approved repository at one generation; five tools.

## Constitution Check

| Principle | Result |
|---|---|
| I. Deterministic ingestion and identity | N/A. Ingestion and identity are untouched. |
| II. Service and database boundaries | PASS. The adapter reaches no database and no service but the product API. It is an external product API client, not a Foundry service, so the central service URL file does not apply; its operator-supplied origin is appropriate. The owner accepted this reading on 2026-12-22 (no exception needed). |
| III. Evidence before retrieval changes | N/A. No retrieval, ranking, generation, chunking or prompt change. |
| IV. Model routing non-regression | N/A. No model call. |
| V. Embedding lifecycle | N/A. No embedding. |
| VI. Traces to an issue | #571, #570. |
| VII. ADRs referenced, not restated | PASS. ADR-053, 054, 055 supplement, 059 and the draft 061 are referenced. |
| VIII. Test-guided development | PASS, and it applies in full: tests precede each tool and the spec's cases are the test list. No evaluation evidence is required because no retrieval or generation behaviour changes (Principle III). |

## Architecture Impact

**Services touched**: none. New package `mcp_server/`.

**Database ownership impact**: None.

**Public/API contract impact**: None. The adapter consumes `frontend/openapi/product.openapi.json`
version 0.11.0 unchanged. A contract test fails if the published artifact changes
the routes or fields the adapter relies on.

**Canonical identity / graph impact**: None.

**Embedding/index impact**: None.

**Model-routing impact**: None.

**Relevant ADRs**: ADR-053, ADR-054, ADR-055 supplement, ADR-059, ADR-061 (draft).

**Known conflicts**: spec 027 lists three (roadmap AG1 ordering, illustrative tool
names, access). The Principle II reading is accepted and is not a conflict.

## Evaluation Plan

**Evaluation required**: No for this pilot (spec, Evaluation Evidence). The matched
with/without comparison is defined in [evaluation-protocol.md](evaluation-protocol.md).
Its experimental design (section 7A) must be frozen before implementation begins;
its execution readiness (section 7B) is completed before the evaluation runs and does
not block `tasks.md`. It is executed as MCP-4.

**Evidence location**: a completion report under `DOCS/test_results/` after the
implementation, with client versions, setup, commands, results, risks, commit and CI run.

## Required Non-Regressions

- No change to any existing service, route or test. The existing CI jobs stay green.
- The product OpenAPI artifact is unchanged.
- No new network listener and no new Compose service.

## Project Structure

### Documentation (this feature)

```text
specs/027-mcp-pilot-tools/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── evaluation-protocol.md
├── contracts/tools.md
├── checklists/requirements.md
└── tasks.md            # next step, after owner acceptance and the protocol freeze
```

### Source Code (repository root)

```text
mcp_server/
├── pyproject.toml          # own dependencies; Python >=3.12
├── uv.lock
├── README.md               # setup for Claude Code and Codex
├── src/foundry_mcp/
│   ├── __main__.py         # entry point
│   ├── server.py           # tool registration, lifecycle
│   ├── config.py           # approval record loading and validation
│   ├── client.py           # product API reads, one function per route
│   ├── validation.py       # inputs, upstream identity, digest
│   ├── budget.py           # byte measurement and refusal
│   ├── errors.py           # product error mapping, failure shape
│   └── tools/              # one module per tool
└── tests/
    ├── unit/
    ├── contract/           # against product.openapi.json
    └── integration/        # in-memory client, stdio subprocess, fake Foundry
.github/workflows/ci.yml    # new job `mcp-server` modelled on the llm_service steps
DOCS/adr/ADR-061-...        # proposed
```

**Structure Decision**: the layout is a proposal and the engineering detail inside
`src/foundry_mcp/` is the implementer's to adjust. It lives in this repository so the
product contract and its consumer are checked in one CI run. The `llm_service` jobs
already show the pattern for a package with its own lockfile (`uv sync --locked`).
The root `ruff check .` already covers the new directory.

## Constitution Exceptions / Complexity Tracking

None required.

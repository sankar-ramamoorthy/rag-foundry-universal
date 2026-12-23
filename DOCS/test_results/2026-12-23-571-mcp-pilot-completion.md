---
title: "MCP-1 pilot (#571): completion report"
date: 2026-12-23
type: test_result
status: current
summary: "Offline verification of the read-only MCP adapter; real-client checks and evaluation not done"
tags: [mcp, ag1, verification]
related:
  - "[Spec 027](/specs/027-mcp-pilot-tools/spec.md)"
  - "[ADR-061](/DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md)"
---

# MCP-1 pilot: completion report

Issue #571 (parent #570), Phase 6 A, roadmap AG1. Package: `mcp_server/`. Product API
0.11.0 (artifact SHA-256 prefix `67ee80de3ece`).

## What was verified (offline, on Windows, Python 3.12.0)

`cd mcp_server && uv run --locked pytest tests -q`: **173 passed**, including:

- unit: approval record, failure construction (allow-list, generation identifiers
  dropped under `current_generation_id`, `generation_id`, `expected_generation_id` and
  unknown keys), input validation, continuation binding, budgets, client (GET only, no
  redirects, no retry, cancellation, size cap);
- contract: the five routes and the fake's bodies against
  `frontend/openapi/product.openapi.json`, with the artifact's hash pinned;
- integration through the SDK's in-memory client: all five tools (defaults, caps,
  nullables, envelope, nested directories, duplicate and case-differing names, paging,
  withheld files, a range across contiguous pages versus a one-line gap, a direct
  494-571 reread, escaped Unicode, empty-file `invalid_range`), stale turnover in both
  error shapes, denial before any request, only the five GET routes ever requested,
  budgets, and each failure class;
- a real stdio subprocess: stdout carries only protocol messages, nothing planted
  (path, cursor, secret) reaches the log, and start-up refuses without a complete record.

`ruff check .` and `scripts/check_private_addresses.py` pass.

## Measured

200-line reads: the evidence budget binds first, at about 120 characters per line
(spec research R2). The text form is the same JSON as the structured form.

## Not done, stated plainly

- **Real clients untested:** Claude Code 2.1.353 and codex-cli 0.178.0 were not
  connected to the server. Discovery (`mcp list`) and calls are tasks T040/T041 for the
  operator; calls drive a possibly hosted model and need separate authorization.
  SDK-level negotiation (a 2.4.1 server with a 1.30.0 client at `2025-11-25`) was
  verified in a scratch environment.
- **No run against a real Foundry** (T043); the fake is checked against the published
  contract, not against a live service.
- **No evaluation, no hosted inference, no external transmission.**
- **No claim of benefit to an agent.** MCP-1 is an interoperability and evidence
  pilot; the AG1 improvement gate is MCP-4.
- Optional T042 (snapshot-equivalence tooling) is not built.

---
title: "MCP approval lifecycle: reducing friction without weakening controls"
date: 2026-12-25
type: proposal
status: accepted
tags: [mcp, approval, usability, phase-6]
related:
  - "[Spec 031](/specs/031-mcp-approval-lifecycle/spec.md)"
  - "[ADR-063](/DOCS/adr/ADR-063-mcp-approval-lifecycle.md)"
  - "[Issue #604](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/604)"
---

# MCP approval lifecycle

The owner approved this direction for specification and planning on 2026-12-25.
Requirements are in spec 031 and the decision in ADR-063; this records why.

## Today

| Event | Effect on an approval |
|---|---|
| Foundry restart or redeployment | stays valid while generation and address are unchanged |
| Adapter upgrade | stays valid; no version is recorded |
| New tool | inherited, unless the tool checks the structural flag |
| Re-ingestion | invalid: new generation, even for the same commit |
| New repository | not covered |
| Model or provider change | stays valid; the destination is not verified |
| Revocation | only at restart |

Intended: one pinned generation, no automatic advance, explicit structural
opt-in, a record outside the repository. Incidental: restart to reload, one
repository per process, identifiers copied by hand, the adapter tied to a
checkout.

## Alternatives

| Alternative | Verdict |
|---|---|
| Keep hand-edited files and document them better | rejected: friction is the problem |
| A script that writes today's file | stopgap only: one repository, restart |
| A tool that approves, behind the client's tool prompt | rejected: the agent grants itself access once the tool is allowed |
| Approve a repository or everything now | rejected while code is unscreened |
| Keep approval when the commit is unchanged | rejected: spec 027 FR-016 forbids it deliberately |
| A Foundry-hosted MCP service | deferred: needs authentication (ADR-061) |
| Foundry UI first | later: approval writes need authentication that does not exist |
| In-session prompt first | gated on #605: it is not yet known that a person answers |

## Note on unverified client behaviour

A web search on 2026-12-25 found mostly third-party reports that Claude Code and
Codex support elicitation and that hooks or policies can answer prompts. This is
the reason for #605 and is not relied on elsewhere.

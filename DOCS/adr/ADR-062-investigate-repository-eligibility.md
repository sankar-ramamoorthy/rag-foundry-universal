---
title: "ADR-062: Investigate repository eligibility follows readiness, with a per-run evidence pass"
date: 2026-12-24
type: adr
status: accepted
tags: [adr, investigate, authorization, gate, phase-6]
related:
  - "[Spec 030](/specs/030-investigate-all-repositories/spec.md)"
  - "[Spec 023](/specs/023-periagent-investigate-v1/spec.md)"
  - "[Issue #551](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/551)"
---

# ADR-062: Investigate repository eligibility follows readiness, with a per-run evidence pass

**Status: Accepted by the owner (2026-12-24).** The per-pass limit is accepted for
a single user and is to be reviewed before multiple users or concurrent runs
(#598). Roadmap: Phase 6 A.

## Context

Spec 023 FR-052 restricts the investigation gate to a static list of repository
IDs, empty meaning none, and the runtime holds the same list. Every new ingestion
needs edits and container recreation (#551). The owner requires that every ready
repository be eligible, and that before the list is removed Foundry itself limit
each investigation to its repository and generation without trusting the runtime.

## Decision

1. A repository with a current ready generation is eligible.
2. At submission Foundry issues a signed pass for one repository and generation,
   valid 360 seconds.
3. With no list, every evidence read the gate admits is served only by
   orchestrator routes that require the pass and recheck the current generation.
4. A deployment may still configure a list.

## Consequences

- No per-repository configuration, and no new setting or stored state.
- Foundry, not a deployment list, decides what each read may touch.
- A pass is not revoked by cancel or completion, and Foundry cannot tell which
  run inside the runtime presents it. The limit is per pass.
- The runtime must carry the pass, so its contract changes again.
- With no list, an empty value means "all, with a pass" instead of "none".
- During the transition a configured list works without the pass.
- Supersedes spec 023 FR-052 and spec 029 FR-011 where no list is configured.

## Alternatives considered

- **Drop the list and rely on the runtime to stay in scope.** Rejected by the
  owner: it trusts the runtime.
- **Stored, revocable pass.** Needs a table and migration or volatile state, and
  Foundry often does not learn that a run ended.
- **The gate verifies the pass.** It would have to hold a secret and could not
  bind the check to the generation in the same request.
- **A marker header set by the gate on existing routes.** An orchestrator that
  ignored it would serve the read; a separate route family fails closed.
- **Editing the list from the page.** Still per-repository authorization.

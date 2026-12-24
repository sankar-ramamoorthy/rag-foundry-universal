---
title: "ADR-062: Investigate repository eligibility follows Foundry readiness"
date: 2026-12-24
type: adr
status: proposed
tags: [adr, investigate, authorization, gate, phase-6]
related:
  - "[Spec 030](/specs/030-investigate-all-repositories/spec.md)"
  - "[Spec 023](/specs/023-periagent-investigate-v1/spec.md)"
  - "[Issue #551](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/551)"
---

# ADR-062: Investigate repository eligibility follows Foundry readiness

**Status: Proposed.** The default was decided by the owner on 2026-12-24; this
record and its consequences await review. Roadmap: Phase 6 A.

## Context

Spec 023 FR-052 restricts the investigation gate to a static list of repository
IDs, empty meaning none. The runtime holds the same list. Every new ingestion
needs a file edit and two container recreations before it can be investigated.
#551 required keeping default-deny or recording a decision to change it.

## Decision

1. A repository with a current ready generation is eligible for Investigate.
   Foundry decides this at product submission; its evidence routes serve only
   ready generations.
2. The gate admits any canonical repository ID on its evidence reads by default.
3. A deployment may still configure a list, enforced by gate, runtime and product.
4. The gate keeps every other rule.

## Consequences

- No per-repository configuration.
- The gate is no longer a second, independent limit on which repository the
  runtime can read unless a list is set. Repository IDs are derived from source
  URLs and are not secrets. A faulty runtime could read any ready repository
  through the four evidence reads; content is not yet screened for secrets (#548).
- An empty list changes meaning from "none" to "all".
- Spec 023 FR-046 and FR-052 and spec 029 FR-011 are superseded on list
  membership when no list is configured.

## Alternatives considered

- **An operator action in the page that edits the list.** Still per-repository
  authorization, which the owner rejected, and needs gate reload machinery.
- **The gate asks Foundry about each request.** Keeps an independent check but
  adds a call and a failure mode to every read, against spec 023 FR-052; the
  evidence routes already refuse non-ready repositories, so it would add no
  restriction under the default.

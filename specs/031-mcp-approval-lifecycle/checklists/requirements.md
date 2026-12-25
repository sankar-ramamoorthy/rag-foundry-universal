# Requirements checklist: spec 031

| Owner requirement (2026-12-25) | Covered by |
|---|---|
| Atomic updates, concurrency, strict schema, audit, fail closed | FR-012 to FR-017, FR-060 to FR-062 |
| Installation and upgrades decoupled from deployments | FR-080, FR-081 |
| Explicit capability class; unclassified denied | FR-030 to FR-032 |
| Immutable pinning, no silent mixing | FR-020 to FR-023 |
| Diagnostics for unavailable, revoked, superseded | FR-050 to FR-053 |
| Backward compatibility | FR-090 to FR-092 |
| Not system-wide access control; #208 | Scope, FR-004 |
| D2 discovery of approved only | FR-040, FR-051 |
| D3 Linux and Windows | FR-010, FR-082, OD2 |
| D4 no automatic grant | FR-001, FR-002, OD1, #605 |
| D5 interim per-generation rule | ADR-063, plan Phase 3, spec 026 |

- [ ] OD1 to OD4 answered
- [ ] Owner accepts spec 031 and ADR-063

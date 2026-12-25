# Tasks: spec 030 (#551)

- [x] T001 Owner approved the design, D5 to D7 and ADR-062 (2026-12-24)
- [x] T002 PA-10 takes up R1 to R6; read and pin its final contract
- [x] T010 Pass module and unit tests (FR-010 to FR-012)
- [x] T011 Pass-enforcing routes (FR-020, FR-022, FR-023; AC-03 to AC-05)
- [x] T012 Send the pass at submission; canary tests (FR-030, FR-031; AC-08)
- [x] T020 Gate modes and forwarding (FR-021, FR-040, FR-041; AC-11, AC-14)
- [x] T030 Adapter versions and page (FR-050, FR-060)
- [x] T040 Preflight (FR-070, FR-071; AC-13)
- [x] T050 Docs, spec 023 dated notes, status
- [x] T060 Isolated integration run (AC-01 to AC-15)
- [x] T070 Operator deployment (owner only)
- [ ] T080 After the transition: drop 0.12.0-draft and require the pass with a list too

T002: PeriAgent `53886d6`, contract 0.13.0-draft, pinned on 2026-12-24;
0.12.0-draft stays pinned as the transition file until T080.

T070: deployed by the owner on 2026-12-25, see
[t070-results.md](t070-results.md). The integrated preflight passed; no
infrastructure-stage pass after the list removal is on record.

T012: the canaries that need the real runtime (its records and the model's
requests) belong to T060.

T060: run on 2026-12-24 with runtime `b0a1c4a` and a mock model, see
[t060-results.md](t060-results.md). Parts of AC-11 and AC-13 rest on the CI
tests, not on this run.

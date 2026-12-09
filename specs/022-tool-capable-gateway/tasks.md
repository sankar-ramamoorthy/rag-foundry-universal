# Tasks: slice 1, gateway control plane

Issue #516. Every task writes its failing test first. Spec acceptance numbers
refer to [spec.md](spec.md).

## Setup

- [ ] T001 Plan, tasks, spec and ADR status updated; issue #516 states that
      slice 1 is authorized.
- [ ] T002 Pyright baseline recorded (637 errors); per-file counts kept for the
      files this slice modifies.
- [ ] T003 Gateway test folder with state and token directories in `tmp_path`,
      synthetic credentials, and a per-test network guard that fails a test on
      any connection or name lookup.

## Tests first, then code

- [ ] T010 Errors and limits: envelope, codes, statuses; built-in ceilings and
      highest settable values (FR-018, FR-050, FR-051).
- [ ] T011 Credentials: environment and generated values, persistence across a
      restart, token file format and atomic replacement, no file when supplied,
      equal credentials refused (FR-001, FR-002, FR-047, FR-053; acceptance 1,
      17).
- [ ] T012 Settings: approvals and ceilings persist; an unreadable file refuses;
      an invalid update changes nothing (FR-019, FR-055).
- [ ] T013 Connections: resolution through the existing registry; the built-in
      local Ollama approval and its limits; address binding; kind (FR-025,
      FR-026, FR-045; acceptance 2).
- [ ] T014 Fingerprint: provider, address, headers, credential classes,
      `credential_headers`, account selectors (FR-005, FR-028; acceptance 3).
- [ ] T015 Pins: issue and verify, signature, expiry, size, fingerprint,
      approval identifier, revocation (FR-003, FR-004, FR-007, FR-029, FR-049,
      FR-054; acceptance 4, 15, 16).
- [ ] T016 Routes: authentication, pin, limits, admin settings and revoke,
      `price_currency` refused (FR-001, FR-035, FR-052; acceptance 1, 9, 19).
- [ ] T017 Privacy: no token, admin secret, key or pin in logs or errors
      (FR-021, FR-022; acceptance 11).
- [ ] T018 Existing behaviour: the existing model service tests pass unchanged
      and `/generate` is unaffected (FR-024; acceptance 12).

## Finish

- [ ] T020 Pyright on the changed files shows no new diagnostics against the
      baseline; sanitized evidence recorded.
- [ ] T021 Full `llm_service` suite and ruff pass; results recorded in
      `DOCS/test_results/`.
- [ ] T022 Draft PR #517 updated; report to the owner.

Not in this slice: the completion route, transport, adapters, prices, capture.

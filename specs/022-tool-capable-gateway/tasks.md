# Tasks: slice 1, gateway control plane

Issue #516. Every task writes its failing test first. Spec acceptance numbers
refer to [spec.md](spec.md).

## Setup

- [x] T001 Plan, tasks, spec and ADR status updated; issue #516 states that
      slice 1 is authorized.
- [x] T002 Pyright baseline recorded (637 errors); per-file counts kept for the
      files this slice modifies.
- [x] T003 Gateway test folder with state and token directories in `tmp_path`,
      synthetic credentials, and a per-test network guard that fails a test on
      any connection or name lookup.

## Tests first, then code

- [x] T010 Errors and limits: envelope, codes, statuses; built-in ceilings and
      highest settable values (FR-018, FR-050, FR-051).
- [x] T011 Credentials: environment and generated values, persistence across a
      restart, token file format and atomic replacement, no file when supplied,
      equal credentials refused (FR-001, FR-002, FR-047, FR-053; acceptance 1,
      17).
- [x] T012 Settings: approvals and ceilings persist; an unreadable file refuses;
      an invalid update changes nothing (FR-019, FR-055).
- [x] T013 Connections: resolution through the existing registry; the built-in
      local Ollama approval and its limits; address binding; kind (FR-025,
      FR-026, FR-045; acceptance 2).
- [x] T014 Fingerprint: provider, address, headers, credential classes,
      `credential_headers`, account selectors (FR-005, FR-028; acceptance 3).
- [x] T015 Pins: issue and verify, signature, expiry, size, fingerprint,
      approval identifier, revocation (FR-003, FR-004, FR-007, FR-029, FR-049,
      FR-054; acceptance 4, 15, 16).
- [x] T016 Routes: authentication, pin, limits, admin settings and revoke,
      `price_currency` refused (FR-001, FR-035, FR-052; acceptance 1, 9, 19).
- [x] T017 Privacy: no token, admin secret, key or pin in logs or errors
      (FR-021, FR-022; acceptance 11).
- [x] T018 Existing behaviour: the existing model service tests pass unchanged
      and `/generate` is unaffected (FR-024; acceptance 12).

## Finish

- [x] T020 Pyright on the changed files shows no new diagnostics against the
      baseline; sanitized evidence recorded.
- [x] T021 Full `llm_service` suite and ruff pass; results recorded in
      `DOCS/test_results/`.
- [x] T022 Draft PR #517 updated; report to the owner.

Not in this slice: the completion route, transport, adapters, prices, capture.

---

# Tasks: slice 2, completion route and OpenAI-compatible transport

Issue #516. Scope and acceptance criteria:
[slice-2-openai-transport.md](slice-2-openai-transport.md). Every task writes its
failing test first. Authorized 2026-12-09, for this slice only.

## Setup

- [x] S2-0 Slice document, tasks, plan and spec status updated before any code;
      branch `feat/516-gateway-slice-2-openai-transport`; draft PR.
- [x] S2-1 Mock provider (loopback, scripted replies, request recorder) and the
      guard extension that allows only the mock's address and port.

## Tests first, then code

- [x] S2-2 Errors: `provider_attempt`, `provider_status` and `usage` on the
      envelope; the 413 states its limit (criteria 2, FR-051).
- [x] S2-3 Connection snapshot carries its account selectors; the fingerprint is
      computed from the snapshot alone (criteria 6, 8).
- [x] S2-4 Request validation: bounded reading, text only, tools, tool choice,
      response format, per-call bounds, continuation, refusals (criteria 2, 3, 4).
- [x] S2-5 OpenAI-compatible outbound request: pinned model, routing inputs equal
      to the fingerprint, settings applied or refused, credentials by precedence
      (criteria 5, 6, 7).
- [x] S2-6 Transport: one attempt, total deadline, bounded and decoded reply,
      attempt states, resources released, proxy and certificate environment
      ignored (criteria 9, 10, 11, 13).
- [x] S2-7 Reply parsing: malformed replies, usage, finish reason, overflow
      signal, continuation (criteria 12, 14, 15, 16, 17).
- [x] S2-8 The route: order of checks, no second resolution, the reply and error
      shapes, logging (criteria 1, 8, 18).
- [x] S2-9 Ask and `/generate` unchanged, no network except the mock, no
      tokenizer (criteria 13, 19, 20).

## Finish

- [x] S2-10 Ruff, Pyright comparison (no new diagnostics), full `llm_service`
      suite, CI on the final commit; verification record in `DOCS/test_results/`;
      `DOCS/status.md` updated.
- [x] S2-11 Draft PR updated; report to the owner with commit references,
      deviations and unresolved blockers.

- [x] S2-12 Source-review corrections (`04e4277`); owner acceptance at e3675f7;
      closure records (spec, plan, tasks, slice, status); merge with PR #524.

Not in this slice: other routes, prices, capture, cancellation, product
integration, deployment, live inference.

# Tasks: slice 3, NVIDIA NIM, Groq, OpenRouter and Anthropic routes

Issue #516; [slice-3-provider-routes.md](slice-3-provider-routes.md). Failing test
first for every task. Branch `feat/516-gateway-slice-3-provider-routes`, one draft
PR, commits in the order below. Pyright exception scoped to #516 (`SKIP=pyright`).

- [x] S3-0 Slice document, tasks, plan and spec status committed before any code;
      branch; draft PR; baseline Pyright 637.
- [x] S3-1 Infrastructure (commit a): adapter dispatch by provider; profile table;
      `openai` reads its profile and its tests pass untouched; continuation widened
      to bounded opaque JSON per route key; `api_version` in `RoutingInputs`, only
      in the fingerprint when set; profile key variables equal `models.yaml`.
- [x] S3-2 NVIDIA NIM, Groq, OpenRouter (commit b): path, model, auth, settings and
      ranges, key requirement, OpenRouter fixed `provider` object and caller
      refusals, continuation, finish, usage, overflow, sanitized errors, one attempt
      (criteria 1-4, 7-14, 17, 18).
- [x] S3-3 Anthropic (commit c): request translation and refusals, auth with no
      Basic substitution, version default, override and fingerprint, reply blocks,
      stop reasons, usage cases, continuation, the two-turn regression (criteria
      1-12, 15, 16, 18).
- [x] S3-4 Final verification (commit d): ruff, Pyright comparison, full suite,
      deliberate breaks, verification record, status, slice outcome, CI on the
      final head; report to the owner. Slice 5 note: the single outbound request
      is not a single billed inference.

- [x] S3-5 Review corrections (`1fc13fa`) and the final validator pass (`4de7fa8`);
      owner acceptance; closure records; merge with PR #526 (a730673, 2026-12-11).

# Tasks: slice 4, native Ollama adapter

Issue #516; [slice-4-native-ollama.md](slice-4-native-ollama.md). **Specification
approved with the owner's decisions D1 to D6 (2026-12-11); implemented and
verified offline 2026-12-11, accepted after the owner's source review, merged with PR #529 (c1f6b8a, 2026-12-11).** Failing test first for every task. One draft PR, commits in
the order below. Pyright exception scoped to #516 (`SKIP=pyright`) only if the owner
renews it for this slice.

- [x] S4-0 Owner review of the specification and decisions D1 to D6 incorporated
      (PR #528); implementation branch; draft PR; baseline Pyright 637.
- [x] S4-1 Infrastructure (commit 8673cbe, with S4-2 to S4-4): adapter entry `ollama`; the continuation table gains
      `thinking` (text) for this route; the slice 3 endpoint test that used native
      Ollama as its unadapted route now removes an adapter instead (criteria 15, 16).
- [x] S4-2 Request: URL, model, body, `options`, `think`, credentials (D2: registry only,
      never `OLLAMA_API_KEY`), `num_ctx` only when pinned (D4), address refusal, routing inputs equal to the fingerprint (criteria 1 to 4, 14).
- [x] S4-3 Translation: messages, tool calls with object arguments, tool results by
      order and name (D1), every refusal sends nothing (criteria 5, 6).
- [x] S4-4 Reply: text, tool calls and ids, thinking continuation, finish reasons,
      usage (D6: always `unknown`, counts kept), errors (D5), malformed and streamed replies, error beside a message
      (criteria 7 to 13, 17).
- [x] S4-5 Final verification (record `DOCS/test_results/2026-12-11-516-slice-4-verification.md`): ruff, Pyright comparison, gateway and full suites,
      deliberate breaks, verification record, status, slice outcome, CI on the final
      head; report to the owner.
- [x] S4-6 Owner review correction: synthetic identifiers repeated across turns (failing
      three-request regression first, per-response token, 10 breaks), and the
      registry-to-wire evidence that an ambient `OLLAMA_API_KEY` cannot enter
      `resolved.api_key`; verification record updated.

Not in this slice: prices, capture, cancellation, streaming, live inference.

# Tasks: slice 5, declared prices and money limits

Issue #516; [slice-5-declared-prices.md](slice-5-declared-prices.md). **Specification
approved by the owner on 2026-12-11 (P1 to P9 with P8a and P9 Option A, and
clarifications C1 to C6). Implementation authorized for S5-1 to S5-4, test first, under
#516 (Phase 6, workstream A), with no merge of the implementation, no slice 6, no
deployment, container recreation, live inference or provider spending until the owner
accepts it.** Failing test first for every task. One draft PR, commits in the order
below. The scoped Pyright exception (`SKIP=pyright`, #516 only) is renewed for this
slice on the condition that scoped and whole-project Pyright are run by hand first;
never `--no-verify`. Production changes stay within pricing, settings, pins and routes.

- [x] S5-0 Specification, plan, tasks, acceptance criteria and the parent specification's
      normative requirements (FR-034 to FR-039, new FR-056 and FR-057, acceptance 10,
      the names section), recording C1 to C6 and the final decisions; documentation
      only. Merged with PR #530.
- [x] S5-1 Declarations (`prices.py`, `settings.py`): the currency allowlist with its
      recorded source and date (P2, 155 codes), exact rate strings and bounds (P3),
      validity format, 400-day maximum and the gateway-set declaration time (P4), zero
      eligibility by resolved provider (C1) and OpenRouter refused (P9), one validator
      for administrator input and stored declarations (C6), the `prices` list (absent
      loads as none, malformed or semantically invalid fails closed, expired is valid,
      at most 256), the `prices.declare` / `prices.withdraw` update validated against
      the resulting snapshot with one registry reading, withdrawal by stored identity,
      duplicate withdrawals refused, the stored fingerprint (P1), whole-update rollback
      (C3), and the view with its computed `status` in the documented precedence
      (criteria 1 to 3, 8, 11, 13 to 15, 18 to 21).
- [x] S5-2 The priced pin (`pins.py`, `routes.py`): `price_currency` checks in order
      against the current fingerprint, the `pr` claim, exact timestamp round trip, strict
      verification with its semantic invariants (C5), `PinClaims.price`, the pin reply's
      `price`, the unchanged no-currency path, a price fixed in the pin; restoration of
      routing never revives a pin or an approval (C4); the one `unsupported_setting` test
      rewritten and justified (criteria 4 to 8, 12 to 14, 16, 17).
- [x] S5-3 Size and the call path (criteria 9, 10, 12): the worst-case pin with a
      price (the maximum is recorded), no cost and no lookup in a call, the structural
      test against the model library's cost functions.
- [x] S5-4 Operator guidance page (including the billing-account limitation, C2),
      final verification (ruff, scoped and whole-project Pyright, gateway and full
      suites, deliberate breaks, verification record with the exact commits, deviations
      and unresolved limitations, status, slice outcome, CI on the final head); report to
      the owner.

Not in this slice: any money arithmetic or enforcement in the gateway, PeriAgent's
PA-05 reservation and reconciliation, currency conversion, capture, cancellation,
streaming, live inference, provider spending, and investigating the two known local
baseline failures or the recorded offline-guard CI flake.

# Tasks: slice 6, cancellation, capture and privacy

Issue #516; [slice-6-cancellation-capture-privacy.md](slice-6-cancellation-capture-privacy.md).
**Specification approved by the owner on 2026-12-11 (decisions D1 to D10 and requirements C1
dispatch authorization, C2 diagnostic isolation, C3 authentication material exclusion, C4
operational capture policy). Implementation authorized for S6-1 to S6-4, test first, after
the documentation-only PR #532 is merged on five green required checks. One separate
implementation branch and draft PR; no merge without owner acceptance; no deployment,
container recreation, live inference or provider spending.** Failing test first for every
task. The scoped Pyright exception (`SKIP=pyright`, #516 only) is renewed only after scoped
and whole-project Pyright are run by hand; never `--no-verify`. The native Windows loopback
privacy-fixture timeout is not investigated.

- [x] S6-0 Specification, plan, tasks, acceptance criteria, FR-010 and FR-023 aligned,
      FR-058 to FR-061 added, ADR-060 provider-library description reconciled (documentation
      only, no new decision); this document set.
- [x] S6-1 Disconnect handling wired to the existing transport; one finalization, at most
      one attempt, complete cleanup, dispatch authorization unchanged (C1).
- [x] S6-2 Bounded capture on the same exchange for all six routes, header and global
      precedence, stalled-writer isolation and bounded diagnostic work (C2).
- [x] S6-3 Disclosure boundaries: structural exclusion of authentication material, scrubbing
      as a second layer, drop on failed construction, Ask isolation (C3).
- [x] S6-4 PA-05b handoff: caller decision table and traces, operator documentation for C2
      and C4, Slice 4 validation items kept explicit, verification record, status, CI on the
      final head; report to the owner.

Not in this slice: a cancellation endpoint, a provider kill guarantee, a caller veto or
capture discovery API, any new mandatory request or response member, PeriAgent's own
behavior, streaming, live inference, deployment.
- [x] S6-5 Source-review corrections, test first: stalled-writer exit (face906),
      finalization under external cancellation (1c81e0f), quota race (57c4cae); owner
      acceptance at 43c7c6a; merged with PR #533 (98bf6eb, 2026-12-12); closure records
      (spec, plan, tasks, slice, status, verification).

All six slices are complete offline. What is not verified is listed in
[the plan](plan.md#after-the-six-slices-not-verified).

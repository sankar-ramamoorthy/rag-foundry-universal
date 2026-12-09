---
title: "Gateway slice 1 (control plane): verification"
date: 2026-12-08
type: test-result
status: current
summary: "Offline: 256 new tests pass; full llm_service suite 488 passed; ruff clean; whole-project Pyright unchanged at 637 errors. No provider call, completion, adapter, price or capture work is in this slice."
tags: [llm-service, gateway, phase-6]
related:
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[Slice 1](/specs/022-tool-capable-gateway/slice-1-control-plane.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
---

# Gateway slice 1: verification

Part of #516, Phase 6 workstream A. Synthetic credentials and temporary state
directories only. No live inference, no provider traffic, no deployment.

## Results

| Check | Result |
|---|---|
| New gateway tests (`llm_service/tests/gateway/`) | 256 passed, 1 skipped (POSIX file modes, skipped on Windows) |
| Full `llm_service` suite | 488 passed, 2 skipped |
| Ruff on every changed and new file | clean |
| Pyright, new gateway code, its tests, `model_registry.py` | 0 diagnostics |
| Pyright, `main.py` | 6, the same 6 as before this slice |
| Pyright, whole project | 637 errors before and after; 539 files before, 558 after (the new files); no file's count changed |

The two skips are platform skips, not failures. Run locally with
`LITELLM_MODE=PRODUCTION`; without it two older tests read a developer's local
`.env` (unrelated to this slice, as before).

Tests by file: connections 56, pins 60, routes 59, settings 35, errors and
limits 26, credentials 16, privacy and Ask 5.

## The nine safeguards

| Requirement | Where it is tested |
|---|---|
| Credentials persist securely and survive a restart | `test_credentials.py`: generated once, reread after a simulated restart, files owner-only (the token file is the one deliberate exception, mode 0644 so the runtime can read it), atomic replacement |
| Caller token and admin secret cannot be identical | `test_credentials.py::test_equal_credentials_are_detected` and the route tests: every gateway route refuses with `gateway_unavailable` while they are equal |
| An invalid settings update keeps the previous state | `test_settings.py::test_an_invalid_update_changes_nothing`, including updates that are half valid |
| Withdrawing then renewing approval cannot revive a revoked pin | `test_pins.py::test_approving_again_does_not_revive_the_old_pin`; the built-in local approval gets a new identifier when re-enabled |
| Monetary enforcement refused until slice 5 | `test_routes.py`: any `price_currency` returns `unsupported_setting` with `provider_attempt: not_sent` |
| Malformed, oversized, tampered and expired pins refused | `test_pins.py::test_malformed_and_tampered_pins_are_refused`, size and expiry cases |
| Resolution and every control-plane call are network-free | An autouse guard fails any test that opens a socket or looks up a name (`network_guard.py`) |
| Account selectors join the routing fingerprint | `test_connections.py`; only the OpenAI route has environment selectors. Attribution headers a library might add from the environment are not covered, and the route is unsupported if they are used |
| Ask and mocked provider requests unchanged | The existing suite passes unchanged; `test_privacy_and_ask.py` |

The 315-second run ceiling is the default. The 3,615-second bound is exercised
only through settings in a temporary directory.

## Did the tests notice breakage

Eight deliberate breaks of the code under test (the fingerprint counting
credential values, approval ignoring the address, a renewed approval keeping its
identifier, a pin valid under any approval, the signature not checked, equal
credentials accepted, no 60-second margin, an invalid update half written). The
first run of the last one was not caught, so four cases that combine a valid and
an invalid part were added; all eight are now caught and the code is restored.

## Changes outside the new package

- `src/core/model_registry.py`: an optional `credential_headers` field on
  `ResolvedModel`. Descriptive only; `/generate` does not read it.
- `src/api/v1/main.py`: includes the router and calls `gateway.start()` in the
  lifespan. It never raises.
- `tests/conftest.py`: every test now gets temporary gateway directories. Found
  during this work: existing tests that start the app's lifespan created
  gateway files at the default locations on this machine.

## Deviations and decisions to note

- Four routes, not five: there is no admin read route. `PUT` with an empty body
  returns the current settings and writes nothing: no settings file is created
  or rewritten, no lock or key is touched, and issued pins stay valid (two tests;
  the first version rewrote the file with identical values, fixed in review).
- Admin failures return 403 `admin_unauthorized`; only the caller token returns 401.
- The `openai` route needs an explicit address on the gateway; a hosted default
  would send traffic the fingerprint does not cover.
- A settings file that exists but is unreadable refuses service; it does not
  fall back to defaults.

## Not done, by design

Completion, transport, adapters, prices, capture changes, investigation
execution, and slices 2 to 6.

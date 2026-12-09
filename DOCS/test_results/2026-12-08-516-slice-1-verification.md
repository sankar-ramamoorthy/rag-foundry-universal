---
title: "Gateway slice 1 (control plane): verification"
date: 2026-12-08
type: test-result
status: current
summary: "Offline: 411 new tests pass; full llm_service suite 643 passed; ruff clean; whole-project Pyright unchanged at 637 errors. No provider call, completion, adapter, price or capture work is in this slice."
tags: [llm-service, gateway, phase-6]
related:
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[Slice 1](/specs/022-tool-capable-gateway/slice-1-control-plane.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
---

# Gateway slice 1: verification

**Outcome:** accepted by the owner at commit 05341a3, with all five CI checks
passing on it, and merged with PR #517.

Part of #516, Phase 6 workstream A. Synthetic credentials and temporary state
directories only. No live inference, no provider traffic, no deployment.

## Results

| Check | Result |
|---|---|
| New gateway tests (`llm_service/tests/gateway/`) | 411 passed, 1 skipped (POSIX file modes, skipped on Windows) |
| Full `llm_service` suite | 643 passed, 2 skipped |
| Ruff on every changed and new file | clean |
| Pyright, new gateway code, its tests, `model_registry.py` | 0 diagnostics |
| Pyright, `main.py` | 6, the same 6 as before this slice |
| Pyright, whole project | 637 errors before and after; 539 files before, 561 after (the new files); no file's count changed |

The two skips are platform skips, not failures. Run locally with
`LITELLM_MODE=PRODUCTION`; without it two older tests read a developer's local
`.env` (unrelated to this slice, as before).

Tests by file: hardening 76, pins 60, connections 56, routes 59, settings 35,
errors and limits 26, initialization 20, credentials 16, snapshot 14, privacy and
Ask 5.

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

## Corrections after the independent source review (2026-12-09)

A static review of the six files found five implementation problems, none
architectural. Each was reproduced by a failing test first, then fixed.

| # | Finding | Fix | Tests |
|---|---|---|---|
| 1 | `NaN` (and out-of-range numbers such as `1e999`) passed the timeout checks, because every ordered comparison with `NaN` is false, and the JSON decoder accepts `NaN` | The decoder rejects `NaN`, `Infinity`, `-Infinity` and overflowing numbers; the numeric check also requires a finite value | `test_hardening.py`: 6 literals across 6 fields, admin updates, a 5,000-digit integer, the validator called directly |
| 2 | The body was fully read before its size was checked, so a missing or false `Content-Length` bought unbounded buffering | The body is read in pieces and refused as soon as the 64 KB limit is passed; the early length check stays | Reader stops after about 17 pieces of 10,000 offered; a length that understates the body; exactly at the limit; many small pieces; a streamed 413 over HTTP |
| 3 | Only `error.message` was scrubbed; a caller-chosen field name came back unscrubbed | `error.field` is scrubbed, limited to name characters and 64 characters; the message is scrubbed, printable ASCII and 240 characters. The signed pin in a successful reply is untouched | A token or admin secret used as a field name, as a nested setting name and as an approval name; control characters; 500-character names; ordinary names still named |
| 4 | Issuing read the registry three times, so a policy change between reads could mix two configurations | One `Connection` snapshot carries the resolved configuration; the route, approval and fingerprint all come from it. `verify_connection` returns the snapshot it checked | `test_snapshot.py`: exactly one registry reading per issue and per verify; a registry replaced mid-operation; the snapshot fingerprint equals the current one |
| 5 | Every request ran credential creation, so even an unauthenticated request could write files, and native Windows writes `C:\runtime` and `C:\gateway-token` | Creation happens only at start-up. Requests read, and a missing or damaged credential gives 503 `gateway_unavailable`. On native Windows nothing is created unless the two directory variables are set | `test_initialization.py`: nothing created by any request before or after start-up; no drive-root writes; deleted and damaged credentials close the routes and are not repaired by a request; an operator-supplied token needs no file |

FR-028's API version: the registry has no version field and the completion path
passes none, so a version can only be set in the address or in a header. Both are
fingerprinted (tests added), and a test fails if the registry ever gains a version
field.

Provider settings: `seed` is now refused for Anthropic (its Messages API has no
seed), rather than accepted and dropped. The Ollama-only settings were already
refused on every hosted route; tests now cover both hosted providers used here.

The files that held the earlier mistaken `C:\gateway-token` and `C:\runtime`
directories were synthetic. The cause of their recreation at 1:41 PM on
2026-12-09 is still unidentified: the test suite was shown not to touch those
paths, and the review's mechanism (request-time creation under native Windows
defaults) now cannot occur from any request.

## Second review round (2026-12-09, on `38eef7e`)

The reviewer accepted the five corrections above and found three narrow problems.
Each was reproduced by failing tests first (23 failed, then all passed).

| # | Finding | Fix | Tests |
|---|---|---|---|
| 1 | `math.isfinite` raises `OverflowError` on a very large integer, so a 400-digit number in a pin request was a server error | Integers are decided before floats (any integer is finite); the existing bounds checks refuse the out-of-range ones | 400-digit values in `timeout_seconds`, `max_output_tokens`, `temperature`, `top_p`, `seed`, `context_window`, `run_seconds`, positive and negative, over HTTP and direct; an admin update; ordinary integers still accepted |
| 2 | A stored version-1 file that lacked a ceiling field was silently completed with built-in values | The file must hold exactly the expected ceiling fields, or it is refused. Absence is decided by reading: only a file that does not exist means defaults; permission errors, a directory in its place, or damage refuse (503, never a server error) | Each ceiling removed in turn; no, empty, extra, mistyped and out-of-range ceilings; routes close and the file is not rewritten; absent file and absent directory give defaults |
| 3 | The accessors still read the default locations on native Windows, so credentials already sitting at the drive root would have been used | Without a named directory, native Windows reads, creates and trusts nothing from the default for that directory, and the routes and settings refuse. The container still uses the defaults | Valid synthetic credentials and settings planted in simulated default paths are ignored (token, admin secret, both keys, settings), including when the token and admin secret are supplied by environment; nothing in the planted tree changes; one directory named and one not; the container uses the planted defaults |

The process that recreated the earlier stray directories remains unidentified and
is not being pursued: every access path that could create or read them from this
code is now closed and tested.

## Slice 2 acceptance criteria added

Recorded in `specs/022-tool-capable-gateway/plan.md`; none is implemented:
the transport sends `verified.claims.route`; the routing inputs it sends equal
those that were fingerprinted; unsupported settings are refused, not dropped.

## Limits accepted for the first release

- The caller-token file is mode 0644, acceptable only in its dedicated,
  read-only shared volume. Check the real mount when packaging.
- The cross-process lock does nothing on native Windows; concurrent native
  Windows operation is not validated. The packaged runtime is Linux.
- Replacement is atomic, not crash-durable (no `fsync`).
- `run_seconds` is a whole number. The runtime's wall time can be fractional, so
  the runtime must round the worker lifetime up, never down.
- The registry is replaced per process when a policy changes; other workers see
  the change when their own registry is next rebuilt. That is the existing
  behaviour and is not changed here.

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

---
title: "Gateway slice 5 (declared prices): verification"
date: 2026-12-11
type: test-result
status: current
summary: "Offline: 238 new tests for declared prices and priced pins (1,814 gateway tests pass, 20 skipped by design; full llm_service 2,043 passed with only the two known baseline failures); ruff clean; whole-project Pyright unchanged at 637, scoped 0; 23 deliberate breaks all caught (two only after tests were strengthened); worst-case priced pin 1,706 of 4,096 bytes. A declaration is an administrator's pricing assumption, not a provider quote, an independently verified rate or an absolute spending guarantee. No live inference, no provider spending, no deployment."
tags: [llm-service, gateway, pricing, phase-6]
related:
  - "[Slice 5 specification](/specs/022-tool-capable-gateway/slice-5-declared-prices.md)"
  - "[Operator guidance](/DOCS/deployment/gateway-price-declarations.md)"
  - "[Slice 4 verification](/DOCS/test_results/2026-12-11-516-slice-4-verification.md)"
---

# Gateway slice 5: verification

The owner accepted the pricing design and authorized merge of PR #531 after
the two review findings and verification gates are satisfied. Part of #516,
Phase 6 workstream A, under the owner's approval of
2026-12-11 (P1 to P9 with P8a and P9 Option A, clarifications C1 to C6; specification
merged with PR #530 at 9423f02).

A declaration is an administrator's pricing assumption. It is not a provider quote, an
independently verified rate or an absolute spending guarantee. The gateway computes no
cost and the runtime owns every budget.

## Commits

| Task | Commit |
| --- | --- |
| S5-1 declarations, settings, one validator | fa157e1 |
| S5-2, S5-3 priced pin, claim, reply, size, call path | 06143d4 |
| S5-4 operator guidance, this record, status | see the PR head |

Production diff against 9423f02: `prices.py` (new, 519 lines), `settings.py`, `pins.py`,
`connections.py` (a `has_cloud_tag` helper split out of `is_local_ollama`, and an
optional registry argument to `make_approval`) and `routes.py` (one line). Nothing under
`src/core` or `src/api`; Ask is untouched.

## Results

### Independent review corrections at 3410e0e

Both HTTP update regressions and all three malformed signed timestamps failed
their tests on ad371e6. Applying the final regression tests to an isolated copy
of that implementation reproduced all five failures. On the correction, the
two pricing test modules passed all 242 cases, including exact pin expiry and
the 400-day priced pin. The worst-case pin remained 1,706 bytes. The route
tests cover registry replacement during combined approval and declaration,
and byte-for-byte preservation of the settings file after a failed view.

Ruff passed repository-wide and all 49 gateway files passed the format check.
Scoped Pyright reported zero errors. Whole-project Pyright reported 637,
matching the recorded workspace baseline. A separate comparison against an
archive of ad371e6 found identical diagnostics in tracked sources. The
workspace includes 25 additional diagnostics in local scripts and raw evidence.

PR #531 merged at d3d8600 after all five checks passed on 0fe2559.
The standalone gateway suite passed 1,818 tests with 20 skipped. The complete
Linux llm_service CI suite passed 2,052 with 19 skipped. An additional Windows
run encountered a loopback timeout in the log-privacy fixture, also reproduced
on ad371e6. [Final PR checks](https://github.com/sankar-ramamoorthy/rag-foundry-universal/actions/runs/48901877555).

The table below records the original verification before independent review.

| Check | Result |
| --- | --- |
| New tests (`test_prices.py` 172, `test_priced_pins.py` 66) | 238 pass |
| Gateway suite | 1,814 passed, 20 skipped by design |
| Full `llm_service` suite (run before the last two test additions) | 2,043 passed, 21 skipped, 2 failed: the two known baseline failures (`test_models_endpoint_universal_without_remote_env`, `test_no_params_uses_local_ollama_default`), not investigated |
| Ruff check; format check of `src/gateway tests/gateway` | clean; 49 files formatted |
| Scoped Pyright (`src/gateway`, `tests/gateway`) | 0 errors |
| Whole-project Pyright | 637 errors, the baseline, unchanged |
| Worst-case priced pin | **1,706 bytes of 4,096** (1,602 unpriced; the claim adds 104) |

Two existing tests changed, both justified: one expected `unsupported_setting` for
`price_currency` (now `price_not_declared`, because money enforcement now exists).

## Deliberate breaks

Twenty-three single-line breaks of the new code, each run against the new tests and
the pin tests; all caught: zero accepted for any provider, for an Ollama cloud tag;
OpenRouter accepted in a declaration, at the pin step, in a signed claim; claim
validity not covering the pin's expiry; fingerprint binding removed; `connection_changed`
never reported; expiry and equal-validity boundaries; currency mismatch unchecked;
400-day boundary; duplicate withdrawal; declare and withdraw of one key; withdrawal of
an absent key; registry read twice; stored prices not validated; leading-zero rates;
an excluded currency; time conversion off by one; claim not written; claim not parsed;
declaration not checked against the resulting settings.

Two survived the first run and exposed gaps in what the tests asserted, so the tests
were strengthened and the breaks re-run (both caught): the duplicate-withdrawal test
now asserts the repeat message (otherwise an absent-key refusal at the same field
looks identical), and the pin-step OpenRouter guard, unreachable through the stored
file (which fails closed on load), has a direct test.

## Deviations from the specification

None of substance. `valid_until` of a stored entry is checked for being later than
`declared_at` and at most 400 days after it; "later than now" belongs to administrator
input only, which is how an expired but valid declaration stays loadable (C6).

## Unresolved limitations

- A credential replacement that changes the billing account or commercial terms is
  not detectable; the administrator must declare again (C2).
- The currency list is a fixed copy of ISO 4217 List One as published 2026-09-17.
- The intermittent `test_offline_guard` CI flake is recorded and not investigated.
- No live validation: nothing here was run against a provider; PA-05 requirements for
  slice 4 are unchanged.

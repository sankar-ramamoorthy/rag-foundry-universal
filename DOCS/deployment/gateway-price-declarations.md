---
title: "Gateway price declarations: how to declare one and what it means"
date: 2026-12-11
type: deployment-guide
status: current
summary: "Operator guidance for the tool-capable gateway's declared prices (spec 022 slice 5): what a declaration is (an administrator's pricing assumption, not a quote or a guarantee), how to declare, withdraw and read one, when no price should be declared, and what the gateway does not do."
tags: [llm-service, gateway, pricing, operations, phase-6]
related:
  - "[Slice 5 specification](/specs/022-tool-capable-gateway/slice-5-declared-prices.md)"
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
  - "[Slice 5 verification](/DOCS/test_results/2026-12-11-516-slice-5-verification.md)"
---

# Gateway price declarations

The gateway lets the calling runtime plan a money budget by stating, in each pin, an
administrator's price for the model the pin is for. This page is for the
administrator who declares those prices. Requirements: FR-034 to FR-039, FR-056 and
FR-057 of [spec 022](/specs/022-tool-capable-gateway/spec.md); the design and the
owner's decisions are in the
[slice 5 specification](/specs/022-tool-capable-gateway/slice-5-declared-prices.md).

## What a declaration is

**A declaration is your pricing assumption.** It is not a provider quote, it is not a
rate anyone has verified, and it is not a guarantee that a run will cost no more than
the budget built from it. The gateway holds what you wrote, states it in the pin, and
does nothing else with it: it computes no cost, keeps no running total and enforces no
budget. The runtime reads the pin, reserves and reconciles money, and decides what a
call with unknown usage or a failed call costs.

A declaration is for **one connection and one model route**, and it applies only while
that connection's routing is what it was when you declared (its address, its
non-credential headers, its account selectors and API version, which together make the
routing fingerprint).

## Declaring, reading and withdrawing

All through the administrator settings update, `PUT /v1/gateway/admin/settings`, with
the admin secret, in the same atomic update as approvals and ceilings:

```json
{
  "approve": [{"kind": "alias", "name": "openai-main"}],
  "prices": {
    "declare": [{
      "model": "openai-main",
      "currency": "USD",
      "input_per_million": "5.00",
      "output_per_million": "15.00",
      "valid_until": "2027-03-01T00:00:00Z"
    }],
    "withdraw": [{"model": "old-alias"}, {"kind": "alias", "name": "gone", "route": "openai/x"}]
  }
}
```

- `model` is what a pin request would send. The connection must be approved by the
  time the update is applied; approving and pricing it in one update is fine. If any
  part of the update is invalid, **nothing in it is stored**, including the approval.
- Rates are **strings** of plain digits with at most nine digits before and six after
  the point (`"5.00"`, `"0.000001"`): no sign, no exponent, no separators, no numbers.
  They are stored and returned exactly as written. They are per 1,000,000 tokens.
- `currency` is an uppercase ISO 4217 code from the gateway's fixed list (ISO 4217 List
  One, published 2026-09-17; funds, metals, test codes and units of account are not
  accepted). Nothing is converted: a pin must ask for the declared currency.
- `valid_until` is a UTC time `YYYY-MM-DDTHH:MM:SSZ`, in the future and at most 400
  days from now. The declaration time is the gateway's.
- Declaring a key again replaces it. A declaration is withdrawn by `model`, or by its
  stored `kind`, `name` and `route` when its connection has since been removed, is not
  approved, or the declaration has expired.
- The reply's `prices` lists each declaration with a `status`:

| `status` | Meaning | What to do |
| --- | --- | --- |
| `in_force` | Applies to new pins | Nothing |
| `expired` | `valid_until` has passed | Declare again, or withdraw |
| `connection_changed` | Routing differs from when you declared, or the alias now names another model | Check the change, then declare again |
| `not_approved` | The connection is not approved now | Approve it, or withdraw the price |
| `unresolvable` | The name no longer resolves | Withdraw by stored identity |

If more than one applies the first row of the specification's precedence (the order
`unresolvable`, `not_approved`, `connection_changed`, `expired`) is shown. A status
never deletes a declaration. Restoring a changed routing makes a still-valid
declaration apply again; it does not bring back a withdrawn approval or an old pin.

## When not to declare a price

The rates are meant to be **upper bounds** (FR-038): the highest input rate the
connection can bill, including cache writes, with no cache discount; and an output rate
that covers reasoning tokens. The gateway cannot check that. Do not declare a price
when:

- the provider bills long-context or priority tiers, minimums, taxes, per-request
  fees, provider-side tools or search, images or audio, and your two rates cannot
  bound them (FR-039);
- reasoning is billed beyond `max_output_tokens`;
- the connection is OpenRouter: **prices cannot be declared for an OpenRouter route in
  this version.** OpenRouter routes inside its own infrastructure and its providers
  charge different rates, so one pair of rates cannot be shown to bound the bill.
  Unpriced OpenRouter inference is unaffected;
- you cannot say what you are paying.

**Zero.** A rate of `"0"` means there is no per-token charge. It is accepted only for
an approved native Ollama connection, local or remote, and not for an Ollama cloud
model. It must be declared: **a missing price is never read as zero**, and a pin that
asks for money enforcement on a connection with no declaration is refused.

## Limits you accept

- **A changed billing account may not be noticed.** The gateway does not fingerprint
  credential values and looks up no billing account. If you replace a credential with
  one that belongs to another account, plan or set of commercial terms, nothing tells
  the gateway; **declare again whenever the account, plan or negotiated terms behind a
  connection change.**
- **A declaration does not guard against overshoot.** A failed, timed-out or cancelled
  call can still be billed; usage can be unknown (native Ollama always reports
  `unknown`); the input size is the caller's estimate; one gateway request is not
  necessarily one billed inference.
- **It expires.** A pin is refused if the declaration would end before the pin does.
  Declare again before `valid_until`.
- **A pin keeps what it was issued with.** Changing or withdrawing a declaration does
  not alter a pin already issued.
- **The list of currencies is maintained by hand.** A real code that is not listed is
  refused until the list is updated.

## Errors a pin request can return

All 422, all naming `price_currency`, none sends anything to a provider: `invalid_request`
(not a recognized code), `price_not_declared` (no declaration for this connection,
route and current routing), `price_currency_mismatch`, and `price_expires_too_soon`.

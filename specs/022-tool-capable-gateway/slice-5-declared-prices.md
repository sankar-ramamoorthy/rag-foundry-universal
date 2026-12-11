# Slice 5: declared prices and money limits

**Status: specification for owner review, 2026-12-11. Nothing is implemented, and
nothing will be until the owner approves this specification.** Part of #516, spec
022 (Phase 6, workstream A). Plan and tasks: [plan.md](plan.md), [tasks.md](tasks.md).
Baseline: main at c1f6b8a (slice 4 merged, PR #529). Builds on
[slice 1](slice-1-control-plane.md) (settings, pins, admin route) and reads the
usage rules of [slice 4](slice-4-native-ollama.md); read them first. The
requirements this slice implements are FR-034 to FR-039 and acceptance 10 and 15 of
[spec.md](spec.md); this document states how, adds the decisions it needs, and
changes no requirement.

## Scope

Declared prices, held by the gateway and stated in the pin, so the calling runtime
can enforce its own money budget:

- an administrator declares a price (admin settings route);
- a pin request that names `price_currency` is checked against it, refused with
  nothing sent when it cannot be honoured (FR-036), and otherwise carries the price
  in the pin and states it in the pin reply (FR-003, FR-037);
- a pin request that names no currency behaves exactly as it does today.

Not in this slice: **any money arithmetic or enforcement in the gateway.** The
runtime owns every cumulative budget (spec, Boundaries); the gateway does not
compute a call's cost, count spend, stop a run at a ceiling or put a cost in a
reply. Also not: capture, privacy checks and explicit cancellation (slice 6),
currency conversion (FR-036), the model library's price table (FR-034), a price
lookup of any kind (FR-040), streaming, live inference, provider spending,
deployment, container recreation, product integration, and any change to Ask.

## What is already in place (no change needed)

- Error codes `price_not_declared`, `price_currency_mismatch` and
  `price_expires_too_soon` (all 422) exist in `errors.py`.
- `pins.issue` already takes `price_currency` and refuses it with 422
  `unsupported_setting` ("money enforcement is not available yet"); the pin reply
  already has a `price` member, always `null`; `routes._PIN_FIELDS` already accepts
  `price_currency`. This slice replaces that refusal.
- The settings file, its lock, atomic whole-update validation (FR-055), the admin
  route and the rule that a change applies to pins issued afterwards (FR-020).
- The 4,096-byte pin limit with its refusal (FR-049). Measured on main: the
  worst-case pin of acceptance 15 (longest names, every setting at its largest
  value) is **1,602 bytes**, so a price of about 150 bytes fits with room. The test
  that proves it is extended to include a price.
- Usage labelling that never pretends: usage is `provider` only when both totals are
  known (FR-015), and native Ollama is always `unknown` (slice 4, D6).

## The caution this slice is built around

**One outbound gateway request is not one billed inference, and a rate is not a
bill.** The gateway sends one request per call and never retries (FR-008), but what a provider bills for it can differ from `rate × tokens` in ways
the gateway cannot see. The slice's answer is not to model them but to be honest
about what a declaration is: an administrator's statement of an **upper bound**
(FR-038), carried to the runtime unchanged, with the limits stated where the
runtime and the operator read them.

| What can make the bill differ | What this slice does about it |
| --- | --- |
| OpenRouter routes inside its own infrastructure: the model route names no provider, and providers charge different rates. The gateway already fixes `allow_fallbacks: false` and `require_parameters: true` (slice 3), so one provider is tried, but which one is not the gateway's choice | A declaration for an OpenRouter route must be the highest rate any provider that can serve it may charge. The gateway cannot check that. Decision P9 asks whether to allow the declaration at all in V1 |
| Cache writes, long-context and priority tiers, minimums, taxes, per-request fees, provider-side tools or search, images, audio (FR-039) | Not modelled. The input rate is the highest input rate including cache writes (FR-038). If the rates cannot bound what a connection bills, no price should be declared (FR-039): operator guidance, below |
| Reasoning tokens billed beyond the output bound | The output rate covers reasoning tokens (FR-038). If a provider bills reasoning beyond `max_output_tokens`, no price should be declared |
| A failed, timed-out or cancelled call can still be billed | Unchanged: the reply says `provider_attempt` (`not_sent` is the only value that guarantees nothing was sent). The runtime's conservative charge for an attempted call is its own |
| Usage unknown (native Ollama always; any route when a total is missing) | Unchanged (FR-015). The pin gives the runtime the rates and the output bound; what it charges for an unknown call is its own conservative rule. PA-05 item 3 measures that effect and is not run here |
| A declaration can be wrong or out of date | A declaration expires (P4); a pin is refused if the declaration would end before the pin does (FR-036); the pin keeps the price it was issued with (FR-020) |
| The gateway's own clock | The declaration date is the gateway's, never the caller's (P4) |

**The runtime must read a priced pin as a ceiling per token, not a quote.** That
sentence goes into the operator guidance and into the pin reply's documentation.

## Design

New module `llm_service/src/gateway/prices.py` (validation, storage format, lookup,
the claim) and small changes to `settings.py`, `pins.py` and `routes.py`. Nothing
under `src/core` or `src/api` changes, and the gateway still never imports the
model library's cost functions.

### A declaration

Held in `settings.json` as a new list `prices`. A settings file without the key
means no declarations (it is a version-1 file that predates the slice, and "no price"
is the safe reading); a file whose `prices` is present but malformed is unreadable
and refuses service, exactly like a malformed ceiling (the existing fail-closed
rule).

| Field | Rule |
| --- | --- |
| `kind` | `alias`, `endpoint` or `provider`, the identity kind of the approval it prices (same set as approvals) |
| `name` | The alias, endpoint or provider prefix, as in the approval |
| `route` | The resolved model route a pin would carry (`claims.route`, for example `openai/gpt-4o`); at most 256 printable ASCII characters (as pins) |
| `currency` | Three upper-case letters from a fixed built-in list of ISO 4217 codes (P2). No conversion, ever |
| `input_per_million` | Decimal string (P3): the highest input rate, including cache writes |
| `output_per_million` | Decimal string: the output rate, covering reasoning tokens |
| `declared_at` | Set by the gateway when the declaration is stored, UTC, whole seconds. Never taken from the caller |
| `valid_until` | UTC time (P4) supplied by the administrator |
| `provider`, `address` | Copied by the gateway from the connection's approval at declaration time: the declaration applies only while the connection resolves to the same provider and address (FR-045, P1) |

A declaration is for **one connection and one model route** (FR-034). For an alias
that is one route; for an endpoint or a provider prefix each model needs its own.
Repointing an alias to another model, or changing a connection's provider or
address, leaves the old declaration unused: the new route is `price_not_declared`.
At most 256 declarations are held (bounds the file).

### The admin route

`PUT /v1/gateway/admin/settings` gains a `prices` key (admin secret only, as every
settings change). It is checked and applied with everything else in the update as a
whole, atomically (FR-055):

```json
{"prices": {
   "declare": [{"kind": "alias", "name": "...", "model": "openai/gpt-4o",
                "currency": "USD", "input_per_million": "5.00",
                "output_per_million": "15.00",
                "valid_until": "2027-03-01T00:00:00Z"}],
   "withdraw": [{"kind": "alias", "name": "...", "model": "openai/gpt-4o"}]}}
```

- `model` is the route string; the stored field is `route`.
- The connection must be currently approved and its route resolvable (else 422
  `invalid_request` naming the entry, as the approval checks do); a declaration for
  something that cannot be pinned is refused, not stored.
- Declaring a key that already exists replaces it (new `declared_at`); withdrawing
  one that does not exist is `invalid_request`, as for approvals.
- Every invalid part names its field (`prices.declare[0].currency`, ...) and changes
  nothing. A key in `declare` and `withdraw` of the same update, or the same key
  twice in `declare`, is refused.
- The reply (the settings view) shows the declarations: rates are not secret, and the
  administrator needs to see what is in force. It shows `kind`, `name`, `route`,
  `currency`, the two rates, `declared_at`, `valid_until`; not the stored address.

### The pin

A pin request with no `price_currency`: unchanged (`price` is `null` in the reply and
absent from the claims). With `price_currency`, after the approval and bounds checks
already made, in this order, each a 422 naming `price_currency` and sending nothing:

1. the value is not three upper-case letters from the list → `invalid_request`;
2. no declaration for this connection, route and provider/address →
   `price_not_declared`;
3. the declaration's currency differs → `price_currency_mismatch` (no conversion);
4. the declaration's `valid_until` is earlier than the pin's `expires_at` →
   `price_expires_too_soon`. A `valid_until` equal to `expires_at` is accepted. The
   pin's life is `run_seconds` plus 60 seconds, so a declaration must outlast the
   run and its margin.

The pin then carries the price in a new compact claim `pr`
(`{"c": currency, "i": input, "o": output, "u": valid_until_epoch}`) inside the signed
payload, and `verify` returns it in `PinClaims.price`. The pin reply's `price` is
`{currency, input_per_million, output_per_million, valid_until}`, rates as the
decimal strings declared (FR-037, the agreed names), with `valid_until` in
RFC 3339 UTC. Price changes and withdrawals after issue never alter an issued pin
(acceptance 10); revocation by withdrawing the approval still stops it (FR-027).

### The call

Unchanged. The call path does not read the price, computes no cost, adds nothing to a
reply, and makes no request for one. The price is in the pin so the runtime can read
it before a call, and for no other purpose.

### The limits reply

Unchanged in this slice (P7).

## Owner decisions needed

Each has a recommendation. They are listed so the specification can be approved or
corrected in one pass; none is taken until the owner decides.

- **P1. What a declaration is bound to.** Recommended: the identity kind, name and
  resolved route, **and** the provider and address of the connection's approval at
  the time (FR-045's rule applied to prices). A declaration whose connection now
  resolves elsewhere is not used and not deleted.
- **P2. Currency.** Recommended: a fixed built-in list of ISO 4217 alphabetic codes in
  `prices.py` (currently active currencies; no fund, metal or test codes), checked
  exactly (upper case). Alternative: any three upper-case letters. The list is
  maintained by hand; an unlisted but real code is an `invalid_request` until added.
- **P3. Rate format.** Recommended: a JSON **string** of plain digits with an optional
  fraction (`0|[1-9][0-9]{0,8}`, then `.` and 1 to 6 digits), so no float ever carries
  a rate (a JSON number is refused), compared with `decimal.Decimal`, stored and
  replied verbatim. Zero is allowed for either rate (P8). At most 1,000,000,000 per
  million tokens.
- **P4. Validity.** Recommended: `valid_until` is an RFC 3339 UTC timestamp with a `Z`,
  in the future when declared and at most 400 days after it (a price cannot be
  declared as permanent); `declared_at` is the gateway's clock. Alternative: date
  only. The 400 days is a staleness bound, not a pricing fact.
- **P5. Declaration shape.** Recommended: the `prices.declare` / `prices.withdraw`
  update above, at most 256 declarations held.
- **P6. No cost in the gateway.** Recommended: as written under "The call". Alternative
  (not recommended): the pin reply also states a worst-case call cost for given input
  bytes. That needs a bytes-to-tokens assumption the gateway does not have (no
  tokenizer, FR-040).
- **P7. Limits reply.** Recommended unchanged: the runtime learns a model is not priced
  from the pin refusal. Alternative: list which routes of each approved alias are
  priced, which cannot be done for endpoints and providers (any model).
- **P8. A zero price for local inference.** Recommended: allowed, and an explicit
  declaration; nothing is assumed free, so a local Ollama is priced only when the
  administrator declares `0` and `0`. This is what lets a runtime enforce a money
  ceiling across a run that includes local calls (slice 4 carried this forward).
- **P9. OpenRouter.** Options: (a) allow a declaration, with the guidance above that it
  must be the highest rate of any provider that may serve the route; (b) refuse
  declarations for `openrouter` routes in V1 until live validation shows how
  OpenRouter bills. Recommended: (a) with the limitation stated in the settings
  reply for that route (`"upper_bound_unverifiable": true`), since an administrator
  who wants a ceiling on a hosted router can declare a deliberately high rate, and
  refusing would remove money enforcement for it entirely; (b) if the owner prefers
  the more conservative position. Neither verifies OpenRouter's billing live.

## Acceptance criteria (offline, loopback mocks, no live inference)

Numbers are this slice's; they refine the spec's acceptance 10 and 15.

1. **Declare and view.** A valid declaration through the admin route is stored,
   shown in the settings reply with every field above and not the address, and
   survives a reload. The caller token is refused on the route.
2. **Whole-update atomicity.** Each invalid part (currency not on the list, lower
   case, a JSON number as a rate, a rate with seven fraction digits, a negative or
   exponent rate, a rate above the maximum, `valid_until` in the past, beyond 400
   days, not UTC, a route over 256 characters, an unapproved or unknown connection,
   the same key twice, a withdrawal of nothing, the 257th declaration) is a 422
   naming its field, and a valid declaration in the same update is not stored.
3. **Fail closed.** A settings file with a malformed `prices` refuses service
   (503 `gateway_unavailable`) and nothing falls back to "no prices". A file without
   `prices` loads as none.
4. **No currency, no change.** A pin request without `price_currency` is exactly as
   before: `price` is null in the reply, absent in the claims; every existing test
   that does not name a currency passes unchanged.
5. **Priced pin.** With a matching declaration, the pin reply states currency, both
   rates (as the declared strings), `valid_until` and the output bound; the verified
   claims carry the same; the pin round-trips signature and verification.
6. **The refusals.** Not a currency value (not text, lower case, unlisted) →
   `invalid_request`; no declaration (also: another route of the same alias, another
   alias on the same model) → `price_not_declared`; another currency →
   `price_currency_mismatch`; `valid_until` one second before `expires_at` →
   `price_expires_too_soon`, equal to it → accepted. Each names `price_currency`
   and sends nothing: the mock provider receives no request.
7. **Fixed in the pin.** After issue, redeclaring with other rates, withdrawing the
   price, or letting the declaration expire does not change the issued pin's claims
   or its reply; a new pin sees the new price (or is refused).
8. **A different connection is not priced.** Repointing an alias to another model,
   and re-approving a connection at another address, each make the old declaration
   unused (`price_not_declared`), and re-approving it at the original address uses
   it again.
9. **Size.** The worst-case pin (longest names, every setting at its maximum, the
   largest valid price) is at most 4,096 bytes, measured and recorded; a price never
   makes a pin that fits without one unable to be issued (the 1,602 bytes plus the
   price claim stays far below the limit); the existing "too large" refusal still
   applies.
10. **No money in a call.** A completion on a priced pin sends the same request to the
    mock and returns the same reply as on an unpriced pin: no cost, no price, no
    extra field; the gateway reads no price during a call and makes no request to
    look one up. A structural test fails if any gateway module imports or calls the
    model library's cost or price-table functions (FR-034).
11. **Exact numbers.** Rates come back exactly as declared (`0.000001`, `0`,
    `999999999.999999`, `5.00` with its trailing zeros), never through a float.
12. **Nothing leaks.** No credential, no address and no declaration appears in a log
    line beyond the existing pin line; nothing in a pin reply other than the agreed
    members.
13. **Zero.** `0` and `0` is a valid declaration, is stated in the pin reply as
    `"0"` and `"0"`, and a pin on a local Ollama with `price_currency` succeeds when
    it is declared and is `price_not_declared` when it is not.
14. **Regression.** All slice 1 to 4 gateway tests pass untouched except the one test
    that asserts `price_currency` is `unsupported_setting` (the behavior this slice
    replaces), which is rewritten and justified in the verification record.

## Operator guidance (a DOCS page, written with the slice)

How to declare a price that is safe to be read as a ceiling: the highest input rate
that connection can bill including cache writes; an output rate that covers
reasoning; do not declare a price when long-context or priority tiers, per-request
fees, provider-side tools, minimums or taxes apply and the rates cannot bound them;
for a router (OpenRouter) the highest rate of any provider that may serve the route;
re-declare before `valid_until`; a declaration does not guarantee against overshoot
(failed or cancelled calls, unknown usage, an estimate of input size); and that the
gateway enforces nothing, the runtime does. It links FR-034 to FR-039 and this page.

## Not decided here, carried forward

- Live billing behavior of any provider: nothing in this slice runs against a real
  provider or spends money.
- Cumulative token and money enforcement, and what the runtime charges for an
  unknown-usage or failed call (the runtime's, PA-05 item 3).
- Capture, privacy checks, explicit cancellation (slice 6).
- A price-expiry warning to the operator, and automatic re-declaration: not in V1.

# Slice 5: declared prices and money limits

**Status: approved by the owner on 2026-12-11 (P1 to P9, with clarifications C1 to
C6, below). Implementation is authorized under #516, test first, S5-1 to S5-4, with
no merge of the implementation until the owner accepts it.** Part of #516, spec 022 (Phase 6, workstream
A). Plan and tasks: [plan.md](plan.md), [tasks.md](tasks.md). Baseline: main at
c1f6b8a (slice 4 merged, PR #529). Builds on [slice 1](slice-1-control-plane.md)
(settings, pins, admin route) and reads the usage rules of
[slice 4](slice-4-native-ollama.md). The requirements this slice implements are
FR-034 to FR-039 and acceptance 10 and 15 of [spec.md](spec.md) (Contract B). Where
this document goes beyond or differs from them it says so, in one place:
[Differences from Contract B](#differences-from-contract-b).

## Scope

Declared prices, held by the gateway and stated in the pin, so the calling runtime
can plan and enforce its own money budget:

- an administrator declares a price (the existing admin settings route);
- a pin request that names `price_currency` is checked against it, refused with
  nothing sent when it cannot be honoured (FR-036), and otherwise carries the price in
  the pin and states it in the pin reply (FR-003, FR-037);
- a pin request that names no currency behaves exactly as it does today.

Not in this slice: **any money arithmetic or enforcement in the gateway.** The gateway
does not compute a call's cost, count spend, stop a run at a ceiling or put a cost in
a reply. Also not: PeriAgent's monetary reservation and reconciliation (PA-05, the
runtime's), capture, privacy checks and explicit cancellation (slice 6), currency
conversion (FR-036), the model library's price table (FR-034), a price lookup of any
kind (FR-040), streaming, live inference, provider spending, deployment, container
recreation, product integration, and any change to Ask.

## Final owner decisions and clarifications (2026-12-11)

P1 to P9 are accepted as recommended below, including P8a and P9 Option A, with these
clarifications, each of which is written into the sections it concerns and into the
acceptance criteria.

| # | Clarification | Where |
| --- | --- | --- |
| C1 | Zero-price eligibility is judged by the **resolved provider**, not by the stored `kind` (which is `alias`, `endpoint` or `provider`). An explicit zero is permitted for an approved native Ollama connection, local or remote, whatever its identity kind; either zero rate is refused for every non-Ollama hosted provider in V1; Ollama Cloud stays deferred; a missing price never implies zero | P8, persisted structure, validation |
| C2 | The fingerprint and credential-rotation semantics are accepted as they are, and **a credential replacement that changes the billing account or commercial terms may not be detectable**: the administrator must re-declare when either changes. Credential values are not fingerprinted and no billing-account discovery is added | P1, operator guidance |
| C3 | `prices.declare` and `prices.withdraw` live in the existing settings update and are validated against the **proposed resulting settings snapshot**, so an approval and its price can be made in one update; an invalid price rolls back every accompanying change; a declaration for a connection whose approval the same update withdraws is refused; withdrawal by stored identity stays available for expired, unapproved, removed or unresolvable connections; one registry snapshot serves the whole operation; duplicate withdrawal keys and status precedence are defined | Administrative update |
| C4 | Restoring the original routing may make a still-valid, unwithdrawn declaration applicable again. That never resurrects a revoked pin, restores a revoked approval or bypasses an approval identifier: **pricing is not authorization** | P1, criterion 8 |
| C5 | Timestamps are exact UTC. The `pr` example is corrected (1803859200 is 2027-03-01T00:00:00Z; 1798675200 is 2026-12-31T00:00:00Z), the stored declaration, the signed claim and the pin reply round-trip exactly, and verification enforces the claim's semantic invariants, including that its validity covers the pin's expiry, not only field types | Pin claim, criteria 5, 17 |
| C6 | Administrative input and the persisted file are validated by the same rules, structural and semantic; malformed or semantically invalid stored pricing fails closed; an expired but otherwise valid declaration is neither malformed nor hidden | Persisted structure, criterion 3 |

The other final decisions:

- **P2:** a fixed recognized ISO 4217 allowlist excluding the documented non-currency
  and fund codes, with its source and effective date recorded (below). No runtime
  lookup; no conversion.
- **P3:** exact bounded decimal strings, preserved as written.
- **P4:** at most 400 days; the declaration must cover the whole pin lifetime.
- **P5:** accepted with C3. **P6, P7:** accepted as written.
- **P9:** Option A. No OpenRouter declarations or priced pins in V1; unpriced
  OpenRouter inference remains supported.
- **The parent specification is updated, not contradicted.** The normative requirements
  FR-034 to FR-039, the acceptance items 10 and 15, the pin reply names and the
  slice-5 statements in [spec.md](spec.md) are rewritten to match this document, in
  the documentation commit that precedes any production change (S5-0). The
  [differences](#differences-from-contract-b) are then differences from the contract as
  it stood when the slice was proposed.
- **A pricing declaration remains an administrator's assumption**, not a provider
  quote, an independently verified rate or an absolute spending guarantee.

## What a declaration is, and what it is not

**A declaration is an administrator's pricing assumption.** It is not a provider
quote, and not a guaranteed upper bound unless the provider's billing semantics
actually support that claim. FR-038 asks the administrator to declare rates that are
upper bounds; the gateway cannot check that, and nothing in the pin, the reply or the
documentation says that it did. The pin states what was assumed, in whose currency
and until when; what it means for a budget is the runtime's to decide.

### Separation from PeriAgent's PA-05

| The gateway (this slice) | PeriAgent (PA-05, not here) |
| --- | --- |
| Holds the administrator's two rates, currency and validity, for one connection and route | Decides whether a priced model is eligible for a monetary-budget-controlled investigation, and what it does when none is |
| Checks, when a pin is requested, that a declaration exists, matches the currency and outlasts the pin; refuses otherwise with nothing sent | Reserves money before a call and reconciles after it |
| States the rates, currency, validity and the output bound in the pin reply, fixed for that pin | Estimates input size (the gateway has no tokenizer), and charges conservatively for a call whose usage is unknown, failed, cancelled or possibly sent |
| Reports usage after a call with its honest label (`provider` or `unknown`) | Reads usage, applies the rates, keeps cumulative totals and enforces the ceiling |
| Computes no cost, keeps no running total, adds nothing to a completion reply | Owns every cumulative budget (spec, Boundaries) |

Nothing in the pin needs PeriAgent's policy to change, and nothing in PeriAgent's
policy needs the gateway to learn it.

### Why a rate is not a bill

One outbound gateway request is not one billed inference, and a rate is not a bill.
The gateway makes one request per call and never retries (FR-008), but what a provider
bills for it can differ from `rate × tokens` in ways the gateway cannot see.

| What can make the bill differ | What this slice does about it |
| --- | --- |
| OpenRouter routes inside its own infrastructure: the route names no provider, providers charge different rates (the gateway fixes `allow_fallbacks: false` and `require_parameters: true`, slice 3, so one provider is tried, but which is not the gateway's choice) | P9: no price can be declared for an OpenRouter route in V1. Unpriced OpenRouter inference is unchanged |
| Cache writes, long-context and priority tiers, minimums, taxes, per-request fees, provider-side tools or search, images, audio (FR-039) | Not modelled. The administrator should not declare a price a rate cannot bound (FR-039); operator guidance, below |
| Reasoning tokens billed beyond the output bound | The output rate should cover reasoning tokens (FR-038). If a provider bills reasoning beyond `max_output_tokens`, no price should be declared |
| A failed, timed-out or cancelled call can still be billed | Unchanged: the reply says `provider_attempt`; only `not_sent` guarantees nothing was sent (FR-009). The runtime's conservative charge is its own |
| Usage unknown (native Ollama always; any route when a total is missing) | Unchanged (FR-015). PA-05 item 3 measures the effect of conservative charging and is not run here |
| A declaration can be wrong or out of date | A declaration expires (P4); a pin is refused if the declaration would end before the pin does (FR-036); the pin keeps the assumption it was issued with (FR-020); a routing change makes it unused (P1) |
| The gateway's own clock | The declaration time is the gateway's, never the caller's |

## What is already in place (no change needed)

- Error codes `price_not_declared`, `price_currency_mismatch` and
  `price_expires_too_soon` (all 422) exist in `errors.py`. **No new code is added.**
- `pins.issue` already takes `price_currency` and refuses it with 422
  `unsupported_setting` ("money enforcement is not available yet"); the pin reply
  already has a `price` member, always `null`; `routes._PIN_FIELDS` already accepts
  `price_currency`. This slice replaces that refusal.
- The settings file, its lock, atomic whole-update validation (FR-055), the admin
  route and secret, and the rule that a change applies to pins issued afterwards
  (FR-020).
- The keyed routing fingerprint (FR-028, `connections.fingerprint_of`): provider,
  address without user or password, every header name, the value of every
  non-credential header, account selectors and an API version; credential values are
  left out, so rotating one does not change it. Its key is separate from the signing
  key (revoking pins does not change it).
- The 4,096-byte pin limit with its refusal (FR-049). Measured on main: the
  worst-case pin of acceptance 15 is **1,602 bytes**; the price claim adds about
  115, and the extended test records the new figure.
- Usage labelling that never pretends (FR-015); native Ollama is always `unknown`
  (slice 4, D6).

## Design

New module `llm_service/src/gateway/prices.py` (validation, the stored form, lookup,
the claim) and small changes to `settings.py`, `pins.py` and `routes.py`. Nothing
under `src/core` or `src/api` changes, and the gateway still never imports the
model library's cost functions.

### Persisted administrative price declaration

A new list `prices` in `settings.json` (the same file, lock, atomic write and
validate-before-write as ceilings and approvals). The settings version stays 1. A file
without the key means no declarations; a file whose `prices` is present but malformed
is unreadable and refuses service (503 `gateway_unavailable`), exactly like a
malformed ceiling. At most 256 declarations.

```json
"prices": [
  {
    "kind": "alias",
    "name": "openai-main",
    "route": "openai/gpt-4o",
    "provider": "openai",
    "fingerprint": "9f2c...64 hex characters...",
    "currency": "USD",
    "input_per_million": "5.00",
    "output_per_million": "15.00",
    "declared_at": "2026-12-11T20:00:00Z",
    "valid_until": "2027-03-01T00:00:00Z"
  }
]
```

| Field | Rule |
| --- | --- |
| `kind`, `name` | The connection's **identity** as for approvals: `kind` is `alias`, `endpoint` or `provider` (never `ollama`), and `name` is its name |
| `route` | The resolved model route a pin would carry (`claims.route`), at most 256 printable ASCII characters. The key of a declaration is (`kind`, `name`, `route`): one declaration per key |
| `provider` | The connection's resolved provider at declaration time (`openai`, `ollama`, ...). Zero-price eligibility and the OpenRouter restriction are judged by it (C1, P9); the binding itself is the fingerprint |
| `fingerprint` | The connection's keyed routing fingerprint at declaration time (P1). Never shown in a reply or log |
| `currency` | A recognized uppercase ISO 4217 code (P2) |
| `input_per_million`, `output_per_million` | Exact decimal strings (P3) |
| `declared_at` | The gateway's UTC time when stored, whole seconds, `YYYY-MM-DDTHH:MM:SSZ`. Never from the caller |
| `valid_until` | UTC, same format, supplied by the administrator (P4) |

**One validator, two entrances (C6).** The same function checks an administrator's
declaration and each stored one, so they cannot drift apart: exactly these fields;
`kind` one of the three identity kinds; `name` and `route` printable ASCII within their
lengths; `provider` a supported provider; `fingerprint` 64 lower-case hex characters;
`currency` on the allowlist; both rates matching the rate pattern and bounds (P3);
timestamps in the exact format; `declared_at` earlier than `valid_until`;
`valid_until - declared_at` at most 400 days; **zero-price eligibility** (a zero rate
only where the provider is `ollama` and the route's model tag is not an Ollama cloud
tag, C1); **no OpenRouter provider** (P9); at most 256 entries and unique
(`kind`, `name`, `route`) keys. The file is checked as a whole on every read
(`_check_stored`); one failure refuses service (503 `gateway_unavailable`) and nothing
falls back to "no prices".

Only the administrator's input has the time-dependent checks (`valid_until` later than
now, and at most 400 days from now). A stored declaration whose `valid_until` has
passed is valid, not malformed: it stays in the view as `expired` until replaced or
withdrawn (C6).

### Administrative update: request and response

Reuses `PUT /v1/gateway/admin/settings` (admin secret only; the caller token is
refused), alongside ceilings, approvals and `local_ollama`, in one atomic update.
`prices` is added to the accepted update keys.

Request:

```json
{
  "prices": {
    "declare": [
      {
        "model": "openai-main",
        "currency": "USD",
        "input_per_million": "5.00",
        "output_per_million": "15.00",
        "valid_until": "2027-03-01T00:00:00Z"
      }
    ],
    "withdraw": [
      {"model": "groq-fast"},
      {"kind": "alias", "name": "old-alias", "route": "groq/llama-3.3-70b"}
    ]
  }
}
```

- `model` is the string a pin request would carry (an alias, `endpoint/model` or
  `provider/model`). The gateway resolves it exactly as a pin does, and stores the
  resulting `kind`, `name`, `route`, `provider` and fingerprint. The administrator
  cannot declare a price for something the gateway would not pin.
- A withdrawal names a declaration by `model` (resolved the same way) or **by its stored
  identity** (`kind`, `name`, `route`). The stored form needs no resolution, so it
  works for a declaration that is expired, whose connection is not approved, whose
  alias was removed, or that no longer resolves (C3).

**Atomic semantics (C3).**

1. The update is applied in the order the existing settings use, to a copy of the
   loaded settings: ceilings, approvals (withdrawals, then approvals), `local_ollama`,
   then `prices.withdraw`, then `prices.declare`.
2. Every `declare` is validated against that **resulting snapshot**: the connection must
   be approved in it. So a connection can be approved and priced in one update, and a
   declaration for a connection whose approval the same update withdraws is refused
   (422 `invalid_request`, field `prices.declare[i].model`, "is not approved").
3. **One registry snapshot** (`get_registry()` read once) resolves every `model` in the
   update and every status in the reply. No declaration is resolved against a registry
   that changed part-way.
4. Any invalid part (price or otherwise) raises before the write: nothing is stored,
   including any approval, ceiling or `local_ollama` change in the same update. The
   existing lock, atomic write and read-before-write are unchanged.
5. A key may appear once across `withdraw` and `declare` of one update. **Duplicate
   withdrawal keys are refused**, never merged: two entries that reduce to the same
   key, by `model`, by stored identity or one of each, are a 422 `invalid_request`
   naming the later entry (`prices.withdraw[j]`). A withdrawal of a key that is not
   held is `invalid_request` too, and a key in both `withdraw` and `declare` is
   refused. Declaring an existing key replaces it (new `declared_at` and
   fingerprint).
6. The connection must be approved in the resulting snapshot (step 2) and must not be an
   OpenRouter route or a zero rate on a non-Ollama provider (P9, P8a).
7. Every invalid part names its field (`prices.declare[0].currency`).

Response (the existing settings view, with `prices`): rates are not secret and the
administrator needs to see what is in force.

```json
{
  "ceilings": {"...": "unchanged"},
  "local_ollama": {"enabled": true},
  "approvals": ["...unchanged..."],
  "prices": [
    {
      "kind": "alias", "name": "openai-main", "route": "openai/gpt-4o",
      "provider": "openai", "currency": "USD",
      "input_per_million": "5.00", "output_per_million": "15.00",
      "declared_at": "2026-12-11T20:00:00Z", "valid_until": "2027-03-01T00:00:00Z",
      "status": "in_force"
    }
  ]
}
```

`status` is computed when the view is built, from one registry snapshot and the
current settings, so an administrator can see why a pin request would be refused. It
is the **first** of these that applies (precedence, top to bottom):

| Precedence | `status` | When | A pin request for it would be |
| --- | --- | --- | --- |
| 1 | `unresolvable` | The stored identity no longer resolves (alias removed, endpoint gone, provider unsupported) | `price_not_declared` |
| 2 | `not_approved` | The identity resolves but is not approved now | refused earlier, `connection_not_approved` (403) |
| 3 | `connection_changed` | The fingerprint differs from the stored one, or the alias now resolves to a different route | `price_not_declared` |
| 4 | `expired` | `valid_until` has passed | `price_expires_too_soon` |
| 5 | `in_force` | None of the above | priced, if the currency matches and the pin ends by `valid_until` |

The fingerprint is never shown. `status` is an addition to the view and is not part of
the pin contract. A declaration is never deleted by a status.

### Pin: price claim and validation

A pin request with no `price_currency` (absent or `null`) is exactly as today: `price`
is `null` in the reply and absent from the claims. With `price_currency`, after the
approval, bound and setting checks already made, the following are checked in this
order; each is a 422 naming `price_currency`, and none sends anything (pin issue never
contacts a provider):

| Step | Check | Refusal |
| --- | --- | --- |
| 1 | The value is a recognized uppercase ISO 4217 code (P2) | `invalid_request` |
| 2 | A declaration is held for (`kind`, `name`, `route`) whose stored fingerprint equals the connection's **current** fingerprint, and the provider is not OpenRouter | `price_not_declared` |
| 3 | The declaration's currency equals the requested one (no conversion) | `price_currency_mismatch` |
| 4 | `valid_until` is not earlier than the pin's `expires_at` (`run_seconds` plus 60 seconds from issue); equal is accepted | `price_expires_too_soon` |

A missing declaration is never read as a zero price (P8). Credential rotation does not
change the fingerprint, so does not affect step 2 (P1).

The pin carries the assumption in a compact claim in the signed payload and in
`PinClaims.price`:

```json
"pr": {"c": "USD", "i": "5.00", "o": "15.00", "u": 1803859200}
```

(`c` currency, `i` and `o` the rate strings exactly as declared, `u` the `valid_until`
as UTC epoch seconds: 1803859200 is 2027-03-01T00:00:00Z.) Times are compared as exact
whole UTC seconds, never as local or floating values, and the boundary is inclusive
(`u` equal to the pin's `exp` is accepted). **`verify` enforces the claim's semantic
invariants, not only its types**, and refuses a violation as `pin_invalid`: exactly the
four keys; `c` on the allowlist; `i` and `o` matching the rate pattern; `u` a whole
number (not a boolean) and **not earlier than the pin's own `exp`**; the pin's
provider is not OpenRouter; and a zero rate only where the pin's provider is `ollama`
(C1). The same parser turns the stored `valid_until` into `u` and `u` back into the
reply's string, so the three forms round-trip exactly (C5). The pin reply's `price`, with the agreed names
(Contract B), states the same, fixed in the pin:

```json
"price": {"currency": "USD", "input_per_million": "5.00",
          "output_per_million": "15.00", "valid_until": "2027-03-01T00:00:00Z"}
```

After issue, redeclaring, withdrawing, expiry or a routing change never alters an
issued pin, and the call path does not read the price (acceptance 10). Withdrawing
the approval still stops the pin (FR-027).

### The call

Unchanged. The call path does not read the price, computes no cost, adds nothing to a
reply and makes no request to look one up.

### The limits reply

Unchanged (P7).

## Decisions P1 to P9

Owner provisional positions (2026-12-11) are recorded as given. They are review
positions, not implementation authorization. For each: the owner's position, my
recommendation, the alternatives, the rationale and any difference from Contract B.

### P1. What a declaration is bound to

- **Owner position:** connection identity, model route and effective routing
  fingerprint; credential rotation alone must not invalidate pricing.
- **Recommendation:** adopt. The key is (`kind`, `name`, `route`) and the stored
  fingerprint must equal the connection's current fingerprint when a pin is issued.
- **Alternatives:** (a) identity and route only, which survives an address change and
  so could price a different service; (b) identity, route, provider and address (my
  first draft, FR-045's rule), which survives a changed non-credential header or API
  version that can change what is billed (an organization or project header, a tier
  header).
- **Rationale:** the fingerprint is the gateway's existing definition of "same
  routing", it already treats credential values as rotatable, and a price should follow
  the same boundary as a pin. Its key is separate from the signing key.
- **Consequences:** a change to the address, a non-credential header, an account
  selector or the API version makes the declaration `connection_changed` and pins
  `price_not_declared` until it is declared again; replacing the fingerprint key does
  the same. Rotating the API key or a `credential_headers` value does not. Nothing is
  deleted.
- **Limitation (C2, accepted).** Credential values are not fingerprinted, so replacing a
  credential with one that belongs to **another billing account or other commercial
  terms** (a different plan, a negotiated rate, another organization) may not be
  detectable. The administrator must re-declare when the applicable billing account or
  commercial terms change. The gateway adds no billing-account discovery and does not
  fingerprint credentials.
- **Restoration (C4, accepted).** Restoring the original routing makes a still-valid,
  unwithdrawn declaration `in_force` again. That does not resurrect a revoked pin (a
  pin records its approval identifier, FR-054), restore a revoked approval, or bypass
  approval: pricing is checked after approval, never instead of it.
- **Difference from Contract B:** FR-034 binds a declaration to "one connection and
  model route" and FR-045 binds approvals to provider and address. Binding to the
  fingerprint is stricter than both and adds no wire change.

### P2. Currency

- **Owner position:** recognized uppercase ISO 4217 currencies; no conversion.
- **Recommendation:** adopt, with a fixed list in `prices.py`. **Source and effective
  date:** ISO 4217 "List One" (current currency, fund and precious-metal codes) from
  the maintenance agency, SIX Financial Information, **published 2026-09-17**
  (`list-one.xml`, SHA-256 `33139b438657d1cee116ba737807ea71d19d6de4b90f799a09c56f0cc6a1b0ff`),
  fetched 2026-12-11. It holds 178 distinct codes; **23 are excluded** and **155
  allowed**. Excluded: the funds and indexed units `BOV`, `CHE`, `CHW`, `CLF`, `COU`,
  `MXV`, `USN`, `UYI`, `UYW`; the metals `XAG`, `XAU`, `XPD`, `XPT`; the test and
  "no currency" codes `XTS`, `XXX`; and the units of account and composite units `XAD`,
  `XBA`, `XBB`, `XBC`, `XBD`, `XDR`, `XSU`, `XUA`. (`XAF`, `XCD`, `XCG`, `XOF` and
  `XPF` are currencies and stay.) Exact match, so `usd` and ` USD` are refused. The
  implementation records the same source and date in `prices.py` and a test checks the
  count and every excluded code.
- **Alternatives:** any three uppercase letters (a typo becomes a currency nobody
  reconciles); a longer list that includes funds.
- **Rationale:** FR-034 says one ISO 4217 currency; a checked list catches typos at the
  admin route. The list is hand-maintained: a real code not yet listed is refused until
  added, and the owner reviews the list when implementation is authorized.
- **Difference from Contract B:** none (the list makes "ISO 4217" checkable).

### P3. Rates

- **Owner position:** exact decimal strings with explicit precision, magnitude and
  representation bounds.
- **Recommendation:** adopt.

| Bound | Rule |
| --- | --- |
| Type | A JSON string; a number, boolean, null or object is refused |
| Representation | `^(0\|[1-9][0-9]{0,8})(\.[0-9]{1,6})?$`: ASCII digits, no sign, no exponent, no whitespace, no thousands separators, no leading zeros, no trailing or bare dot |
| Magnitude | At most 999,999,999.999999 per 1,000,000 tokens |
| Precision | At most 6 fraction digits |
| Exactness | Stored and replied as written (`5.00` stays `5.00`); compared with `decimal.Decimal`, never `float` |
| Zero | `0` is valid (P8) |

- **Alternatives:** JSON numbers (binary floating point cannot hold `0.1`); rates
  per token (a number too small for exact decimal handling by most clients).
- **Rationale:** "per 1,000,000 tokens" and "decimal strings" are Contract B's; the
  bounds keep the pin small and make every rate round-trip exactly.
- **Difference from Contract B:** Contract B says decimals and "amounts as decimal
  strings"; the exact bounds are new.

### P4. Validity

- **Owner position:** accept the 400-day maximum; a declaration must remain valid for
  the entire issued pin lifetime; ordinary updates affect new pins, not existing pin
  snapshots.
- **Recommendation:** adopt. `valid_until` is UTC `YYYY-MM-DDTHH:MM:SSZ` (no offset, no
  fractions), later than now and at most 400 days (34,560,000 seconds) after the
  declaration; `declared_at` is the gateway's. A pin is issued only if
  `valid_until >= expires_at`. An expired declaration stays stored (status `expired`)
  until replaced or withdrawn.
- **Alternatives:** date only (ambiguous at the pin boundary); no maximum (a price
  declared as permanent).
- **Rationale:** 400 days is a staleness bound, not a pricing fact. Inclusive equality
  follows FR-036 ("ends before the pin would").
- **Difference from Contract B:** FR-034 requires a valid-until date and no maximum;
  the 400-day bound and the format are new. The equality case, unstated in FR-036, is
  accepted.

### P5. Administrative control plane

- **Owner position:** reuse the existing administrative control plane, authorization,
  atomic storage and locking; reviewer wants to see the update shape.
- **Recommendation:** the shape above (`prices.declare` / `prices.withdraw` in the
  existing settings update; `model` resolved as a pin resolves it; whole-update
  atomicity; the settings view gains `prices` with a computed `status`).
- **Alternatives:** a separate route `PUT /v1/gateway/admin/prices` (a second
  authorization and locking path, and no atomic change with an approval); naming
  `kind`, `name` and `route` in every declaration (the administrator would have to
  know the resolved route and could mis-state it).
- **Rationale:** no new surface; a price and the approval it depends on can change in
  one atomic update; resolving `model` the way a pin does means a declaration cannot
  exist for something the gateway would not pin.
- **Difference from Contract B:** Contract B says prices are changed through the admin
  route (FR-019) but defines no shape; the shape and the view's `status` are new and
  additive.

### P6. No cost in the gateway

- **Owner position:** no gateway cost computation, cumulative monetary accounting or
  budget enforcement.
- **Recommendation:** adopt, as under "The call".
- **Alternative (not recommended):** a worst-case call cost in the pin reply. It needs
  a bytes-to-tokens assumption the gateway does not have (no tokenizer, FR-040) and
  would be mistaken for a quote.
- **Difference from Contract B:** none (Boundaries).

### P7. Limits reply

- **Owner position:** unchanged.
- **Recommendation:** adopt. The runtime learns a model is not priced from the pin
  refusal.
- **Alternative:** list priced routes per approved alias; not possible for endpoints
  and providers (any model).
- **Difference from Contract B:** none (FR-052 lists no price).

### P8. Zero prices, and missing prices

- **Owner position:** explicit zero-price declarations for local Ollama permitted;
  missing pricing must not imply zero. **Final, with C1.**
- **Rule (C1).** Eligibility is judged by the **resolved provider**, because the stored
  `kind` is the identity kind (`alias`, `endpoint`, `provider`) and says nothing about
  the provider:
  - an approved native Ollama connection (provider `ollama`), **local or remote**, may
    declare `0` for either or both rates, whatever its identity kind;
  - **Ollama Cloud stays deferred**: a route whose model tag is `cloud` or ends
    `-cloud` (FR-026's test) is not eligible for a zero rate; a non-zero rate may be
    declared for it as for any assumption;
  - **either zero rate is refused for every non-Ollama hosted provider** in V1 (P8a)
    (`invalid_request`, field `prices.declare[i].input_per_million` or
    `.output_per_million`), also when it is read back from the settings file (C6) or
    from a pin (C5);
  - **a missing price never implies zero.** A pin with `price_currency` for a
    connection with no declaration is `price_not_declared`.
- A zero is stated in the pin reply as `"0"` (or the zero string as declared).
- **Alternatives for P8a:** allow zero on any provider (the administrator's assumption,
  as for any rate); a flag for free tiers.
- **Rationale:** a zero is what lets a runtime enforce a money ceiling across a run
  that includes local calls (slice 4 carried this forward); it must be a statement
  someone made, and only where "no per-token charge" is the usual fact.
- **Difference from Contract B:** FR-034 does not forbid zero; refusing it for
  non-Ollama providers and Ollama Cloud routes is new.

### P9. OpenRouter

- **Owner position:** prefer deferring OpenRouter eligibility for
  monetary-budget-controlled investigations unless a defensible upper-bound price can
  be represented by the existing two-rate declaration. Ordinary unpriced OpenRouter
  inference remains supported.
- **Final: Option A, defer (owner, 2026-12-11).** No OpenRouter declaration or priced pin in V1.
- **Recommendation: Option A, defer.** In V1 the gateway refuses to store a declaration
  for an OpenRouter route (422 `invalid_request`, field `prices.declare[i].model`, "price
  declarations are not supported for this provider in this version"), and a pin with
  `price_currency` on one is `price_not_declared` (step 2 also checks the provider).
  Unpriced OpenRouter pins and calls are unchanged.
- **Option B, administrator attestation:** accept a declaration only with an explicit
  field (for example `"acknowledges_router_pricing": true`), stored and shown in the
  view as an unverified bound. It encodes "defensible" as a flag the gateway cannot
  check.
- **Option C:** allow a plain declaration with guidance only.
- **Rationale:** the two-rate structure can hold a deliberately high pair, but
  nothing can establish that the pair bounds what OpenRouter's routing will bill, and a
  flag would let a pin read as bounded. Deferring loses nothing today (unpriced
  inference works) and B can be added later without changing the pin. If the owner has
  a defensible case for a specific route, B is the way to represent it.
- **Difference from Contract B:** FR-039 only advises that no price be declared when
  rates cannot bound what a connection bills. Refusing a whole provider is gateway
  enforcement the contract does not state. It uses no new error code and changes no
  member of the pin request or reply.

## Differences from Contract B

Everything here is additive or stricter; nothing changes a Contract B member, route,
status or error code.

| # | Where | Contract B (spec.md) | This slice |
| --- | --- | --- | --- |
| 1 | FR-035 | Until prices exist, `price_currency` is 422 `unsupported_setting` | Replaced: the pin is priced or refused with the FR-036 codes. The spec text is updated when implementation is authorized |
| 2 | FR-034, P1 | One connection and model route | Also the routing fingerprint (stricter than FR-034 and FR-045's provider and address) |
| 3 | FR-034, P3 | An input and an output rate as decimals | Exact string form, bounds, six fraction digits, magnitude limit |
| 4 | FR-034, P4 | A valid-until date | UTC second-precision string, at most 400 days; gateway-set `declared_at`; equal to pin expiry accepted |
| 5 | FR-034, P2 | One ISO 4217 currency | A fixed recognized list, exact uppercase |
| 6 | FR-019, P5 | Prices change through the admin route | The `prices.declare` / `prices.withdraw` shape; `status` in the view |
| 7 | FR-039, P9 | "No price should be declared" when rates cannot bound billing | OpenRouter routes cannot be priced in V1 |
| 8 | FR-034, P8, C1 | Silent on zero | Zero allowed for an approved native Ollama connection (local or remote); refused for every other provider and for Ollama cloud routes |
| 9 | FR-037, names | Pin reply `price` members listed | Same members; `valid_until` as RFC 3339 UTC (format not stated there) |
| 10 | FR-003 | The pin holds the price if money will be enforced | A compact `pr` claim; verified strictly |
| 11 | FR-052, P7 | Limits lists no price | Unchanged |
| 12 | Boundaries, P6 | Runtime owns cumulative budgets | Unchanged; the gateway adds no cost |
| 13 | FR-020, FR-055, C3 | A change applies to later pins; updates are atomic | Prices are validated against the resulting snapshot of the same update |
| 14 | FR-003, C5 | The pin holds the price | The claim's semantic invariants (validity covers `exp`, provider and zero rules) are enforced when a pin is verified |

**Resolution.** The owner asked that the parent specification not be left contradicting
the accepted decisions. FR-034 to FR-039, acceptance 10 and 15 and the names section of
[spec.md](spec.md) are rewritten in the documentation commit that precedes production
code (S5-0): this table then describes the changes, not a conflict.

The accepted error table (`price_not_declared`, `price_currency_mismatch`,
`price_expires_too_soon`, 422) is unchanged.

## Acceptance criteria (offline, loopback mocks, no live inference)

They refine the spec's acceptance 10 and 15 and carry C1 to C6. Each is a failing test
first.

1. **Declare and view.** A valid declaration through the admin route is stored, shown
   in the settings reply with every field above, with `status`, and not its
   fingerprint, and survives a reload. The caller token is refused on the route.
2. **Whole-update atomicity (C3).** Each invalid part (currency unlisted, lower case or
   padded; a JSON number or boolean as a rate; seven fraction digits, a sign, an
   exponent, a leading zero, ten integer digits; `valid_until` in the past, a second
   beyond 400 days, with an offset or fractions; a route over 256 characters; an
   unapproved or unresolvable connection; an OpenRouter route; a zero rate on a
   non-Ollama provider; the same key twice, or in both lists; a withdrawal of nothing;
   the 257th declaration) is a 422 naming its field, and **every** other change in the
   same update, valid prices, approvals, ceilings and `local_ollama` alike, is not
   stored.
3. **Fail closed and expired is not malformed (C6).** A settings file whose `prices` is
   malformed or semantically invalid refuses service (503 `gateway_unavailable`) and
   nothing falls back to "no prices": each of a missing field, an extra field, a bad
   currency, a bad rate, a bad timestamp, `declared_at` not before `valid_until`, a
   lifetime over 400 days, a duplicate key, an OpenRouter provider, a zero rate on a
   non-Ollama provider, a zero rate on an Ollama cloud route, more than 256 entries and
   a malformed fingerprint. A file without `prices` loads as none. A stored
   declaration whose `valid_until` has passed loads, and is shown as `expired`.
4. **No currency, no change.** A pin request without `price_currency` (absent or
   `null`) is exactly as before; every existing test that does not name a currency
   passes unchanged.
5. **Priced pin and exact times (C5).** With a matching declaration the pin reply
   states currency, both rates as declared, `valid_until` and the output bound; the
   verified claims carry the same. The declared `2027-03-01T00:00:00Z` becomes claim
   `u` = 1803859200 and returns as `2027-03-01T00:00:00Z`; `2026-12-31T00:00:00Z` is
   1798675200; a leap day and a year boundary round-trip.
6. **The refusals, in order.** Each names `price_currency` and sends nothing (the mock
   provider receives no request): not a recognized code → `invalid_request`; no
   declaration (also another route of the same alias, and another alias on the same
   model) → `price_not_declared`; another currency → `price_currency_mismatch`;
   `valid_until` one second before `expires_at` → `price_expires_too_soon`, equal to it
   → accepted. When two apply, the earlier step is reported.
7. **Fixed in the pin.** After issue, redeclaring with other rates, withdrawing, expiry
   or a routing change does not alter the issued pin's claims or reply; a new pin sees
   the new state.
8. **Binding and restoration (P1, C2, C4).** Each of these makes the declaration
   `connection_changed` and a new pin `price_not_declared`: another address, another
   non-credential header value, an added header, another account selector or API
   version, a replaced fingerprint key, an alias repointed to another model. Rotating
   the API key and rotating a `credential_headers` value keep it `in_force` and the pin
   priced. Restoring the original routing makes it `in_force` again, **and** a pin
   issued before the change is not revived by it, an approval that was withdrawn is not
   restored, and re-approving gives a new approval identifier, so pins from before the
   withdrawal stay refused while a new pin is priced. Pricing is never consulted
   instead of approval.
9. **Size.** The worst-case pin (longest names, every setting at its maximum, the
   largest valid price) is at most 4,096 bytes, measured and recorded; the existing
   "too large" refusal still applies.
10. **No money in a call.** A completion on a priced pin sends the same request and
    returns the same reply as on an unpriced pin: no cost, no price, no extra field; no
    request is made to look a price up. A structural test fails if any gateway module
    references the model library's cost or price-table functions (FR-034).
11. **Exact numbers.** Rates come back exactly as declared (`0.000001`, `0`, `5.00`,
    `999999999.999999`), never through a float.
12. **Nothing leaks.** No fingerprint, credential or address appears in the settings
    view, a pin reply, an error or a log line; the pin log line is unchanged.
13. **Zero (P8, P8a, C1).** `0` and `0` is accepted for an approved native Ollama
    connection of **each identity kind** (an alias, an endpoint and a provider
    prefix), local and remote, and stated as `"0"`, `"0"`; one zero rate alone is
    accepted; a pin with `price_currency` on it is priced when declared and
    `price_not_declared` when not (never zero); either zero rate is refused for every
    non-Ollama provider, and for an Ollama cloud-tag route.
14. **OpenRouter (P9).** A declaration for an OpenRouter route is refused; a pin with
    `price_currency` on one is `price_not_declared`; an unpriced OpenRouter pin and call
    are exactly as before.
15. **Validity (P4).** A declaration at exactly 400 days is accepted and one second
    beyond refused; an expired declaration stays in the view as `expired` and refuses
    pins with `price_expires_too_soon`.
16. **Regression.** All slice 1 to 4 gateway tests pass untouched except the test that
    asserts `price_currency` is `unsupported_setting`, which is rewritten and justified
    in the verification record.
17. **Signed-claim invariants (C5).** A correctly signed pin whose `pr` has an extra or
    missing key, a currency off the allowlist, a malformed rate, a non-integer or boolean
    `u`, a `u` one second before the pin's `exp`, an OpenRouter provider, or a zero rate
    on a non-Ollama provider is `pin_invalid` and sends nothing; a `u` equal to `exp` is
    accepted.
18. **One snapshot and atomic approval with price (C3).** A connection can be approved
    and priced in one update; an update that withdraws an approval and declares a price
    for the same connection is refused and changes nothing; a registry that changes
    between two resolutions of one update is not observed (the update uses the one
    snapshot); and an approval made in the same update as an invalid price is not kept.
19. **Withdrawal by stored identity (C3).** A declaration that is expired, whose
    connection is not approved, whose alias was removed or that no longer resolves is
    withdrawn by its stored `kind`, `name` and `route`. Two withdrawals that reduce to
    the same key (by `model`, by identity, or one of each) are refused naming the later
    entry; nothing is changed.
20. **Status precedence (C3).** A declaration that is at once unresolvable, unapproved,
    changed and expired shows `unresolvable`; each lower combination shows the highest
    row that applies (the table above); the pin refusal for each is the one the table
    names.
21. **The currency list (P2).** `prices.py` records the source (ISO 4217 List One, SIX
    Financial Information, published 2026-09-17) and its effective date; a test checks
    the 155 allowed codes, that each of the 23 excluded codes is refused, and that `XAF`,
    `XCD`, `XCG`, `XOF` and `XPF` are accepted.

## Operator guidance (a DOCS page, written with the slice)

What a declaration means and what it does not. Declare, for a connection and route,
the highest input rate that connection can bill including cache writes, and an output
rate that covers reasoning (FR-038). Do not declare a price when long-context or
priority tiers, per-request fees, provider-side tools, minimums or taxes apply and the
rates cannot bound them (FR-039). Router providers cannot be priced in V1. Re-declare
before `valid_until`, and after any routing change (the view says `connection_changed`).
**A credential replacement that changes the billing account or commercial terms may not
be detectable** (credential values are not fingerprinted, and the gateway discovers no
billing account): re-declare whenever the account, plan or negotiated terms behind a
connection change. A declaration is an administrator's assumption, not a provider
quote, an independently verified rate or an absolute spending guarantee: it does not
guard against failed or cancelled calls that are billed, unknown usage, or an
underestimated input; the gateway enforces nothing and the runtime reserves and
reconciles. It links FR-034 to FR-039 and this
page.

## Not decided here, carried forward

- Live billing behavior of any provider: nothing in this slice runs against a real
  provider or spends money.
- PA-05: eligibility rules, monetary reservation, reconciliation, and what is charged
  for an unknown-usage or failed call (the runtime's).
- OpenRouter eligibility beyond V1 (Option B), and any live validation of how it bills.
- Capture, privacy checks, explicit cancellation (slice 6).
- A price-expiry warning to the operator and automatic re-declaration: not in V1.

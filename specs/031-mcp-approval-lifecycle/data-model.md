# Data model: approval store (spec 031)

**Issue**: #604. Schema version 1. Implements FR-010 to FR-018. Anything not
listed here makes the whole store invalid (FR-012).

## Store

| Field | Type | Rule |
|---|---|---|
| `schema_version` | integer | exactly `1` |
| `revision` | integer | 0 or more; a writer adds 1 |
| `last_change_id` | UUID or null | the change that produced this content (FR-061) |
| `foundry_origin` | string | scheme, host and optional port only, as in spec 027 |
| `entries` | array of Entry | may be empty |

## Entry

| Field | Type | Rule |
|---|---|---|
| `alias` | string | non-empty, trimmed |
| `former_aliases` | array of string | aliases this entry held before; may be empty |
| `repo_id` | UUID | canonical lowercase form |
| `generation_id` | UUID | the approved snapshot |
| `commit_sha` | string or null | |
| `disclosure_destination` | string | non-empty |
| `capabilities` | array | `["content"]` or `["content", "structure"]` |
| `clients` | array of string or null | null means any client; never empty |
| `approved_at` | string | ISO 8601 |
| `state` | string | `active` or `revoked` |
| `revoked_at` | string or null | set exactly when `state` is `revoked` |

## Rules across entries

- One entry per `repo_id`. A revoked entry stays in the store.
- Every `alias` and `former_aliases` value is unique across the whole store, so
  an alias never comes to mean another repository (FR-018).

## Derived, never stored

**Effective scope** of a call: entries with `state = active`, whose `alias` is in
the registration's restriction if it has one, and whose `clients` is null or
contains the name the client reported.

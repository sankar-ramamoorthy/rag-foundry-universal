# Contract: reading the screening record (FR-015)

Additive and read-only. It grants nothing and no approval reads it (spec 031 is
unaffected).

## `GET /v1/product/repos/{repo_id}/screening?generation_id=<uuid>`

Amended in stage 5: `generation_id` is required, as on every other repository
route of the product API, and another generation is `409` `stale`.

`200` for a repository with a ready generation:

```json
{
  "repo_id": "<uuid>",
  "generation_id": "<uuid>",
  "screened": true,
  "record": {
    "policy_version": "1",
    "implementation_version": "1",
    "status": "completed_with_exclusions",
    "eligible": 412,
    "screened": 412,
    "withheld": {"credential_detected": 3},
    "not_eligible": {"not_text": 17},
    "reused": 0
  }
}
```

A generation without a record returns `"screened": false, "record": null`.
Errors follow the product API's existing codes for an unknown or unready
repository. Withheld paths are not repeated here; they are in the structural
summary (FR-011).

## `GET /v1/ingest/{ingestion_id}`

The existing response gains a nullable `screening` object with the same fields,
and a `reason` of `credential_detected` for a refused document.

---
title: "Repository identity change for addresses that hold a credential"
type: deployment-guide
status: accepted
date: 2026-12-25
tags: [security, ingestion, identity, mcp, issue-608, issue-609]
related:
  - "[Secret screening specification](/specs/026-secret-screening/spec.md)"
  - "[Remediating secrets already stored by ingestion](/DOCS/deployment/secret-remediation-runbook.md)"
  - "[Production Docker Compose Release Process](/DOCS/deployment/production-docker-compose.md)"
---

# Repository identity change for addresses that hold a credential

The #608 fix removes authentication material from a repository address before
anything is derived from it, stored or logged (spec 026 FR-016, FR-023 and
FR-024). A repository ID is derived from the address, so some IDs change. This
page says which, and what follows. It takes effect when the fix is deployed.

## Which repositories change ID

The ID changes only when the address contains something the fix removes.

| Address as submitted at ingestion | Repository ID |
| --- | --- |
| `https://host/owner/repo`, with or without `.git` | unchanged |
| `git@host:owner/repo`, `ssh://git@host/owner/repo` | unchanged (an SSH user name is kept) |
| A local path | unchanged |
| A query parameter that does not name a credential, such as `?ref=main` | unchanged |
| `https://token@host/...` or `https://user:password@host/...` | **changes** |
| `https://user@host/...` with no password, as some hosting services hand out | **changes** (an HTTP(S) user name is removed too, because it may be a token) |
| `ssh://user:password@host/...`, `user:password@host:path` | **changes** |
| A query or fragment parameter whose name contains `token`, `secret`, `passw`, `pwd`, `key`, `auth`, `sig` or `credential` | **changes** |

The new ID is the ID of the same address without the credential. Two
consequences:

- If that repository was also ingested once without the credential, the next
  ingestion with it becomes a new generation of **that** existing record.
- A repository re-ingested with a rotated token now keeps one ID. Before the
  fix, each token made a separate record, so there may be several old ones.

## What happens to existing records

Nothing is moved, re-keyed or deleted.

- The old record keeps its ID, generations and vectors, and stays listed,
  searchable and open to investigation.
- The stored row still holds the address **with** the credential. The API
  removes it when it reads the row. The database, its backups and older logs
  are unchanged.
- The next ingestion of the same address creates a second record under the new
  ID, so the repository appears twice under the same name. It is a full build:
  nothing is reused from the old record.
- That ingestion writes a warning naming the old ID and the new one.
- **The old record no longer receives new generations.** Its content goes stale
  while still being reported as ready.

**Historical repository IDs and approvals stay accessible.** Until the operator
deletes an old record, its ID keeps answering the repository list, search,
source reading and investigation requests, and an existing MCP approval of it
keeps serving its content. The fix does not revoke, expire or restrict any of
them.

## What happens to MCP approvals

An approval names one repository ID and one generation ID.

`still_current` compares the approved generation with the one Foundry currently
serves for **the same repository ID**. It refers to generation currency within a
repository identity, not to whether that identity has been superseded by another
record, such as the one created for the address without its credential. The only
trace of that relationship is the warning logged at ingestion.

- An approval of an old ID keeps working, and `open_repository` keeps reporting
  `still_current: true`, because the old record never gets a newer generation.
  **That answer no longer means the content is current.**
- The approval does not follow the repository to its new ID. The operator
  approves the new record separately, after checking it. Nothing approves it
  automatically.
- Deleting the old record makes the old approval unusable. Remove the entry and
  approve the new ID before relying on the tools again.

The same applies to anything else that saved the old ID, including
`permitted_repo_ids` lists sent by investigation clients.

## Historical remediation (#609)

The fix governs new ingestion and what the API returns. It does not clean what
is already stored. That stays with #609 and is done by the operator:

1. Rotate every credential that was ever part of a repository address. Removing
   stored copies does not undo exposure.
2. Ingest the repository again and check the new record.
3. Move approvals and saved repository IDs to the new ID.
4. Delete the old record (`DELETE /v1/repos/{old_id}`). This removes its rows
   and vectors from the live database.
5. Deal with database backups, container logs and captures that predate the
   fix. Deleting a record does not touch them.

Nothing on a deployed host has been checked, so how many records are affected,
if any, is not known.

## Rolling back

Reverting the fix restores the old derivation: an address with a credential
maps to the old ID again, and new ingestions store and log the credential
again. A record created under the new ID remains as a separate repository.

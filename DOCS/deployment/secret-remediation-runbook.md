---
title: "Remediating secrets already stored by ingestion"
type: deployment-guide
status: proposed
date: 2026-12-25
tags: [security, ingestion, credentials, issue-548, issue-608, issue-609]
related:
  - "[Spec 026, secret screening](/specs/026-secret-screening/spec.md)"
  - "[Model-service logs runbook](/DOCS/deployment/llm-credential-log-exposure.md)"
  - "[LLM provider-request capture](/DOCS/deployment/llm-provider-request-capture.md)"
---

# Remediating secrets already stored by ingestion

A proposed procedure for the repository owner (#609). It was written from the
code. **Nothing here has been run**, and no deployed data has been inspected.
Only the owner runs it. Spec 026 changes new ingestion only.

## Rules

- **Rotate first.** Deleting a copy does not undo a disclosure. Rotate any
  credential that may have been stored, then verify and revoke the old one.
- **Never print a value.** Record counts, identifiers, paths and locations.
- Assessment is read-only. Delete nothing until the assessment is written down
  and a backup decision is made.

## 1. Inventory

| Where | What it can hold |
|---|---|
| `ingestion_service.document_nodes` | file and document text, summaries, titles |
| `ingestion_service.declaration_blocks` | declaration entries from files |
| `ingestion_service.document_relationships` | labels and call-site metadata |
| `ingestion_service.vector_chunks`, legacy `vectors` | chunk text and metadata |
| `ingestion_service.vector_embeddings` | vectors only; derived from text |
| `ingestion_service.ingestion_requests` | repository address as given, error messages, structural summary |
| Old or failed generations | records and vectors that cleanup did not remove |
| Container logs | repository addresses, parser and provider errors |
| Provider-request captures, if ever enabled | full prompts with source text |
| Database dumps and backups | everything above, as of their date |
| Retained artifacts: raw evaluation captures, investigation run records, MCP and agent client transcripts, temporary clone directories left by a failed removal | source excerpts and addresses |
| External model providers | whatever was sent; cannot be deleted here |

The investigation runtime and client applications keep their own records outside
this repository.

## 2. Assess (read-only)

1. List repositories and generations, including failed ingestions, with dates.
2. Count ingestion records whose stored address has user information or a
   credential query parameter. Select identifiers only.
3. Once spec 026 exists, run its rules over stored text in a read-only mode that
   reports identifiers and categories. Until then, use an offline copy and a
   scanner that reports locations without values. No such tool is provided yet.
4. Check uploaded documents the same way.
5. Save logs before any rebuild (see the model-service logs runbook for why),
   restrict their permissions, and search them for the affected addresses.
6. List captures, dumps, backups and retained artifacts with their dates.

Write down counts, locations and which credentials to rotate.

## 3. Remediate

1. Rotate and revoke.
2. **Repository content:** ingest again with screening in force, or delete the
   repository (`DELETE /v1/repos/{repo_id}`), which removes its vectors, graph
   rows and ingestion records. Verify afterwards; superseded-generation cleanup
   is best effort.
3. **Credential-bearing address:** delete the repository and ingest the clean
   address. This gives a new repository identifier, so approvals and references
   for the old one no longer apply. Do not re-key rows by hand.
4. **Uploaded documents:** no supported route deletes one. Its vectors can be
   removed (`DELETE /v1/vectors/by-ingestion/{ingestion_id}`); its stored text
   remains until such a route exists.
5. **Logs, captures, artifacts, client transcripts:** remove or restrict.
6. **Backups:** decide per backup whether to delete it or keep it restricted
   until it expires. A restore brings the data back; record that.

## 4. Record

Date, what was assessed, what was found (counts and categories), what was rotated
and removed, what was kept and why, and what could not be removed.

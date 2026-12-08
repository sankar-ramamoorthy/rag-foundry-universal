---
title: "Handling credentials that may be in older model-service logs"
type: deployment-guide
status: proposed
date: 2026-12-08
tags: [security, logging, credentials, llm, issue-505]
related:
  - "[LLM Provider-Request Capture and Replay](/DOCS/deployment/llm-provider-request-capture.md)"
  - "[Production Docker Compose Release Process](/DOCS/deployment/production-docker-compose.md)"
---

# Handling credentials that may be in older model-service logs

A proposed procedure for the repository owner (#505). Nothing here has been run
on a deployed host. Only the owner rotates keys, deletes logs or recreates
containers.

## What an older `llm_service` could write

These were reproduced offline with made-up credentials.

| What | When it was logged |
|---|---|
| Questions, repository context, replies, summaries | Ordinary requests |
| Credentials sent in `extra_headers` | **Every request** to that endpoint |
| Any credential a provider echoed in an error message | Failed requests |

On successful requests, keys sent as `Authorization`, `x-api-key` or a query
parameter were not logged. An echoed credential was also returned to the
caller in the error reply. Whether any real provider echoed one is unknown
until the logs are checked. The committed `models.yaml` has no
`extra_headers`; check the file the host actually uses.

## Order matters

Rebuilding the service recreates its container, and with Docker's default log
driver that deletes the old container's logs. **Save the logs before the next
rebuild**, or you lose the way to tell which credentials were exposed.

1. Save the logs.
2. Deploy the fix. A key rotated before this can be logged again.
3. Count which credentials appear.
4. Rotate, then verify, then revoke.
5. Remove the logs.

## 1. Save the logs

On the host, in the repository directory:

```bash
umask 077
mkdir -p ~/llm-log-review
for s in llm_service rag_orchestrator ingestion_service; do
  docker compose logs --no-color --no-log-prefix "$s" > ~/llm-log-review/$s.log 2>&1
done
```

Add any rotated, shipped or backed-up copies, and logs pasted elsewhere. Treat
all of them as sensitive: they can hold repository code even with no key.

## 3. Count which credentials appear

This prints variable names and line counts, never values. Values are passed to
`grep` on standard input, so they do not appear in the process list.

```bash
cat ~/llm-log-review/*.log > ~/llm-log-review/all.txt
tr -d '\r' < .env |
  grep -E '^[A-Za-z0-9_]*(KEY|TOKEN|SECRET|PASSWORD)[A-Za-z0-9_]*=.{8,}' |
  while IFS='=' read -r name value; do
    value=${value#[\"\']}; value=${value%[\"\']}
    printf '%s: %s line(s)\n' "$name" \
      "$(printf '%s\n' "$value" | grep -c -F -f - ~/llm-log-review/all.txt)"
  done
```

It only knows credentials held in `.env` under those names. Check separately
for keys set in the shell, written directly in `models.yaml`, placed in
`extra_headers` under other names, or inside an `api_base` URL. A count of zero
does not rule out a masked, truncated or re-encoded copy.

## 4. Rotate

Rotate:

- every credential with a count above zero;
- every credential sent through `extra_headers`;
- **every provider key the service held**, if the logs were already lost, or
  were copied somewhere you cannot check.

For each: create the new key, update the host configuration, recreate the
service, confirm one request works, then revoke the old key. Check the
provider's usage records for activity you do not recognise. If you see any,
revoke first and restore service afterwards.

## 5. Remove the logs

After revocation: delete `~/llm-log-review`, remove the other copies found in
step 1, and recreate any container whose Docker logs still hold the old
output. Deleting files is not guaranteed to erase them from the disk, so
revocation, not deletion, is what ends the exposure.

Record only the variable names, counts, dates and what was rotated. Never
record values.

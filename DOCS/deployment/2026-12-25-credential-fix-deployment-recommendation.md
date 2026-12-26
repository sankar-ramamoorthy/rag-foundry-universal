---
title: "Deployment recommendation: repository address credential fix"
type: deployment-guide
status: draft
date: 2026-12-25
tags: [security, deployment, ingestion, issue-608, issue-609]
related:
  - "[Repository identity change](/DOCS/deployment/repository-address-identity-change.md)"
  - "[Production Docker Compose Release Process](/DOCS/deployment/production-docker-compose.md)"
  - "[Remediating secrets already stored by ingestion](/DOCS/deployment/secret-remediation-runbook.md)"
---

# Deployment recommendation: repository address credential fix

**Status: a recommendation. Nothing has been deployed, and this document
authorises nothing.** Only the repository owner deploys.

## Recommendation

Deploy `a65682e50c15a096301cb4478e2def6d0591af1d`, the merge of #610, as an ad
hoc refresh under the "Security/availability issue" case of the release
procedure. Suggested label: `prod-hotfix-2026-12-25-608`.

It is the smallest merged commit holding the fix, and all seven CI jobs passed
on it on `main`. The commits after it, up to `9b3b818`, change only documents.

The reason to do it early: until it is deployed, ingesting an address that holds
a credential stores it, logs it and returns it from the repository list.

## What changes on the host

The latest release record names `77ab11ca01f9e655e2fcafcbb3c3d780ee3ce3de` as
running. That was not checked on the host.

| Change from that commit | Effect |
| --- | --- |
| Four source files in `ingestion_service` (#610) | the fix |
| Root `pyproject.toml` and `uv.lock` gain GitPython as a development dependency | `rag_orchestrator` and `vector_store_service` install the development group, so their images now contain the package. Neither imports it, and neither has a `git` binary |
| Tests only, including one in `llm_service` | none at run time |

No database migration, no configuration change, and no re-ingestion, graph
rebuild or re-embedding is needed by the deployment itself.

`ingestion_service`, `rag_orchestrator` and `vector_store_service` were built at
this commit under temporary tags, and the ingestion image holds the new file.
They were not started as a stack.

## Before

1. Confirm no ingestion or investigation is running. Containers are recreated.
2. See which stored records hold a credential. The query is read-only and prints
   a count, never an address:

   ```bash
   docker exec ingestion-db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "
   SELECT count(*) FROM ingestion_service.ingestion_requests
   WHERE (ingestion_metadata->>'\''git_url'\'') ~* '\''^https?://[^/?#]*@|^ssh://[^/@?#]*:[^/?#]*@|^[^/@:]+:[^/]*@[^/]+:|[?#&][^=&#]*(token|secret|passw|pwd|key|auth|sig|credential)[^=&#]*='\''"'
   ```

   A count above zero means those repositories get a new ID at their next
   ingestion, and their old records and approvals need the steps in the
   [identity change page](/DOCS/deployment/repository-address-identity-change.md).
   Those credentials should be rotated now, whether or not this is deployed.

## Deploy

From the production checkout:

```bash
bash ../deploy-foundry.sh \
  a65682e50c15a096301cb4478e2def6d0591af1d prod-hotfix-2026-12-25-608
```

`deploy-foundry.sh` is the release helper kept beside the checkout. It runs the check and then deploys without pausing, rebuilds the React
UI and the investigation gate, and runs the integrated preflight. To look at the
check result first, run `scripts/prod-refresh.sh` with `--check` alone, as the
release procedure describes. PeriAgent does not change.

## After

```bash
curl -s http://127.0.0.1:8001/v1/repos |
  python3 -c 'import re,sys; print(len(re.findall(r"https?://[^/\"?#]*@", sys.stdin.read())))'
```

Expect `0`. Then run one Ask. Do not test with a real credential. An ingestion
with a made-up one, such as `https://made-up-token@github.com/<owner>/<repo>` for
a small public repository, shows the address stored without it. That creates a
repository record, so delete it afterwards if it was not already there.

## Rollback

```bash
bash ../deploy-foundry.sh \
  77ab11ca01f9e655e2fcafcbb3c3d780ee3ce3de rollback-2026-12-25
```

Rolling back restores the exposure: the list returns stored addresses as written,
and new ingestions store and log credentials again. A record created under a new
ID stays as a separate repository.

## What this does not do

It does not remove credentials already in the database, backups or logs (#609).
It is not secret screening of file content (#548).

It does not retire historical repository IDs. They and their MCP approvals stay
accessible until the operator deletes the old records, and `still_current: true`
for such an approval means only that its generation is the latest under that ID.
It does not mean the ID is still the one that receives new content.

## Later cleanup

The GitPython package in the two images above is an unnecessary dependency
expansion, recorded in #619. It does not hold back this deployment.

---
title: "ADR-064: migration-aware deployment"
type: adr
status: proposed
summary: "Services start only on their own migration head; the release script migrates only when asked, after a verified backup"
date: 2026-12-26
tags: [deployment, database, migrations, issue-191]
related:
  - "[Release process](/DOCS/deployment/production-docker-compose.md)"
---

# ADR-064: migration-aware deployment

## Context

The release script did not run or check migrations. Code has reached production
against an older schema, breaking two routes while every health check passed
(#191). The owner requires that incompatibility be detected, that incompatible
services not start, and that deployment not depend on remembering Alembic.

## Decision

1. **Exact head match.** `ingestion_service` and `vector_store_service` start only
   when the database's Alembic head equals the head of the migrations in their
   image. Behind and ahead are both refused.
2. **The release script checks before it builds**, and migrates only with
   `--migrate`. There is no one-shot migration service in Compose: an ordinary
   `up` never changes the schema.
3. **Every migration applied by the script is preceded by a backup that the
   script has read back.** There is no option to skip it.
4. **The script never downgrades or restores.** Both can lose data and stay the
   operator's commands, printed or documented.

## Consequences

- A release with a migration needs one flag and no separately remembered step.
- Rolling code back across a migration needs a downgrade or a restore, even when
  the older code would have coped with the newer schema. This is the price of an
  exact match; a declared compatible range would need a judgement per migration
  that nothing here can check.
- Downtime covers the backup and the upgrade. Zero-downtime deployment is out of
  scope.
- A developer must migrate after pulling a new migration; the refusal says how.
  The development Compose file mounts `migrations/` so the check follows the
  checkout.

## Alternatives

- **Migrate automatically on every deploy or `up`:** rejected in #191; schema
  changes would be a silent side effect.
- **Stay up but unready:** the service would still have to block every route;
  refusing to start does that with no per-route code.
- **Accept a database ahead of the code:** cheaper rollbacks, unchecked
  compatibility.

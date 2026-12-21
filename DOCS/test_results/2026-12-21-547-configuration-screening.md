---
title: "Configuration screening: evaluation (#547)"
date: 2026-12-21
type: test-result
status: current
summary: "Credential screening for configuration files was run over this repository's tracked files and the pinned Mealie corpus (1624c22). 29 files stored, 7 refused: 6 compose files holding literal credentials and 1 env file by name. No pyproject.toml, package.json or Dockerfile was refused. One false positive (a volume mount) was found, fixed and covered by a test. Offline; not deployed."
tags: [ingestion, security, configuration, phase-6]
related:
  - "[Spec 025](/specs/025-configuration-source-read/spec.md)"
  - "[Source navigation contract](/DOCS/architecture/source-navigation-api.md)"
---

# Configuration screening: evaluation

Part of #547, Phase 6. Screening code on `feature/547-config-source-read`,
based on `main` at `0b30cc9`. Only tracked files were screened. No credential
value was printed or recorded.

## Planted credentials

Made-up credentials of each class in FR-008 are unit tests in
`ingestion_service/tests/codebase/test_configuration_files.py`, together with
references and ordinary settings that must not be flagged. All pass. They show
the rules do what they were written to do, not that every real credential is
found.

## Real configuration

| Corpus | Stored | Refused |
| --- | --- | --- |
| this repository | 20 | 3 |
| Mealie `1624c22` | 9 | 4 |

| File | Reason |
| --- | --- |
| `docker-compose.yml`, `docker-compose.test.yml`, `docker-compose.document-eval.yml` | literal database passwords in settings and URLs |
| Mealie `docker/docker-compose.yml`, `docker/docker-compose.dev.yml` | literal database password |
| Mealie `tests/e2e/docker/docker-compose.yml` | literal client secret and directory password |
| Mealie `frontend/template.env` | env file, not opened |

Every flagged line was checked and holds a literal value. SC-003 is met: no
`pyproject.toml`, `package.json` or Dockerfile was refused.

The first run also refused `docker-compose.prod.yml`, because a volume mount
(`name-token:/path`) read as a name and a value. A bare colon now needs a space
or a quote; a test covers it.

## Consequence

Development passwords count as credentials, so the main compose files of both
repositories cannot be read. Their services and dependencies are still listed by
ORIENT.

## Not covered

Unknown token formats, credentials under unrelated names, short command flags
and encoded values are not detected. Code, Markdown and uploads are not screened
(#548).

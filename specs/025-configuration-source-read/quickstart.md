# Quickstart

## Local

- `ingestion_service`: `pytest tests/codebase/test_configuration_files.py`, then
  the source-navigation tests against the PostgreSQL test database.
- `rag_orchestrator`: `pytest`.
- `frontend`: `npm run typecheck && npm test && npm run build`.

## After deployment (operator)

1. Re-ingest a repository.
2. Read `pyproject.toml` and a Dockerfile; lines match the checkout.
3. Read a compose file with an inline password; it says it was withheld.
4. Ask a question about dependencies; no configuration passage is consulted.
5. Run one investigation that reads a configuration file, and confirm the
   service accepts the new values.

## If a credential was missed

Remove it from the repository and ingest again, which replaces the stored text,
or delete the repository in Foundry. Change the credential: it may already have
reached a model provider.

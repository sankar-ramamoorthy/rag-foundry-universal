# Validation: spec 024

## Automated

From the repository root, using the root environment:

```text
ingestion_service:  ../.venv/Scripts/python -m pytest -m unit
rag_orchestrator:   ../.venv/Scripts/python -m pytest
frontend:           npm run generate:api; npm run typecheck; npm test
```

The PostgreSQL tests need the isolated test database from
`docker-compose.test.yml` with migrations applied; run
`ingestion_service/tests/api/test_source_navigation_integration.py`.

## After deployment (operator-owned)

1. Without re-ingesting, read a `README.md` through the source read: the text
   returns with `source_kind: documentation`.
2. Ask a question that cites a Markdown file and open the citation.
3. Run one investigation that reads code and the README. Confirm the service
   accepts the added `source_kind` field (a client that rejects unknown fields
   would fail on every read), accepts the Markdown file type,
   and that documentation-only findings read as not confirmed in code. This uses
   model calls.
4. Run `scripts/audit_source_ranges.py` on a Mealie generation: no Markdown
   `read_error` and no wrong range (SC-001).

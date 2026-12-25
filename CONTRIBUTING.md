# Contributing to RAG-Foundry Universal

Welcome. A small example that demonstrates a wrong answer, a failing test or
a correction to an installation step is a useful contribution. You can start
without a GPU, a model account or access to the private investigation runtime.

**Could the problem expose data or bypass a permission check?** Follow
[private reporting guidance](SECURITY.md) before sharing details. The public
issue and pull request workflow below is for ordinary changes.

## Start with an issue

Search [open and closed issues](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues)
for the behaviour you want to change. Before implementation, use an existing
issue or [open one](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/new).
If the work maps to a [roadmap phase](DOCS/audit/07-Roadmap.md), mention the
phase in the title or description. No GitHub milestone is needed.

Help another person reproduce the problem. Include the revision, relevant
platform, smallest safe input, expected result and actual result. Finish with
an observable condition that would convince you the change works. A short
synthetic example is ideal. Remove credentials, private paths, repository
contents and identifying logs before posting.

### A small fix worth reading

[Han Ming’s contribution](https://github.com/sankar-ramamoorthy/rag-foundry-universal/commit/9ff1fd3a9c01bc3ae6f54a85fdfae8a610ed3aa6)
fixed a race in the Docker integration tests. A container could start before
its mock server could accept a connection. That made an upstream request count
unreliable, even when the gateway behaved correctly.

The [mock](tests/gate_docker/mock_upstream.py#L168) now announces readiness
after binding its port. The [harness](tests/gate_docker/harness.py#L162)
waits for that event from each mock. The [test](tests/gate_docker/test_limits_retries_and_cancellation.py#L401)
still requires exactly eight upstream attempts for eight requests. The patch
changed two test files and preserved the behaviour the test protects.

## Run a first test

Fork the repository on GitHub. With Git, Python 3.12 and
[uv](https://docs.astral.sh/uv/getting-started/installation/) installed,
replace `YOUR-USERNAME` below with your account. The first run downloads
dependencies. The test itself uses no database, Docker daemon or model.

```bash
git clone https://github.com/YOUR-USERNAME/rag-foundry-universal.git
cd rag-foundry-universal
git switch -c fix/short-description
uv run --locked python -m pytest -q ingestion_service/tests/core/test_identity.py
```

Compare the [tests](ingestion_service/tests/core/test_identity.py) with the
[identity builder](ingestion_service/src/core/codebase/identity.py). A file
and a method in that file have different identities. The repository ID scopes
the global identity. This is a small check that your test environment works.

For documentation alone, follow the affected instructions and verify each
changed link against the tracked files. Tell reviewers which platforms or
steps you could not exercise. You can use the GitHub editor on a fork.

## Choose checks for your change

Write a regression test before or alongside a code fix. Where practical,
show that it fails on the original revision and passes with the change.
Use [the CI workflow](.github/workflows/ci.yml) for the exact commands and
working directories. Run the relevant checks from the repository root unless
a different directory is shown.

| Area | A useful starting point |
| --- | --- |
| Python | `uv run --locked ruff check .` and `uv run --locked python scripts/check_private_addresses.py` |
| Product API | `uv run --locked python -m pytest -q rag_orchestrator/tests/test_product_openapi.py rag_orchestrator/tests/test_product_routes.py` |
| MCP | `uv run --locked --project mcp_server python -m pytest -q mcp_server/tests/integration/test_authorization.py` |
| Frontend | In `frontend/` with Node 22, run `npm ci`, `npm run typecheck` and `npm test`. Check generated types against the committed contract. |
| Database behaviour | Use the [isolated test stack](docker-compose.test.yml) and [migration guidance](CLAUDE.md#tests). Check the database target before running tests. |
| Documentation | Check examples, defaults, links and limitations against the [README accuracy policy](DOCS/standards/readme-accuracy.md). |

The root and individual services have their own dependency files. Add
dependencies to the project that uses them and include the corresponding
lockfile changes. Keep unrelated formatting and generated files out of the diff.

For changes to retrieval, ranking or generation, agree on a development
example and a quality measure before tuning. Follow the [evaluation methodology](DOCS/audit/08-RAG-Quality-Evaluation-Methodology.md)
and [dataset isolation rules](DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md).
Leave sealed answers and frozen protocols untouched. Use synthetic inputs
when a real input would expose private code or incur unapproved model costs.

## Submit for review

1. Check `git status` and `git diff`. Stage only the intended paths and review
   `git diff --cached`. Keep your own author identity and credit collaborators
   accurately.
2. Commit on your branch and push it to your fork. For the example above,
   run `git push -u origin fix/short-description`.
3. Open a pull request against `sankar-ramamoorthy/rag-foundry-universal:main`.
   Link the issue. Use `Closes #123` only if merging resolves the whole issue.
4. Complete the [PR checklist](.github/pull_request_template.md). Explain the
   result a user can observe, the checks you ran and anything still unverified.
   Include a short sanitized failure example if it helps the reviewer.
5. If a maintainer requests changes, push follow-up commits to the same branch.
   Required checks must pass on the latest commit before merge, including for
   documentation.

For larger design changes, read the [project principles](.specify/memory/constitution.md)
and [architecture decisions](DOCS/adr/) first. The [engineering review guide](DOCS/engineering-review.md)
maps representative design choices to their tests.

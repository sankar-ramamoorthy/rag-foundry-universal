# Quickstart: validating the MCP pilot (planned)

Nothing here exists yet; this is the validation guide the implementation fills in.
No hosted client or provider is used until the owner authorizes it.

1. **Automated acceptance (CI, no network).** `cd mcp_server && uv sync --locked &&
   uv run --locked pytest`. Covers the spec's cases against a fake Foundry and the
   SDK's in-memory client, plus a stdio subprocess check that stdout carries only
   protocol messages.
2. **Contract check.** The contract tests read `frontend/openapi/product.openapi.json`
   and fail if the five routes or the fields used change.
3. **Local integration, model-free.** Write the approval record for a synthetic
   repository ingested into a local Foundry, start the adapter with the in-memory or
   stdio test client, call each tool, and compare text and digests with the fixture.
4. **Real repository, model-free.** After a credential review of the exact `encode/httpx`
   checkout and the owner's approval of its generation, repeat step 3 against it and run
   the nested-discovery and 494-571 cases.
5. **Real clients (operator-authorized).** Add the server to Claude Code and to Codex
   with the approval record path; record client versions, tool discovery and one call
   per tool. Report any client not exercised as untested.
6. **Evaluation (MCP-4, separate).** Not part of this quickstart.

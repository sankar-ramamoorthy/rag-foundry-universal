---
title: "ADR-058: Scope extracted route identity to its source handler"
date: 2026-11-29
type: adr
status: proposed
related:
  - "[Canonical artifact identity](/DOCS/adr/ADR-031-canonical-identity-model.md)"
  - "[OpenWorker ingestion investigation](/DOCS/notes/2026-11-29-openworker-route-collision.md)"
---

# Source-backed route registrations

Two applications can share a directory, HTTP method, and URL. Each extracted route represents a registration with a known handler in the symbol graph. Use `route:<handler canonical ID>:<method>:<display path>`. Percent-encode the handler component, preserving slashes, dots and the symbol separator. This keeps embedded colons and literal percent signs unambiguous. The displayed path follows the existing resolved-path or local-path convention.

Emit one route, one HANDLED_BY edge, and the applicable EXPOSES_ENDPOINT edge per distinct registration. For equivalent observations prefer evidence with a resolved prefix. The existing Compose service lookup still uses directory grouping. This decision does not infer deployment ownership or discover additional handlers and mounts.

Identities survive changes in traversal order and the addition of a sibling app. Changing the handler identity, method or displayed path changes the route ID. Readers can still extract the method and path from the final fields. Consumers holding an exact old route ID must refresh it from the new graph.

Previously ingested graphs remain readable. The next graph rebuild replaces legacy directory-scoped route rows and their edges in the existing atomic transaction. Their document IDs change once. Subsequent equivalent builds preserve the new IDs. No schema migration is required. Diagnostic fixtures pinned to older graph generations retain their historical IDs.

# Multilingual file declaration producers

Phase 6 WP2, tracking [#472](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/472). Governed by [ADR-030](/DOCS/adr/ADR-030-unified-artifact-graph.md), [ADR-031](/DOCS/adr/ADR-031-canonical-identity-model.md) and the [approved sequence](/DOCS/proposals/2026-12-02-phase-6-declaration-occurrence-roadmap.md).

Each language slice must pass the independent frozen source expectations and retain the existing graph regression results. Rust must identify both the bodyless trait method and the locally nested function under their lexical owners. A source impl block may establish lexical containment without establishing cross-file type ownership. Macro expansion is outside the Rust inventory scope. TypeScript must retain the interface member. JavaScript must retain the arrow binding even where its range cannot be verified. Python must distinguish both local functions and the decorated async method. Persist unknown locations explicitly and keep partial, verified empty and unavailable outcomes distinct.

Exercise each producer through the generation-scoped internal reader. Product exposure and Python parser retirement have separate acceptance gates.

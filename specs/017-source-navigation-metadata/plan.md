# Implementation plan for #462

Measure readable whole-file rows in a read-only repeatable-read snapshot. Group verified nonempty, empty, unknown and unavailable entries by ready owner. Compare representative metadata-only pages against the present listing and check sampled LF counts independently. Use the results to select the least costly representation consistent with the spec.

Keep database access in ingestion per Constitution II and preserve the [AG0 snapshot and resource boundaries](/DOCS/adr/ADR-055-source-navigation-supplement.md). Carry the new metadata through file and locate projections, product models, OpenAPI and generated client. Preserve existing error envelopes and distinguish the units of each cap. Verify with existing service fixtures, PostgreSQL integration tests and frontend contract checks.

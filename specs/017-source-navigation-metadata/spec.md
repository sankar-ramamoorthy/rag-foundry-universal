# File lengths and read limits

[Issue #462](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/462), Phase 6 / AG / AG0. Builds on the [source navigation contract](/DOCS/architecture/source-navigation-api.md) and the [product API](/specs/016-product-frontend/spec.md).

1. A consumer listing files or locating a path sees the same nullable `total_lines` for a file in the same ready generation. Counts use the source reader's LF convention. Confirmed empty source has zero lines. Unavailable or unknown counts are null.
2. A consumer requesting too many lines sees the numeric 500-line cap, whether the request specified a range or a whole-file scan reached line 501. Resource failures identify the actual limit and maximum in error details. Preserve existing HTTP statuses, product error codes, details, budgets and generation fences. A requested size is reported only when known.
3. Measure coverage on ready generations and compare listing costs before choosing storage. Older retained generations and unavailable source are reported explicitly. Pagination, hashes and source continuation retain their existing semantics.

Verification includes HTTP cases for older rows, empty and unavailable source, giant lines, oversize intervals, stale generations, and the exported product schema. Definition inventory and historical-generation access are outside this issue.

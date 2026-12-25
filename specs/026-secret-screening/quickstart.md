# Validation guide: secret screening (#548)

Use made-up credentials only, each file carrying a unique non-secret marker.
Run against disposable containers, never the deployed stack.

1. **Planted corpus**: a repository with one credential of each FR-004 class in
   a Python, a TypeScript and a Markdown file, one file that only names a
   secret, and uploaded text, PDF and Word documents.
2. **First ingestion**: search every table, vector, response and log for the
   values and markers. Expect none. Listing and reading a withheld file gives
   the reason.
3. **Incremental**: ingest a copy first with screening off, enable it, ingest
   again. No chunk or vector from a withheld file remains (SC-002).
4. **Code that names a secret**: same symbols and relationships as the baseline
   (SC-003).
5. **Failures**: kill a run during screening; make a workspace removal fail.
   After a restart, no workspace remains or the failure is recorded (SC-009).
6. **Record**: read the route for a screened and an unscreened generation.
7. **Evaluation**: run the frozen questions in both arms and report withheld
   files by class, lost symbols and relationships, and reachable evidence.

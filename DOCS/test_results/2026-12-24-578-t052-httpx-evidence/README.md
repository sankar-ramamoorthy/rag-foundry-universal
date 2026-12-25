# T052 evidence (spec 028, HTTPX rows)

Model-free. Read-only GETs through the real stdio adapter to the deployed orchestrator's product routes.

- `drive_httpx.py`: the driver. It checks every cited line against a pinned public checkout of `encode/httpx` at the pinned commit (fetched into a scratch folder, never run). It saves identifiers, line numbers, counts, sizes and timings only, never source text.
- `results-httpx.json`: the 16 calls and 8 rows of the run.
- `adapter.stderr.txt`: everything the adapter logged (empty: no failure occurred).

Two lines were removed from the driver after the run (a dead assignment and an unused variable) and a lint waiver added; behaviour did not change. The deployed address and the approval record are not stored here.

# S4 evidence (spec 028, T050)

Synthetic repository only; no local path, secret or hosted-model activity is recorded.

- `drive.py`: the driver. It speaks real stdio to the adapter (`python -m foundry_mcp --approval FILE`), calls all eight tools, cross-checks every cited call-site line against the source the adapter itself serves and the checkout, and records latency and bytes. Run with the `mcp_server` virtual environment.
- `results-generation-1.json`: the 33 calls and 27 checks on the first generation.
- `results-generation-2.json`: the 35 calls and 29 checks on a real re-ingest of the same repository (a second generation), including two calls with the first generation's approval, which must stop as `approval_superseded`.
- `adapter.stderr.txt`, `adapter-stale.stderr.txt`: everything the adapter logged (only the failure code, never a path, text or cursor).

The synthetic repository (11 Python files, one of them a test, and a README) is described in the report; it is rebuilt from the report's list, not stored here.

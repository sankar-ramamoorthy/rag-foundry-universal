# T060: Foundry and the investigation runtime together

The isolated integration run for
[spec 030](/specs/030-investigate-all-repositories/spec.md) (#551). It builds
both sides from commits, runs them in throwaway containers with a mock model,
and checks them through HTTP, the page and the preflight. Results of the run of
record are in
[t060-results.md](/specs/030-investigate-all-repositories/t060-results.md).

## Run

```
scripts/t060/run.sh --runtime-repo <runtime checkout> --work <new empty directory>
```

Needs Docker with Compose 2.36 or later, `git`, `openssl`, `python3`, and a
local checkout of the runtime (read only: commits are exported, the working tree
is not used). Building needs network access; the run itself has none. Allow
about 10 GB of disk. A run takes roughly a quarter of an hour once images are
cached, six minutes of it waiting for a pass to expire.

It exits non-zero if any check fails. `<work>/out` keeps the results, service
logs and requests. `out/tap.jsonl` holds the test passes, which are signed with
a throwaway secret and expire after six minutes.

## What it isolates

- Compose projects `t060` and `t060-runtime`; every container, network and
  volume is named `t060*`. It refuses to start if any exists.
- No published port. Every network is internal, and the run stops if a
  container can reach the internet.
- The mock model answers as `host.docker.internal` inside those networks, so
  nothing reaches a model on the host.
- Foundry and the runtime are built from exports into the work directory, so no
  checkout's `.env` or files are touched.
- On exit it removes what it created, unless `--keep`. The downloaded headless
  browser image and the build cache remain. An existing
  `periagent:<old commit>` image is used as it is and not removed.

## Test equipment

| File | Role |
| --- | --- |
| `mock.py` | Model and embedder. Scripts each run by the markers in its question |
| `tap.py` | Sits between the gate and the orchestrator and records each read, including the pass |
| `t060.py` | The checks, in phases |
| `page.py` | The browser steps |

The preflight judges the real topology, so while it runs the probe is detached
and the gate points straight at the orchestrator.

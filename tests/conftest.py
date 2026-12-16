"""Make repo-level shared modules importable with either pytest entrypoint."""

import os
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# tests/gate_docker needs a Docker engine and builds and runs containers. It is
# run by its own CI job (and by hand) with FOUNDRY_GATE_DOCKER_TESTS=1; the
# ordinary `pytest tests/` neither collects nor skips it.
collect_ignore_glob = (
    [] if os.environ.get("FOUNDRY_GATE_DOCKER_TESTS") else ["gate_docker/*"]
)

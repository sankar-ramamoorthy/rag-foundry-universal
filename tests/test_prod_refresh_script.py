"""#191: run the release script's own self-test in CI. It needs bash and
python3 only: Docker, Compose and the database are replaced."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_release_script_self_test():
    done = subprocess.run(
        ["bash", str(ROOT / "scripts" / "test-prod-refresh.sh")],
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]

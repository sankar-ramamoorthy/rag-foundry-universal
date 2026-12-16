import pytest

import harness

# These tests need a Docker engine. tests/conftest.py leaves them out of an
# ordinary `pytest tests/`; they run with FOUNDRY_GATE_DOCKER_TESTS=1, and then a
# missing engine is a failure, never a skip.


@pytest.fixture(scope="session")
def lab():
    if not harness.engine_available():
        pytest.fail("the Docker engine is not available to the gate test job")
    lab = harness.Lab()
    try:
        lab.start()
        yield lab
    finally:
        lab.stop()

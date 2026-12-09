import os

# The feasibility tests install a process-wide network guard (#516), so they
# run in their own process: FOUNDRY_FEASIBILITY=1 pytest tests/feasibility
if not os.getenv("FOUNDRY_FEASIBILITY"):
    collect_ignore = ["feasibility"]


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _gateway_state_in_tmp(tmp_path_factory, monkeypatch):
    """No test may write gateway credentials to the real default locations.

    Tests that start the app's lifespan run ``gateway.start()``, which creates
    the caller token and keys. Point it at a throwaway directory (spec 022).
    """
    root = tmp_path_factory.mktemp("gateway-default")
    monkeypatch.setenv("LLM_GATEWAY_STATE_DIR", str(root / "state"))
    monkeypatch.setenv("LLM_GATEWAY_TOKEN_DIR", str(root / "token"))

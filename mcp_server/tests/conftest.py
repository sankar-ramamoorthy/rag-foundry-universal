import pytest

from foundry_mcp.client import ProductClient
from foundry_mcp.config import parse_approval
from foundry_mcp.server import build_server

from fake_foundry import FakeFoundry, approval_data


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def fake() -> FakeFoundry:
    return FakeFoundry()


@pytest.fixture
def approval():
    return parse_approval(approval_data())


@pytest.fixture
def server(fake, approval):
    client = ProductClient(approval.foundry_origin, transport=fake.transport())
    return build_server(approval, client)

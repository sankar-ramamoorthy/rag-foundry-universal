import pytest

from foundry_mcp.client import ProductClient
from foundry_mcp.config import parse_approval
from foundry_mcp.server import build_server

from fake_foundry import FakeFoundry, approval_data
from store_runtime import Runtime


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
def structural_approval():
    return parse_approval(approval_data(structural_metadata_approved=True))


@pytest.fixture
def structural_server(fake, structural_approval):
    client = ProductClient(
        structural_approval.foundry_origin, transport=fake.transport()
    )
    return build_server(structural_approval, client)


@pytest.fixture
def server(fake, approval):
    client = ProductClient(approval.foundry_origin, transport=fake.transport())
    return build_server(approval, client)


@pytest.fixture
def runtime(tmp_path, fake) -> Runtime:
    return Runtime(tmp_path, fake)

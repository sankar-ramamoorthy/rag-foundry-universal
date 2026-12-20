"""An endpoint is approved once. Every concrete selection gets its own pin."""

from src.core import model_catalog, model_registry
from src.gateway import credentials
import httpx
from tests.gateway.conftest import ADMIN, CALLER, use_registry


def test_selection(client, monkeypatch):
    use_registry(
        monkeypatch,
        {
            "models": {"default": "ollama/x"},
            "endpoints": {
                "localdev": {
                    "provider": "ollama",
                    "api_base": "http://localhost:11434",
                },
                "near": {
                    "provider": "openai",
                    "api_base": "https://cloud-api.near.ai/v1",
                    "api_key": "test-key",
                },
            },
        },
    )

    async def discover(name, provider, entry, **kwargs):
        items = (
            ["org/model"]
            if provider == "openai_endpoint"
            else ["A", "B", "embed", "x:cloud", "bad\n"]
        )
        return [model_catalog.CatalogEntry(id=i) for i in items], False, True

    monkeypatch.setattr(model_catalog, "get_catalog", discover)

    async def show(self, url, json):
        capabilities = ["embedding"] if json["model"] == "embed" else ["completion"]
        return httpx.Response(
            200, json={"capabilities": capabilities}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", show)

    def offered():
        data = client.get("/v1/gateway/limits", headers=CALLER).json()
        return {c["name"] for c in data["connections"] if "/" in c["name"]}

    def discover_menu():
        response = client.get("/v1/models/investigation")
        assert response.status_code == 200 and "test-key" not in response.text

    discover_menu()
    assert offered() == {"localdev/A", "localdev/B"}
    endpoint = {"kind": "endpoint", "name": "near"}

    def update(change):
        assert (
            client.put(
                "/v1/gateway/admin/settings", headers=ADMIN, json=change
            ).status_code
            == 200
        )

    update({"approve": [endpoint]})
    discover_menu()
    assert offered() == {"localdev/A", "localdev/B", "near/org/model"}
    for name in offered():
        result = client.post(
            "/v1/gateway/pins",
            headers=CALLER,
            json={
                "model": name,
                "run_seconds": 100,
                "max_output_tokens": 256,
                "timeout_seconds": 30,
            },
        )
        assert result.status_code == 200, result.text
        connection, model = name.split("/", 1)
        assert result.json()["connection"] == name
        assert (
            result.json()["model"]
            == ("openai/" if connection == "near" else "ollama/") + model
        )
    update({"withdraw": [endpoint]})
    assert "near/org/model" not in offered()


def test_near_setup(client, monkeypatch):
    key = "secret-near-synthetic"
    route = "/v1/gateway/admin/near"
    monkeypatch.delenv("NEAR_API_KEY", raising=False)
    monkeypatch.delenv("MODELS_CONFIG_PATH", raising=False)
    headers = {"x-near-key": key}
    assert client.put(route, headers={**CALLER, **headers}).status_code == 403
    assert (
        client.put(route, headers={**ADMIN, "x-near-key": "short"}).status_code == 422
    )

    async def probe(self, url, headers, json):
        assert url == "https://cloud-platform.near.ai/v1/billing/costs"
        assert list(json) == ["requestIds"] and len(json["requestIds"]) == 1
        if headers["Authorization"] != "Bearer " + key:
            return httpx.Response(401)
        return httpx.Response(200, json={"requests": []})

    monkeypatch.setattr(httpx.AsyncClient, "post", probe)
    assert (
        client.put(
            route, headers={**ADMIN, "x-near-key": "invalid-synthetic"}
        ).status_code
        == 422
    )
    response = client.put(route, headers={**ADMIN, **headers})
    assert response.json() == {"saved": True}
    assert (credentials.state_dir() / "near-key").stat().st_mode & 0o777 == 0o600
    for _ in range(2):
        registry = model_registry.get_registry()
        assert registry.endpoint_auth_headers("near") == {
            "Authorization": "Bearer " + key
        }
        assert key not in str(registry.describe_endpoints())
        model_registry.reset_registry()
    assert client.put(route, headers={**ADMIN, **headers}).status_code == 422
    assert "near" not in client.get("/v1/gateway/limits", headers=CALLER).text


def test_modalities():
    assert model_catalog._text_model({})
    assert model_catalog._text_model(
        {"input_modalities": ["text", "image"], "output_modalities": ["text"]}
    )
    assert not model_catalog._text_model({"output_modalities": ["embedding"]})
    assert not model_catalog._text_model({"input_modalities": ["audio"]})

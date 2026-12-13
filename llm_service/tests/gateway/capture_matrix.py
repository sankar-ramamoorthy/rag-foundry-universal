"""The six supported routes against one mock provider, for the slice 6 capture tests.

Each route is an approved alias whose address is the loopback mock, plus a success
reply in that route's own dialect. ``run`` makes one call through the real ASGI app
and returns what the caller saw and what the provider received.
"""

from __future__ import annotations

import asyncio
import socket
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from src.api.v1.main import app
from tests.gateway.asgi_caller import Caller, until
from tests.gateway.conftest import ADMIN, ENDPOINT_KEY, provider_config, use_registry
from tests.gateway.mock_provider import completion

HELLO = {"messages": [{"role": "user", "content": "hello synthetic-user-text"}]}

MESSAGE = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "model": "m",
    "content": [{"type": "text", "text": "synthetic answer"}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 11, "output_tokens": 7},
}
NATIVE = {
    "model": "m",
    "created_at": "2026-12-11T00:00:00Z",
    "message": {"role": "assistant", "content": "synthetic answer"},
    "done": True,
    "done_reason": "stop",
    "prompt_eval_count": 11,
    "eval_count": 7,
}

ROUTES = {
    "openai": ("openai/mock-model", "/v1", completion()),
    "nvidia_nim": ("nvidia_nim/meta/llama3-8b-instruct", "/v1", completion()),
    "groq": ("groq/llama-3.1-8b-instant", "/v1", completion()),
    "openrouter": ("openrouter/anthropic/claude-x", "/v1", completion()),
    "anthropic": ("anthropic/claude-haiku-4-5", "", MESSAGE),
    "ollama": ("ollama_chat/qwen3:4b", "", NATIVE),
}

SCENARIOS = (
    "success",
    "429",
    "500",
    "redirect",
    "timeout",
    "hangup",
    "refused",
    "cancelled",
)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def configure(served, monkeypatch, network, **extra_models) -> SimpleNamespace:
    """Register every route (and the refused-connection twin of each) and approve
    them; return the aliases and the closed port."""
    base = served.provider.url
    dead = free_port()
    network.allow("127.0.0.1", dead)  # nothing listens: the connection is refused
    config = provider_config(base)
    aliases: Dict[str, str] = {}
    for name, (model, suffix, _reply) in ROUTES.items():
        config["models"][f"r-{name}"] = {
            "model": model,
            "api_base": base + suffix,
            "api_key": ENDPOINT_KEY,
        }
        config["models"][f"x-{name}"] = {
            "model": model,
            "api_base": f"http://127.0.0.1:{dead}{suffix}",
            "api_key": ENDPOINT_KEY,
        }
        aliases[name] = f"r-{name}"
    config["models"].update(extra_models)
    use_registry(monkeypatch, config)
    approvals = [
        {"kind": "alias", "name": n} for n in config["models"] if n[:2] in ("r-", "x-")
    ]
    approvals += [{"kind": "alias", "name": n} for n in extra_models]
    response = served.client.put(
        "/v1/gateway/admin/settings", json={"approve": approvals}, headers=ADMIN
    )
    assert response.status_code == 200, response.text
    return SimpleNamespace(aliases=aliases, dead=dead)


def step_for(scenario: str, success_reply: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "success": {"json": success_reply},
        "429": {"status": 429, "json": {"error": "synthetic"}},
        "500": {"status": 500, "json": {"error": "synthetic"}},
        "redirect": {"redirect": "/elsewhere"},
        "timeout": {"hang": True},
        "hangup": {"close": True},
        "refused": {"json": success_reply},
        "cancelled": {"hang": True},
    }[scenario]


async def run(
    served,
    route: str,
    scenario: str,
    aliases: SimpleNamespace,
    *,
    headers: Optional[List[tuple]] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> SimpleNamespace:
    """One call. Returns the caller's status and reply, the provider's requests."""
    served.provider.requests.clear()
    reply = ROUTES[route][2]
    served.provider.reply_with(step_for(scenario, reply))
    alias = f"x-{route}" if scenario == "refused" else aliases.aliases[route]
    body: Dict[str, Any] = dict(payload or HELLO)
    if scenario == "timeout":
        body["timeout_seconds"] = 1
    caller = Caller(app, served.pin(alias), body, extra=headers)
    caller.start()
    if scenario == "cancelled":
        await until(lambda: len(served.provider.requests) >= 1)
        caller.disconnect()
    await caller.finished(within=8)
    await asyncio.sleep(0.05)
    return SimpleNamespace(
        status=caller.status,
        reply=caller.reply,
        requests=list(served.provider.requests),
        caller=caller,
    )

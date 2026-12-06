#!/usr/bin/env python
"""Combined verification for specs/021-runtime-model-settings (#489, #492).

Sends two /generate requests to one running llm_service, each with a different
generation setting and per-request capture, then reads the capture records and
checks that each changed value is the one in the provider-bound request. It
changes no configuration and restarts nothing, so passing shows that a runtime
parameter reaches the provider and can be inspected without a deployment
change.

    python scripts/verify_runtime_settings.py \\
        --llm-url "$LLM_SERVICE_URL" --model <alias-or-model> \\
        --capture-dir <host path of the runtime provider-capture directory> \\
        [--container <name>]    # also compare the container's StartedAt

Nothing here has a default address. Deployed runs are operator-owned
(DOCS/deployment/agent-execution-and-verification.md).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

DEFAULT_A = {"temperature": 0.1, "seed": 7}
DEFAULT_B = {"temperature": 0.9, "seed": 8}


def find_value(node: Any, key: str) -> Any:
    """First value for `key` anywhere in a provider-bound request body.

    LiteLLM-routed bodies carry it at the top level or under ``options``;
    native Ollama bodies carry it under ``options``."""
    if isinstance(node, dict):
        if key in node:
            return node[key]
        for value in node.values():
            found = find_value(value, key)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = find_value(value, key)
            if found is not None:
                return found
    return None


def post_generate(url: str, model: str, settings: dict) -> dict:
    request = urllib.request.Request(
        f"{url.rstrip('/')}/generate?model={urllib.request.quote(model, safe='')}",
        data=json.dumps(
            {"context": "Context for runtime-settings verification.",
             "query": "Say OK.", "settings": settings}
        ).encode(),
        headers={"content-type": "application/json", "X-LLM-Capture": "true"},
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"/generate returned {exc.code}: {exc.read()[:300]!r}")


def read_record(capture_dir: Path, capture_id: str, wait: float = 10.0) -> dict:
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        matches = list(capture_dir.rglob(f"{capture_id}.json"))
        if matches:
            return json.loads(matches[0].read_text("utf-8"))
        time.sleep(0.25)
    raise SystemExit(f"no capture record {capture_id} under {capture_dir}")


def started_at(container: Optional[str]) -> Optional[str]:
    if not container:
        return None
    out = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.StartedAt}}", container],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    return ok


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--llm-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--capture-dir", required=True, type=Path)
    parser.add_argument("--container")
    parser.add_argument("--settings-a", type=json.loads, default=DEFAULT_A)
    parser.add_argument("--settings-b", type=json.loads, default=DEFAULT_B)
    args = parser.parse_args(argv)

    before = started_at(args.container)
    ok = True
    for label, settings in (("A", args.settings_a), ("B", args.settings_b)):
        body = post_generate(args.llm_url, args.model, settings)
        effective = body.get("effective") or {}
        ids = effective.get("capture_ids") or []
        ok &= check(
            f"{label}: effective record reports the applied settings",
            effective.get("settings") == settings,
            str(effective.get("settings")),
        )
        ok &= check(f"{label}: a capture record was named", len(ids) >= 1, str(ids))
        if not ids:
            continue
        record = read_record(args.capture_dir, ids[-1])
        sent = (record.get("provider_request") or {}).get("body")
        for key, value in settings.items():
            seen = find_value(sent, key)
            ok &= check(f"{label}: provider-bound request carries {key}={value}",
                        seen == value, f"record shows {seen!r}")
        text = json.dumps(record)
        ok &= check(f"{label}: no authorization value in the record",
                    "bearer " not in text.lower())
    after = started_at(args.container)
    if args.container:
        ok &= check(
            "container was not restarted", before == after, f"{before} -> {after}"
        )
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

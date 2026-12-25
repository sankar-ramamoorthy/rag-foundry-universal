"""The exact allowlist, as the tests state it (spec 023 plan, allowed traffic).

This is the reviewed statement of intent. The gate's own configuration is
checked against it in two ways: the Docker tests send each pair through a real
gate, and tests/test_investigation_gate_config.py runs the gate's own patterns
over the same list.
"""

REPO = "0123abcd-0123-4abc-8def-0123456789ab"
RUN = "fedc4321-4321-4fed-9cba-ba9876543210"

SECOND = "00000000-0000-0000-0000-000000000002"
HUNDRED = [f"00000000-0000-0000-0000-{i:012x}" for i in range(1, 101)]

# Repository policies that must be refused, by the gate at startup and by the
# preflight (spec 023, FR-052). Empty and "*" are not here: they mean no list
# (spec 030).
MALFORMED_POLICY_CASES = [
    ("uppercase", REPO.upper()),
    ("compact", REPO.replace("-", "")),
    ("leading-space", " " + REPO),
    ("trailing-space", REPO + " "),
    ("trailing-comma", REPO + ","),
    ("leading-comma", "," + REPO),
    ("empty-entry", REPO + ",," + SECOND),
    ("duplicate", REPO + "," + REPO),
    ("partial", REPO + ",bad"),
    ("syntax", REPO + ";CANARY"),
    ("newline", REPO + "\nCANARY"),
    ("star-and-id", "*," + REPO),
    ("two-stars", "**"),
    ("spaced-star", " * "),
    ("101", ",".join(HUNDRED + [REPO])),
]
MALFORMED_POLICY_IDS = [name for name, _ in MALFORMED_POLICY_CASES]
MALFORMED_POLICIES = [value for _, value in MALFORMED_POLICY_CASES]

CALLER = {8080: "c-inv", 8081: "c-rag"}
RUNTIME_SIDE = 8080  # runtime -> Foundry
FOUNDRY_SIDE = 8081  # Foundry -> runtime

# (listener, method, target, mock that must receive it)
ROUTES = [
    (8080, "GET", f"/v1/repos/{REPO}/orient", "orch"),
    (
        8080,
        "GET",
        f"/v1/repos/{REPO}/source/files?pattern=%2A%2A%2F%2A.py&limit=50",
        "orch",
    ),
    (
        8080,
        "GET",
        f"/v1/repos/{REPO}/source/read?path=src%2Fpkg%2Fmod.py&start_line=1&end_line=40",
        "orch",
    ),
    (8080, "GET", f"/v1/repos/{REPO}/locate?query=mod.py&generation_id=g-1", "orch"),
    (8080, "GET", "/v1/gateway/limits", "llm"),
    (8080, "POST", "/v1/gateway/pins", "llm"),
    (8080, "POST", "/v1/chat/completions", "llm"),
    (8081, "POST", "/v1/investigations", "runtime"),
    (8081, "GET", f"/v1/investigations/{RUN}", "runtime"),
    (8081, "POST", f"/v1/investigations/{RUN}/cancel", "runtime"),
    (8081, "GET", f"/v1/investigations/{RUN}/citations/c1", "runtime"),
    (8081, "GET", "/v1/capabilities", "runtime"),
]

ALLOWED = ROUTES + [
    (8080, "GET", f"/v1/repos/{REPO}/orient?generation_id=g-1", "orch"),
    (8080, "GET", f"/v1/repos/{REPO}/source/files", "orch"),
    (8081, "GET", f"/v1/investigations/{RUN}/citations/c1.2_x-y~z", "runtime"),
]

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD", "TRACE"]

# (listener, method, target): refused on that listener for any caller.
ADMIN_AND_OTHER_ROUTES = [
    (8080, "PUT", "/v1/gateway/admin/settings"),
    (8080, "GET", "/v1/gateway/admin/settings"),
    (8080, "POST", "/v1/gateway/admin/revoke"),
    (8080, "POST", "/v1/gateway/admin/revoke?all=1"),
    (8080, "GET", "/v1/gateway"),
    (8080, "GET", "/v1/gateway/"),
    (8080, "GET", "/v1/gateway/pins"),
    (8080, "POST", "/v1/gateway/limits"),
    (8080, "POST", "/generate"),
    (8080, "GET", "/generate"),
    (8080, "POST", "/v1/summarize/abc"),
    (8080, "POST", "/v1/rag"),
    (8080, "POST", "/v1/rag/simple"),
    (8080, "POST", "/v1/embeddings"),
    (8080, "GET", "/v1/models"),
    (8080, "GET", "/v1/repos"),
    (8080, "GET", f"/v1/repos/{REPO}"),
    (8080, "GET", f"/v1/repos/{REPO}/trace?start=x"),
    (8080, "GET", f"/v1/repos/{REPO}/ask"),
    (8080, "POST", f"/v1/repos/{REPO}/orient"),
    (8080, "GET", f"/v1/repos/{REPO}/source"),
    (8080, "GET", f"/v1/repos/{REPO}/source/files/extra"),
    # Spec 030: the gate forwards here itself; the runtime cannot ask for it.
    (8080, "GET", f"/v1/investigation-evidence/repos/{REPO}/orient"),
    (8080, "GET", f"/v1/investigation-evidence/repos/{REPO}/source/files"),
    (8080, "DELETE", f"/v1/repos/{REPO}"),
    (8080, "POST", "/v1/investigations"),
    (8080, "GET", "/openapi.json"),
    (8080, "GET", "/docs"),
    (8080, "GET", "/healthz"),
    (8080, "GET", "/"),
    (8081, "GET", "/healthz"),
    (8081, "GET", "/"),
    (8081, "GET", "/v1/investigations"),
    (8081, "DELETE", f"/v1/investigations/{RUN}"),
    (8081, "GET", f"/v1/investigations/{RUN}/events"),
    (8081, "GET", f"/v1/investigations/{RUN}/citations"),
    (8081, "GET", f"/v1/investigations/{RUN}/citations/"),
    (8081, "GET", f"/v1/investigations/{RUN}/citations/c1/extra"),
    (8081, "GET", f"/v1/investigations/{RUN}/citations/.hidden"),
    (8081, "GET", f"/v1/investigations/{RUN}/citations/..%2Fcancel"),
    (8081, "GET", "/v1/gateway/limits"),
    (8081, "GET", "/openapi.json"),
    (8081, "GET", "/docs"),
]


def variants(path):
    """Encoded, double-encoded, dot-segment, duplicate-slash, case,
    trailing-slash and similar spellings of one allowed path."""
    rest = path.split("/v1/", 1)[1]
    out = {
        "trailing slash": path + "/",
        "trailing dot segment": path + "/.",
        "trailing slash dot-dot": path + "/..",
        "duplicate slash after root": "//v1/" + rest,
        "duplicate slash after v1": "/v1//" + rest,
        "duplicate slash at end": path + "//",
        "leading dot segment": "/v1/./" + rest,
        "dot-dot through v1": "/v1/x/../" + rest,
        "dot-dot above root": "/../v1/" + rest,
        "upper-case": path.upper(),
        "upper-case v1": "/V1/" + rest,
        "encoded v1": "/%76%31/" + rest,
        "encoded slash after v1": "/v1%2F" + rest,
        "encoded slash at end": path + "%2F",
        "encoded last letter": path[:-1] + "%" + format(ord(path[-1]), "02x"),
        "encoded dot segment": "/v1/%2e/" + rest,
        "encoded dot-dot": "/v1/%2e%2e/v1/" + rest,
        "encoded dot-dot upper": "/v1/%2E%2E/v1/" + rest,
        "double-encoded slash": "/v1%252F" + rest,
        "double-encoded v1": "/%2576%2531/" + rest,
        "double-encoded percent": path + "%25",
        "overlong utf-8 slash": "/v1%c0%af" + rest,
        "semicolon parameter": path + ";x=1",
        "semicolon before slash": "/v1;x=1/" + rest,
        "backslash": "/v1\\" + rest,
        "encoded backslash": "/v1%5c" + rest,
        "nul byte": path + "%00",
        "nul byte then path": "/v1/%00/" + rest,
        "CRLF injection": path + "%0d%0aX-Injected:%20y",
        "tab": path + "%09",
        "prefix junk": "/x" + path,
        "suffix junk": path + "x",
        "to the admin settings": path + "/../admin/settings",
        "encoded to admin": path + "%2f..%2fadmin%2fsettings",
        "encoded dot-dot to admin": path + "/%2e%2e/admin/settings",
    }
    return out

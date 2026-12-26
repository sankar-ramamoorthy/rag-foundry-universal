"""#548 (spec 026 FR-004, FR-025, SC-012): paired look-alikes.

Each pair puts a harmless line beside a credential in the same context. Every
value is made up, token formats are assembled at run time, and nothing here was
copied from a repository used in the evaluation.
"""

import time

import pytest

from src.core.screening.decision import screen_document, screen_text

pytestmark = pytest.mark.unit

V = "Zq7xPlanted9"  # a value that is a credential wherever one is accepted
Q = '"'

# (path, harmless line, credential line)
CODE_PAIRS = [
    # generic placeholder by form
    ("a.py", 'password = "<your-password>"', 'password = "changeme"'),
    ("a.py", 'password = "{{ password }}"', f'password = "{V}"'),
    ("a.py", 'api_key = "********"', f'api_key = "{V}"'),
    ("a.py", 'api_key = "sk-..."', 'api_key = "sk-local-planted"'),
    ("a.py", 'u = f"postgresql://{user}:{password}@{host}/db"',
     f'u = "postgresql://app:{V}@db/app"'),
    ("a.py", 'u = "postgresql://app:<password>@db/app"',
     'u = "postgresql://app:changeme@db/app"'),
    ("a.py", 'q = "UPDATE u SET password = ? WHERE id = ?"',
     f'q = "host=db password={V} dbname=x"'),
    ("b.ts", 'c = `Server=db;Password=${pw};`', f'c = `Server=db;Password={V};`'),
    # name of a thing
    ("a.py", 'COLUMN_TOKEN = "token"', 'DEFAULT_PASSWORD = "password"'),
    ("a.py", 'COOKIE_TOKEN = "session_id"', 'ADMIN_TOKEN = "session_id"'),
    ("a.py", 'HEADER_API_KEY = "x_api_key"', f'HEADER_API_KEY = "{V}"'),
    # ordinary URL component
    ("a.ts", 'const inviteToken = "/invites/accept/{id}";',
     f'const inviteToken = "/invites/{V}abcdefgh1234";'),
    # D1 (2026-12-26): a route is a route under a password name too.
    ("a.py", 'password = "/api/auth/refresh"', 'password = "/admin/letmein"'),
    ("a.py", 'u = "/items?token={token}"', f'u = "/items?token={V}"'),
    ("a.py", 'u = "/items?sort_key=name"', f'u = "/items?access_token={V}"'),
    ("a.py", 'u = "https://h.example/api/token"',
     f'u = "https://h.example/api?sig={V}"'),
    ("a.py", f'first_pass = "{V}"', f'DB_PASS = "{V}"'),
    # read from somewhere else
    ("a.py", 'password = os.getenv("DB_PASSWORD")',
     f'password = os.getenv("DB_PASSWORD", "{V}")'),
    ("a.py", 'password = os.environ.get("DB_PASSWORD") or ""',
     f'password = os.environ.get("DB_PASSWORD") or "{V}"'),
    ("a.py", "api_key = settings.API_KEY", f'api_key = "{V}"'),
    ("a.py", 'password = input("Enter password: ")', 'password = "Enter9Pass"'),
    ("a.ts", 'const token = process.env.API_TOKEN ?? "";',
     f'const token = process.env.API_TOKEN ?? "{V}";'),
    ("a.ts", 'const db = process.env.DB_NAME || "app";',
     f'const db = process.env.DB_PASSWORD || "{V}";'),
    ("a.py", "token = f\"Bearer {jwt}\"", f'token = "Bearer {V}"'),
    # declarations and defaults
    ("a.py", "password: str | None = None", f'password: str = "{V}"'),
    ("a.py", 'password: str = Field(description="the password")',
     f'password: str = Field(default="{V}")'),
    ("a.py", "api_key: SecretStr = SecretStr(value)",
     f'api_key: SecretStr = SecretStr("{V}")'),
    ("a.rs", "let password: &str = config.password();",
     f'let password: &str = "{V}";'),
    ("a.java", "String password = request.getPassword();",
     f'String password = "{V}";'),
    ("a.py", 'cfg["password"] = value', f'cfg["password"] = "{V}"'),
    # arguments and comparisons
    ("a.py", 'run(["--password", password])', f'run(["--password", "{V}"])'),
    ("a.py", 'help = "usage: tool --token TOKEN"',
     f'help = "usage: tool --token={V}"'),
    ("a.py", 'help = "pass --token to sign in"', f'cmd = "tool --token {V}"'),
    ("a.py", 'if field == "password":', f'if password == "{V}":'),
    ("a.py", 'body = {"token_type": "bearer"}', 'body = {"token": "bearer9x"}'),
    ("a.tsx", '<input type="password" autoComplete="current-password" />',
     f'<input password="{V}" />'),
]

PROSE_PAIRS = [
    ("a.md", "Set PASSWORD=<your-password> in .env", "Set PASSWORD=changeme in .env"),
    ("a.md", "Token: see below for how to obtain it.", f"Token: {V}"),
    ("a.md", "Password: the one you chose during setup", "Password: changeme"),
    ("a.md", "API key: required for hosted providers", f"API key: apikey={V}"),
    ("a.md", "- password: str", "- password: hunter2"),
    ("a.md", 'token = response.json()["access_token"]', f'token = "{V}"'),
    ("a.md", "client = Client(api_key=api_key)", f'client = Client(api_key="{V}")'),
    ("a.md", "password = getpass.getpass()", f"PASSWORD={V}"),
    ("a.md", 'curl "https://h.example/api/token"',
     f'curl "https://h.example/api?token={V}"'),
    ("a.md", "postgresql://<user>:<password>@localhost/db",
     "postgresql://app:changeme@localhost/db"),
    ("a.md", "export OPENAI_API_KEY=sk-...", f"export OPENAI_API_KEY=sk-local-{V}"),
    ("a.md", "**Password:** ********", f"**Password:** `{V}`"),
    ("a.md", "db --password ${DB_PASSWORD}", f"db --password {V}"),
    ("a.md", "The token endpoint is described in the API guide.",
     "password: correct-horse-battery"),
]
# Owner rulings D1 and D2 (2026-12-26). Developed after the first screened run of
# the two pinned repositories, so their results are not independent evidence.
RULED_PAIRS = [
    # route paths under password and secret names
    ("a.ts", 'forgotPassword: "/api/users/forgot-password",',
     'forgotPassword: "/Winter/2026",'),
    ("a.py", 'users_password = "/api/users/password"',
     'users_password = "/correct/horse"'),
    ("a.py", 'client_secret = "/run/secrets/client_secret"',
     'client_secret = "/q8Zr/xK2mSecret"'),
    ("a.py", 'reset_password = "https://h.example/users/reset-password"',
     f'reset_password = "/users/password/{V}"'),
    # ordinary prose, and sentences
    ("a.md", "- token: explicit registry entry", f"- token: {V} for staging"),
    ("a.md", "Change the credential: it may already have leaked.",
     "Change the password: hunter2 is in the log."),
    ("a.md", "Caller token: Authorization: Bearer on each call.",
     f"Caller token: {V}: rotate it soon"),
    ("a.md", "It begins `def create(rag, api_key: Optional[str] = None):`.",
     'It begins `create(rag, api_key="sk-local-planted")`.'),
    ("a.py", '"no-token": "the orchestrator has no investigation service token",',
     f'"no-token": "{V}",'),
    # illustrative connection addresses
    ("a.md", "postgresql://USER:PASSWORD@127.0.0.1:5432/db",
     "postgresql://user:password@127.0.0.1:5432/db"),
    ("a.md", "`https://user:password@host/repo` changes",
     f"`https://user:{V}@host/repo` changes"),
    ("a.py", 'h = "--url postgresql://USER:PASS@HOST:PORT/db"',
     'h = "--url postgresql://USER:changeme@HOST:PORT/db"'),
    ("a.md", "e.g. http://user:pass@host:port", "e.g. http://admin:pass@host:port"),
    ("a.md", "https://username:password@example.com/x",
     "https://username:password@db.internal/x"),
    # authentication mechanism identifiers (D2)
    ("a.py", '"password": "LDAP",', '"password": "ldap",'),
    ("a.py", '"password": "OIDC",', '"password": "OIDC2026",'),
    ("a.py", '"password": "REVERSE_PROXY",', '"password": "PROXY_PASS_1",'),
    ("a.py", "op.execute(\"SET m = 'LDAP' WHERE password = 'LDAP'\")",
     "op.execute(\"SET m = 'LDAP' WHERE password = 'Pl4nted'\")"),
    ("a.md", "password: SAML", "password: hunter2"),
]

# The three false positives left after the rulings, each as a general form.
_KINDS = 'TEXT: "text",\n  NUMBER: "number",\n  '
FORM_PAIRS = [
    (
        "app/field-types.ts",
        "export const kinds = {\n  " + _KINDS + 'PASSWORD: "password",\n}',
        'export const db = {\n  PASSWORD: "password",\n}',
    ),
    (
        "app/kinds.py",
        'class Kind(Enum):\n    TEXT = "text"\n    PASSWORD = "password"\n'
        '    COLOR = "color"\n',
        'class Defaults:\n    TEXT = "text"\n    PASSWORD = "password"\n',
    ),
    (
        "app/download.py",
        "get(f\"/download?token={data['fileToken']}\")",
        'get("/download?token={' + V + '")',
    ),
    ("app/auth.py", 'token="bad-" + CALLER', f'token="bad-{V}-" + CALLER'),
    ("app/auth.ts", 'apiKey = "key_" + name', f'apiKey = "{V}" + name'),
    ("app/auth.py", 'token = "bad-" + CALLER', 'password = "bad-" + CALLER'),
]

# Tables, as a spreadsheet, a CSV file or a document converts them (#629).
def _table(*rows):
    head, *body = [" | ".join(r) for r in rows]
    rule = " | ".join("---" for _ in rows[0])
    return "\n".join(f"| {line} |" for line in (head, rule, *body))


TABLE_PAIRS = [
    (
        "header column",
        _table(("user", "password"), ("svc", "<your-password>")),
        _table(("user", "password"), ("svc", V)),
    ),
    (
        "header after a title row",
        _table(("Accounts", "", ""), ("Service", "Admin Password", "Notes"),
               ("billing", "********", "rotate")),
        _table(("Accounts", "", ""), ("Service", "Admin Password", "Notes"),
               ("billing", V, "rotate")),
    ),
    (
        "neighbouring cell",
        _table(("name", "value"), ("DB_PASSWORD", "string")),
        _table(("name", "value"), ("DB_PASSWORD", V)),
    ),
    (
        "no header row",
        _table(("billing", "api_key", "description")),
        _table(("billing", "api_key", V)),
    ),
    (
        "a plain word as a password",
        _table(("field", "password", "notes"), ("a", "Yes", "b")),
        _table(("field", "password", "notes"), ("a", "changeme", "b")),
    ),
    (
        "a route in a cell",
        _table(("Question", "Route", "Status"),
               ("H-1", "POST /api/users/forgot-password", "evaluable"),
               ("H-2", "reset-password", "evaluable")),
        _table(("Question", "Route", "Status"), ("H-1", "DB_PASSWORD", V)),
    ),
    (
        "tokens that are words",
        _table(("token", "meaning"), ("lambda", "an anonymous function")),
        _table(("token", "meaning"), (V, "the deploy token")),
    ),
    (
        "a description of fields",
        _table(("Parameter", "Type", "Description"),
               ("password", "string", "The user's password"),
               ("api_key", "Optional[str]", "Your key")),
        _table(("Parameter", "Default"), ("password", "mealie2024")),
    ),
]


@pytest.mark.parametrize(
    "harmless, credential",
    [pair[1:] for pair in TABLE_PAIRS],
    ids=[pair[0] for pair in TABLE_PAIRS],
)
def test_table_cells(harmless, credential):
    assert screen_text("notes.md", harmless) is None
    assert screen_text("notes.md", credential) == "credential_value"
    assert screen_document(credential) == "credential_value"


def test_a_converted_spreadsheet_is_refused():
    """The exact form the converter gives a CSV or XLSX file."""
    converted = (
        "| service   | username   | password     |\n"
        "|-----------|------------|--------------|\n"
        f"| billing   | svc        | {V} |\n"
    )
    assert screen_document(converted) == "credential_value"


ALWAYS = [
    "-----BEGIN RSA PRIVATE KEY-----",
    "ghp_" + "A1b2C3d4" * 4,
    "AKIA" + "Q7X2" * 4,
    "https://hooks.slack.com/services/" + "T0AAAAAAA/B0BBBBBBB/" + "c1D2" * 6,
    "https://discord.com/api/webhooks/" + "1" * 18 + "/" + "e3F4" * 12,
]


@pytest.mark.parametrize(
    "path, harmless, credential", CODE_PAIRS + PROSE_PAIRS + RULED_PAIRS + FORM_PAIRS
)
def test_paired_look_alikes(path, harmless, credential):
    assert screen_text(path, harmless + "\n") is None, harmless
    assert screen_text(path, credential + "\n"), credential


@pytest.mark.parametrize("path", ["a.py", "a.ts", "a.rs", "a.java", "a.md", "a.yml"])
@pytest.mark.parametrize("value", ALWAYS)
def test_recognised_formats_are_credentials_in_every_context(path, value):
    # Even where the name would otherwise read as the name of a thing.
    assert screen_text(path, f"COLUMN_TOKEN = {Q}{value}{Q}\n")


@pytest.mark.parametrize(
    "text",
    [
        "password: <your-password>\n",
        "password: changeme\n",
        "COLUMN_TOKEN: token\n",
    ],
)
def test_configuration_files_keep_spec_025_judgement(text):
    assert screen_text("docker-compose.yml", text) == "credential_value"


@pytest.mark.parametrize(
    "path, line",
    [
        # A passphrase is a sentence: the sentence rule is not for passwords.
        ("a.py", 'password = "the correct horse battery staple"'),
        ("a.py", 'token = "open sesame now"'),
        # A real host and lower-case words: it would work as written.
        ("a.md", "postgresql://user:pw@127.0.0.1:55432/postgres"),
        # A quoted example in prose is a literal value.
        ("a.md", 'test dummies (`password="secret"`) only'),
    ],
)
def test_rulings_do_not_reach_these(path, line):
    assert screen_text(path, line + "\n")


def test_the_rule_name_never_carries_the_value():
    assert V not in screen_text("a.py", f'password = "{V}"')


@pytest.mark.parametrize("path", ["a.py", "a.md"])
def test_hostile_lines_do_not_stall_screening(path):
    hostile = [
        "password" * 40_000,
        "password = " + "(" * 100_000,
        "token: " + "a." * 100_000,
        "secret=" + '"' * 100_000,
        "--token " * 20_000,
        "?token=" * 20_000,
        "password://" * 20_000,
    ]
    started = time.monotonic()
    for text in hostile:
        screen_text(path, text)
    assert time.monotonic() - started < 10

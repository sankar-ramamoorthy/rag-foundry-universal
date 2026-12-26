"""#548 (spec 026 FR-004, FR-005): the six gaps of the 2026-12-26 assessment.

Each pair puts a variable reference, an illustrative placeholder or ordinary
wording beside a credential literal in the same context. Every value is made up.
"""

import pytest

from src.core.screening.decision import screen_document, screen_text

pytestmark = pytest.mark.unit

V = "Zq7xPlanted9"
LONG = "a1b2c3d4" * 4

# (path, harmless, credential)
PAIRS = [
    # B1: unquoted values in comments and docstrings
    ("a.py", "# DB_PASSWORD=db_password", f"# DB_PASSWORD={V}"),
    ("a.py", "# password: the password of the user", "# password: changeme"),
    ("a.py", "# password = get_password()", f"# password = {V}  # old"),
    ("a.py", "# token = settings.api_token", "# password: hunter2"),
    ("a.py", "# password: <your-password>", f"x = 1  # password: {V}"),
    ("a.py", "# API_KEY=your-api-key", f"# API_KEY={V}"),
    ("a.py", "# SECRET_KEY=YOUR_SECRET_KEY", f"# SECRET_KEY={V}"),
    ("a.ts", "// password: required", f"// password: {V}"),
    ("a.ts", " * token: The token to revoke", f" * token: {V}"),
    ("a.java", "/* secret: see the vault */", f"/* secret: {V} */"),
    ("a.rs", "/// api_key: Option<String>", f"/// api_key={V}"),
    (
        "a.py",
        'def f():\n    """\n    password: User password\n    token: str\n    """',
        f'def f():\n    """Sign in.\n\n    password: {V}\n    """',
    ),
    # B2: ordinary code forms
    ("a.py", "password_min_length = 12", "password = 84521937"),
    ("a.py", "RESET_TOKEN_TTL = 86400", '{"password": 84521937}'),
    (
        "a.py",
        'password = (\n    os.environ["DB_PASSWORD"]\n)',
        f'password = (\n    "{V}"\n)',
    ),
    ("a.py", 'client = connect(\n    "db"\n)', f'password = SecretStr(\n    "{V}"\n)'),
    ("a.java", "config.setPassword(password);", f'config.setPassword("{V}");'),
    ("a.py", 'user.set_password(form.password)', f'user.set_password("{V}")'),
    ("a.java", 'props.put("password", password);', f'props.put("password", "{V}");'),
    ("a.java", 'props.put("passwordField", "pw");', f'map.put("apiKey", "{V}");'),
    (
        "a.java",
        'System.setProperty("db.password", env);',
        f'System.setProperty("db.password", "{V}");',
    ),
    (
        "a.java",
        'var m = Map.of("username", "svc", "password", pw);',
        f'var m = Map.of("username", "svc", "password", "{V}");',
    ),
    ("a.rs", "builder.password(&cfg.password)", f'builder.password("{V}")'),
    ("a.py", 'd = dict([("password", value)])', f'd = dict([("password", "{V}")])'),
    ("a.java", 'x.getPassword("primary");', f'x.password("{V}");'),
    # B3: names
    ("a.py", "encryption_key = load_key()", f'encryption_key = "{V}"'),
    ("a.ts", "const signingKey = keys.current;", f'const signingKey = "{V}";'),
    ("a.py", 'sort_key = "name"', f'account_key = "{V}"'),
    ("a.ts", "const r = { pass: true };", f'const auth = {{ pass: "{V}" }};'),
    ("a.py", 'PASS = "pass"\nFAIL = "fail"', f'smtp = {{"pass": "{V}"}}'),
    ("a.md", "**Second pass:** resolution", f'pass: "{V}"'),
    ("a.md", "- **One merge pass**: `join_rows` replaces the old loop", f"pass: {V}"),
    ("a.md", "the second pass: it's what the first one missed", f"pass: {V}"),
    ("a.yml", "pass: true\n", f"pass: {V}\n"),
    # B4: a token as the user name of an address; AccountKey in text
    ("a.py", 'u = "https://git@github.com/o/r"', f'u = "https://{LONG}@host/o/r"'),
    ("a.md", "git clone https://<token>@github.com/o/r", f"https://{LONG}@host/r"),
    (
        "a.md",
        "AccountName=demo;AccountKey=<key>;",
        f"AccountName=demo;AccountKey={V}{V}==;",
    ),
    # B6: commands and headers
    ("a.md", "curl -u user:password https://h.example", f"curl -u admin:{V} http://h"),
    ("a.md", 'curl -u "$USER:$PASS" http://h', f'curl --user "svc:{V}" http://h'),
    ("a.md", "curl -u admin:<password> http://h", f"curl -su admin:{V} http://h"),
    ("a.md", "curl -X POST http://h \\\n  -d @f", f"curl http://h \\\n  -u a:{V}"),
    ("a.md", "docker run -u 1000:1000 app", "curl -u elastic:changeme http://h"),
    ("a.md", "mysql -u root -p mydb", f"mysql -u root -p{V} mydb"),
    ("a.md", "mysqldump -uroot -p$MYSQL_PASSWORD db", f"mysqldump -p{V} db"),
    ("a.md", "docker run --name mysql -p3306:3306 mysql", f"mariadb -p'{V}'"),
    ("a.md", "sshpass -p \"$PASS\" ssh host", f"sshpass -p {V} ssh host"),
    ("a.md", "Authorization: Bearer <token>", f"Authorization: Bearer {LONG}"),
    ("a.md", "Authorization: Bearer YOUR_TOKEN", f'-H "Authorization: Bearer {V}"'),
    (
        "a.py",
        'h = {"Authorization": f"Bearer {token}"}',
        f'h = {{"Authorization": "Bearer {V}"}}',
    ),
    ("a.ts", "// curl -u user:password http://h", f"// curl -u svc:{V} http://h"),
]


@pytest.mark.parametrize("path, harmless, credential", PAIRS)
def test_gap_pairs(path, harmless, credential):
    assert screen_text(path, harmless + "\n") is None, harmless
    assert screen_text(path, credential + "\n"), credential


# B5: an upload is judged as the same file in a repository would be.
@pytest.mark.parametrize(
    "name, text",
    [
        ("values.yaml", f"env:\n  - name: DB_PASSWORD\n    value: {V}\n"),
        ("values.yml", f"password:\n  {V}\n"),
        ("settings.json", f'{{"name": "api_key", "value": "{V}"}}'),
        ("app.py", "password = 84521937\n"),
        (".env", "anything\n"),
        ("credentials.txt", "anything\n"),
    ],
)
def test_an_upload_is_judged_by_its_name(name, text):
    assert screen_document(text, name)


def test_an_ordinary_upload_is_still_prose():
    assert screen_document("password: <your-password>\n", "notes.txt") is None
    assert screen_document("Notes on passwords.\n", "guide.pdf") is None


def test_name_judgement_needs_a_name():
    assert screen_document("anything\n") is None

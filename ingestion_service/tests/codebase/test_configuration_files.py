"""Spec 025 (#547): credential screening and collection of configuration files.

Every credential here is made up, and token formats are assembled at run time so
that no scanner reads them as real ones.
"""

import time

import pytest

from src.core.codebase.configuration_files import (
    collect_configuration,
    find_credential,
)

pytestmark = pytest.mark.unit

PLANTED = "Zq7xPlanted9"
TOKEN_BODY = "A1b2C3d4" * 8


@pytest.mark.parametrize(
    "path,text",
    [
        ("docker-compose.yml", f"POSTGRES_PASSWORD: {PLANTED}\n"),
        ("docker-compose.yml", f"  - DB_PASSWORD={PLANTED}\n"),
        ("docker-compose.yml", f"url: postgresql://app:{PLANTED}@db:5432/app\n"),
        ("docker-compose.yml", f"url: redis://:{PLANTED}@cache:6379\n"),
        ("docker-compose.yml", f"url: postgres://${{U:-admin}}:{PLANTED}@db/x\n"),
        ("docker-compose.yml", f"PASSWORD: ${{DB_PASSWORD:-{PLANTED}}}\n"),
        ("docker-compose.yml", f"command: redis-server --requirepass {PLANTED}\n"),
        ("docker-compose.yml", f'command: ["redis", "--requirepass", "{PLANTED}"]\n'),
        ("app.yaml", f"db:\n  password:\n    {PLANTED}\n"),
        ("app.yaml", f"env:\n  - name: API_KEY\n    value: {PLANTED}\n"),
        ("app.yaml", f"clientSecret: {PLANTED}\n"),
        ("package.json", f'{{"password":"{PLANTED}"}}'),
        ("app.yaml", "password: 12345678\n"),
        ("app.yaml", f"password: |\n  {PLANTED}\n"),
        ("app.yaml", "password: changeme\n"),
        ("package.json", f'{{"config": {{"authToken": "{PLANTED}"}}}}'),
        ("pyproject.toml", f'[tool.x]\nsecret_access_key = "{PLANTED}"\n'),
        ("pom.xml", f"<server><password>{PLANTED}</password></server>\n"),
        ("Dockerfile", f"ENV API_TOKEN {PLANTED}\n"),
        ("Dockerfile", f"ARG PGPASSWORD={PLANTED}\n"),
        ("requirements.txt", f"--index-url https://u:{PLANTED}@pkgs.example/s\n"),
        ("app.yaml", "key: " + "AKIA" + "ABCDEFGH12345678" + "\n"),
        ("app.yaml", "t: " + "ghp_" + TOKEN_BODY + "\n"),
        ("app.yaml", "t: " + "sk-ant-" + TOKEN_BODY + "\n"),
        ("app.yaml", "t: " + "-----BEGIN RSA " + "PRIVATE KEY-----\nabc\n"),
        ("k8s.yaml", "apiVersion: v1\nkind: Secret\ndata:\n  x: aGVsbG8=\n"),
        ("chart.yaml", "kind: 'Secret'\nmetadata:\n  name: {{ .Name }}\n"),
    ],
)
def test_planted_credentials_are_found_and_never_echoed(path, text):
    rule = find_credential(path, text)

    assert rule
    assert PLANTED not in rule and TOKEN_BODY not in rule


@pytest.mark.parametrize(
    "path,text",
    [
        ("docker-compose.yml", "POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}\n"),
        ("docker-compose.yml", "  - DB_PASSWORD=$DB_PASSWORD\n"),
        ("docker-compose.yml", "  - DB_PASSWORD\n"),
        ("docker-compose.yml", "PASSWORD: ${DB_PASSWORD:?set it}\n"),
        ("docker-compose.yml", "PASSWORD: ${DB_PASSWORD:-}\n"),
        ("docker-compose.yml", "url: postgresql://${U}:${P}@db:5432/app\n"),
        ("docker-compose.yml", "url: http://llm_service:8000\n"),
        ("docker-compose.yml", "PASSWORD_FILE: /run/secrets/db\n"),
        ("docker-compose.yml", "volumes:\n  - gateway-token:/gateway-token\n"),
        ("ci.yaml", "token: ${{ secrets.DEPLOY }}\n"),
        ("chart.yaml", "password: {{ .Values.password }}\n"),
        ("chart.yaml", "kind: SealedSecret\n"),
        ("app.yaml", "secretName: tls-cert\nsecrets:\n  db:\n    file: ./x\n"),
        ("app.yaml", "password:\npassword: null\npassword: ~\npassword: ''\n"),
        ("app.yaml", "max_tokens: 1024\nnum_token: 5\ntoken: 3600\n"),
        ("app.yaml", "token_url: https://auth.example/token\n"),
        ("pyproject.toml", '[project]\ndependencies = ["tokenizers>=0.1"]\n'),
        ("package.json", '{"dependencies": {"jsonwebtoken": "^9.0.0"}}'),
        ("package.json", '{"dependencies": {"csrf-token": "~1.2"}}'),
        ("Cargo.toml", '[dependencies]\nsecret = { version = "0.10" }\n'),
        ("requirements.txt", "jsonwebtoken==9.0.0\ncsrf-token>=1.2.3\n"),
        ("Dockerfile", "ENV API_TOKEN=$API_TOKEN\nARG SECRET\n"),
        ("Dockerfile", "RUN tool --password-file /run/x --password $PW\n"),
        ("pom.xml", "<password>${env.PASSWORD}</password>\n"),
    ],
)
def test_ordinary_configuration_is_not_withheld(path, text):
    assert find_credential(path, text) is None


@pytest.mark.parametrize(
    "text",
    [
        "a" * 1_000_000,
        "<a " * 300_000,
        "password" + " " * 1_000_000,
        'password: "' + "x\\" * 400_000,
        "x://" + "a:" * 400_000,
        "--" * 500_000,
    ],
    ids=["word", "open-tags", "spaces", "quote", "url", "dashes"],
)
def test_hostile_text_does_not_stall_screening(text):
    started = time.monotonic()
    find_credential("notes.txt", text)

    assert time.monotonic() - started < 20


def test_collection_stores_screens_and_reports(tmp_path):
    def write(name, data):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    files = [
        write("pyproject.toml", b'[project]\r\nname = "x"\r\n'),
        write("requirements.txt", b""),
        write("docker-compose.yml", f"PASSWORD: {PLANTED}\n".encode()),
        write("config/secrets.yml", b"a: 1\n"),
        write("big.yaml", b"a: 1\n" * 100),
        write("latin.yaml", b"name: \xe9\n"),
        write("nul.yaml", b"a: \x00\n"),
        write("notes.txt", b"not allowed\n"),
        write(".env.example", b"a=1\n"),
    ]

    texts, unstored = collect_configuration(files, tmp_path, max_bytes=200)

    assert texts == {
        "pyproject.toml": '[project]\nname = "x"\n',
        "requirements.txt": "",
    }
    assert {item.path: item.reason for item in unstored} == {
        "docker-compose.yml": "credential_detected",
        "config/secrets.yml": "secret_file_name",
        "big.yaml": "too_large",
        "latin.yaml": "not_text",
        "nul.yaml": "not_text",
        ".env.example": "secret_file_name",
    }


def test_a_file_known_by_name_to_hold_secrets_is_never_opened(tmp_path, monkeypatch):
    path = tmp_path / "credentials.yaml"
    path.write_text("a: 1\n", "utf-8")

    def refuse(*args, **kwargs):
        raise AssertionError("the file was opened")

    monkeypatch.setattr("pathlib.Path.read_bytes", refuse)
    monkeypatch.setattr("pathlib.Path.read_text", refuse)
    monkeypatch.setattr("builtins.open", refuse)

    texts, unstored = collect_configuration([path], tmp_path, max_bytes=100)

    assert texts == {}
    assert unstored[0].reason == "secret_file_name"


def test_a_screening_failure_withholds_the_file(tmp_path, monkeypatch):
    path = tmp_path / "app.yaml"
    path.write_text("a: 1\n", "utf-8")

    def boom(*args):
        raise RuntimeError("screening broke")

    monkeypatch.setattr(
        "src.core.codebase.configuration_files.find_credential", boom
    )

    texts, unstored = collect_configuration([path], tmp_path, max_bytes=100)

    assert texts == {}
    assert unstored[0].reason == "screening_failed"

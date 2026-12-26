"""A small repository with planted, made-up credentials and unique markers."""

from pathlib import Path

V = "Zq7xPlanted9"
# Each withheld file also carries a marker that is not a secret, so a leak of
# any part of it is detected, not only of the credential (SC-008).
MARKERS = ("MARKER_CODE_7f3a", "MARKER_DOC_91bc", "MARKER_TS_55de")

FILES = {
    "app/__init__.py": "",
    "app/settings.py": (
        f'# MARKER_CODE_7f3a\nPASSWORD = "{V}"\n\n\n'
        "class Settings:\n    pass\n\n\n"
        "def load_vault_settings():\n    return Settings()\n"
    ),
    "app/main.py": (
        "import os\n\nimport requests\n\n"
        "from app.settings import load_vault_settings\n"
        "from app import util\n\n\n"
        "def run():\n"
        '    password = os.getenv("DB_PASSWORD")\n'
        "    load_vault_settings()\n"
        "    requests.get(util.address())\n"
        "    return password\n"
    ),
    "app/util.py": 'def address():\n    return "https://h.example"\n',
    "web/client.ts": f'// MARKER_TS_55de\nexport const apiKey = "{V}";\n',
    "docs/setup.md": f"# Setup MARKER_DOC_91bc\n\nPASSWORD={V}\n",
    "README.md": "# Demo\n\nSet `PASSWORD=<your-password>`.\n",
    ".env": f"PASSWORD={V}\n",
    "deploy/server.pem": f"{V}\n",
    "LICENSE": "Demo licence text.\n",
}


def write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root

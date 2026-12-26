"""The credential rules of spec 025 (#547), shared by every screening profile.

Moved unchanged from ``codebase/configuration_files.py`` (#548). Screening is
pattern-based and cannot find every credential. It returns the name of the rule
that matched, never the matched value, and nothing here logs file content.

Every pattern uses bounded repetition and only starts at the beginning of a
word, so a hostile file cannot stall ingestion.
"""

from __future__ import annotations

import json
import re
import tomllib
from typing import Iterator

import yaml

# A variable or template reference stands for a value defined elsewhere.
_REFERENCE = "\x1a"
_DEFAULTED = re.compile(r"\$\{[A-Za-z_][\w.]{0,128}:?[-=]([^{}]{0,512})\}")
_REFERENCES = re.compile(
    r"\$\{\{[^{}]{0,256}\}\}"  # CI expressions
    r"|\{\{[^{}]{0,512}\}\}"  # templates
    r"|\$\{[^{}]{0,256}\}"
    r"|\$\([A-Za-z_]\w{0,128}\)"
    r"|\$[A-Za-z_]\w{0,128}"
    r"|%\([A-Za-z_]\w{0,128}\)s"
)

_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----")
_TOKEN_FORMATS = re.compile(
    r"(?<![A-Za-z0-9_-])(?:"
    r"(?:AKIA|ASIA)[0-9A-Z]{16}"
    r"|gh[pousr]_[A-Za-z0-9]{30}"
    r"|github_pat_[A-Za-z0-9_]{30}"
    r"|glpat-[A-Za-z0-9_-]{20}"
    r"|xox[abposr]-[A-Za-z0-9-]{10}"
    r"|AIza[0-9A-Za-z_-]{35}"
    r"|(?:sk|rk)_live_[A-Za-z0-9]{16}"
    r"|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32}"
    r"|npm_[A-Za-z0-9]{36}"
    r"|pypi-AgE[A-Za-z0-9_-]{50}"
    r"|gsk_[A-Za-z0-9]{32}"
    r"|nvapi-[A-Za-z0-9_-]{32}"
    r"|hf_[A-Za-z0-9]{30}"
    r"|eyJ[A-Za-z0-9_-]{10,2048}\.eyJ[A-Za-z0-9_-]{10,4096}\.[A-Za-z0-9_-]{10}"
    r")"
)
_URL_PASSWORD = re.compile(
    r"(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]{0,32}://"
    r"[^/\s:@'\"]{0,256}:([^\s/@'\"]{1,1024})@"
)
# A token given as the user name of an address. Without a password only a value
# that looks generated counts: `git@` and `user@` are names.
_URL_TOKEN = re.compile(
    r"(?<![A-Za-z0-9+.-])(?:git\+)?https?://(?P<user>[A-Za-z0-9._~%+=-]{16,1024})@"
)
_VALUE = r"""("(?:[^"\\\n]|\\.){0,4096}"|'[^'\n]{0,4096}'|[^\s,;#}\]]{0,4096})"""
_ASSIGNMENT = re.compile(
    r"(?<![\w.-])(?P<name>[A-Za-z_][\w.-]{0,128})(?P<quote>[\"']?)[ \t]{0,64}"
    r"(?P<separator>:=|=>|=|:)(?P<space>[ \t]{0,64})(?P<value>" + _VALUE[1:-1] + r")"
)
_DOCKER_VARIABLE = re.compile(
    r"^[ \t]{0,64}(?:ENV|ARG)[ \t]{1,64}([A-Za-z_]\w{0,128})[ \t]{1,64}" + _VALUE,
    re.MULTILINE,
)
_FLAG = re.compile(
    r"(?<![\w-])--([A-Za-z][\w-]{0,64})"
    # `--flag=value`, `--flag value` and `"--flag", "value"`.
    r"(?:=|[ \t]{1,16}|[\"'][ \t]{0,16},[ \t]{0,16}[\"']?)" + _VALUE
)
_XML_ELEMENT = re.compile(
    r"<([A-Za-z_][\w.:-]{0,128})(?:[ \t][^<>]{0,256})?>([^<]{1,4096})</\1>"
)
_KUBERNETES_SECRET = re.compile(
    r"^[ \t-]{0,16}[\"']?kind[\"']?[ \t]{0,8}:[ \t]{0,8}[\"']?Secret[\"']?"
    r"[ \t]{0,8},?[ \t]{0,8}(?:#.*)?$",
    re.MULTILINE,
)

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_SEPARATORS = re.compile(r"[_.\-]+")
_PASSWORD_WORDS = ("password", "passwd", "passphrase", "pwd", "requirepass")
_OTHER_WORDS = ("secret", "token", "apikey", "credential")
_KEY_QUALIFIERS = frozenset(
    {"api", "access", "secret", "private", "auth", "encryption", "signing", "account"}
)
_EMPTY_VALUES = frozenset(
    {"", "null", "~", "none", "true", "false", "nil", "{}", "[]"}
)
_VERSION = re.compile(
    r"(?:[\^~<>=!]{1,3}[ \t]{0,4})?v?\d{1,6}(?:\.(?:\d{1,6}|\*|x)){1,4}"
    r"(?:[-+][\w.]{1,64})?(?:[ \t]{0,4},.{0,128})?"
)


def _credential_name(name: str) -> str | None:
    """"password" or "other" when a name denotes a credential, judged by its
    last part: `db_password` does, `password_file` and `max_tokens` do not."""
    parts = [
        part.rstrip("0123456789")
        for part in _SEPARATORS.split(_CAMEL.sub("_", name).lower())
    ]
    parts = [part for part in parts if part]
    if not parts:
        return None
    if parts == ["pass"]:  # alone only: `first_pass` is a step, not a secret
        return "other"
    last = parts[-1]
    if last.endswith(_PASSWORD_WORDS):
        return "password"
    if last.endswith(_OTHER_WORDS):
        return "other"
    qualified = len(parts) > 1 and parts[-2] in _KEY_QUALIFIERS
    if last == "key" and qualified:
        return "other"
    if parts[-3:] == ["secret", "key", "base"]:
        return "other"
    return None


def _is_literal(value: str, kind: str) -> bool:
    """Whether a value is itself a credential rather than absent, a reference,
    a flag or a version."""
    value = value.strip().rstrip(",").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].strip()
    value = value.lstrip("=").strip()
    if value.lower() in _EMPTY_VALUES:
        return False
    # Only reference marks and punctuation left: defined elsewhere. A block
    # scalar indicator is punctuation too, and is a value.
    if _REFERENCE in value and not any(c.isalnum() for c in value):
        return False
    if value.startswith(("*", "-", "<<")) or value in ("{", "["):
        return False
    if _VERSION.fullmatch(value):
        return False
    if value.isdigit():
        return kind == "password"
    return True


def _is_url_token(user: str) -> bool:
    """Whether an address's user name, given alone, looks like a token."""
    return sum(c.isdigit() for c in user) >= 2 and any(c.isalpha() for c in user)


def _named(name: str, value: str) -> bool:
    kind = _credential_name(name)
    return kind is not None and _is_literal(value, kind)


def _resolve_references(text: str) -> str:
    """Replace references with a mark, keeping a literal default in the text."""
    for _ in range(3):  # nested defaults
        text, changed = _DEFAULTED.subn(
            lambda m: m.group(1) or _REFERENCE, text
        )
        if not changed:
            break
    return _REFERENCES.sub(_REFERENCE, text)


def _documents(path: str, text: str) -> list:
    """Parsed form of structured files, or nothing when it does not parse."""
    name = path.rsplit("/", 1)[-1].lower()
    try:
        if name.endswith(".toml"):
            return [tomllib.loads(text)]
        if name.endswith(".json"):
            return [json.loads(text)]
        if name.endswith((".yml", ".yaml")):
            loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
            return list(yaml.load_all(text, Loader=loader))
    except Exception:  # templates and hostile input: the line rules still apply
        return []
    return []


def _mappings(documents: list) -> Iterator[dict]:
    """Every mapping, without recursion; shared nodes are visited once."""
    stack, seen = list(documents), set()
    while stack:
        item = stack.pop()
        if not isinstance(item, (dict, list)) or id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, dict):
            yield item
            stack.extend(item.values())
        else:
            stack.extend(item)


def _structured_rule(path: str, text: str) -> str | None:
    """Values on a following line, and `name`/`value` pairs."""
    for mapping in _mappings(_documents(path, text)):
        if mapping.get("kind") == "Secret":
            return "kubernetes_secret"
        for key, value in mapping.items():
            if isinstance(value, (str, int)) and not isinstance(value, bool):
                if _named(str(key), _resolve_references(str(value))):
                    return "credential_value"
        name, value = mapping.get("name"), mapping.get("value")
        if isinstance(name, str) and isinstance(value, (str, int)):
            if _named(name, _resolve_references(str(value))):
                return "credential_value"
    return None


def find_credential(path: str, text: str) -> str | None:
    """Name of the rule that matched, or None. Never the matched value."""
    text = text.lstrip("\ufeff").replace(_REFERENCE, " ")
    if _PRIVATE_KEY.search(text):
        return "private_key"
    if _TOKEN_FORMATS.search(text):
        return "token_format"
    if _KUBERNETES_SECRET.search(text):
        return "kubernetes_secret"
    return _value_rule(_resolve_references(text)) or _structured_rule(path, text)


def _url_rule(resolved: str) -> str | None:
    for match in _URL_PASSWORD.finditer(resolved):
        if _is_literal(match.group(1), "password"):
            return "url_password"
    for match in _URL_TOKEN.finditer(resolved):
        if _is_url_token(match["user"]):
            return "url_credential"
    return None


def _value_rule(resolved: str) -> str | None:
    """The line rules for a literal value, on text with references resolved."""
    if found := _url_rule(resolved):
        return found
    for match in _ASSIGNMENT.finditer(resolved):
        # `volume:/path` and `image:tag` are single strings, not a name and a
        # value: a bare colon needs a space or a quote to separate them.
        joined = match["separator"] == ":" and not match["space"]
        if joined and not match["quote"] and match["value"][:1] not in "\"'":
            continue
        if _named(match["name"], match["value"]):
            return "credential_value"
    for pattern in (_DOCKER_VARIABLE, _FLAG, _XML_ELEMENT):
        for match in pattern.finditer(resolved):
            if _named(match.group(1), match.group(2)):
                return "credential_value"
    return None

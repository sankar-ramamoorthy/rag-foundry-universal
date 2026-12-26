"""#548: credential detection in source code and prose (spec 026 FR-025).

The context is the matched line only: name, operator and value. Nothing is
parsed. A named value is not a credential only when it is a generic placeholder
by its form, an ordinary URL component, the name of a thing, or plainly read
from somewhere else. Anything the line does not settle is a credential. A
private key, a recognised key format, a password in a URL (other than an
illustrative address) and a credential-bearing query parameter are credentials
in every context.

Returns the name of the rule that matched, never the value. Every pattern uses
bounded repetition.
"""

from __future__ import annotations

import re
from typing import Iterator

from src.core.screening import rules

_HINT = re.compile(
    r"(?i)pass|pwd|secret|token|key|credential|sig|auth|://|-----BEGIN"
)
_WEBHOOK = re.compile(
    r"hooks\.slack\.com/services/T[A-Za-z0-9]{6,16}/B[A-Za-z0-9]{6,16}"
    r"/[A-Za-z0-9]{18,40}"
    r"|discord(?:app)?\.com/api/webhooks/\d{15,25}/[A-Za-z0-9_-]{40,100}"
)

# --- generic placeholders, by form ------------------------------------------

_PLACEHOLDER = re.compile(
    r"<[^<>\n]{0,128}>|\$\{\{[^{}\n]{0,128}\}\}|\$\{[^{}\n]{0,128}\}"
    r"|\{\{[^{}\n]{0,128}\}\}|\{[^{}\n]{0,128}\}"
    r"|%\([A-Za-z_]\w{0,64}\)s|%[sdr]"
    r"|\$\([A-Za-z_]\w{0,64}\)|\$[A-Za-z_]\w{0,64}"
)
_MASK = re.compile(r"(?:[A-Za-z]{0,5}[-_])?(?:\*{3,}|x{3,}|X{3,}|•{3,}|\.{3,}|…+)")
_BIND = re.compile(r"\?|:[A-Za-z_]\w{0,64}|\$\d{1,3}|@[A-Za-z_]\w{0,64}")
_SCHEME = re.compile(r"(?i)^(?:bearer|basic|token)[ \t]+")


def _is_placeholder(value: str) -> bool:
    """Whether the whole value is template syntax, a mask or a bind marker. A
    default inside a variable reference is judged as a value."""
    value = rules._DEFAULTED.sub(lambda m: m.group(1), value)
    value = _SCHEME.sub("", value.strip())
    if _MASK.fullmatch(value) or _BIND.fullmatch(value):
        return True
    rest, found = _PLACEHOLDER.subn("", value.replace(rules._REFERENCE, "{}"))
    return found > 0 and not any(c.isalnum() for c in rest)


# --- ordinary URL components and names of things -----------------------------

_URL = re.compile(
    r"(?:https?://[^/\s@?#]{1,256})?(?P<path>\.{0,2}/?[^\s?#]{0,1024})"
    r"(?:\?[^\s#]{0,1024})?(?:#[^\s]{0,256})?"
)
_SEGMENT = re.compile(
    r"[A-Za-z]{1,40}\d{0,3}(?:[-_.][A-Za-z0-9]{1,40}){0,12}|\d{1,6}|\.{1,2}"
    r"|\.well-known|\{[^{}/]{0,64}\}|\$\{[^{}/]{0,64}\}|:[A-Za-z_]\w{0,64}"
    r"|<[^<>/]{0,64}>|\[[^\[\]/]{0,64}\]"
)
_ROUTE_PARAMETER = re.compile(r"^[{$:<\[]")
_THING_WORDS = frozenset(
    {
        "pk", "field", "column", "col", "header", "param", "parameter",
        "cookie", "key", "attr", "attribute", "prop", "property", "claim",
    }
)
_SERVICE_WORDS = frozenset(
    {"db", "database", "mysql", "postgres", "pg", "redis", "smtp", "mail",
     "ftp", "ssh", "proxy", "admin", "root", "user"}
)
_IDENTIFIER = re.compile(r"[A-Za-z_]{1,40}(?:[-_][A-Za-z]{1,40}){0,6}\d{0,2}")


def _plain_segment(segment: str) -> bool:
    if _ROUTE_PARAMETER.match(segment):
        return _SEGMENT.fullmatch(segment) is not None
    mixed = any(c.isdigit() for c in segment) and any(c.isalpha() for c in segment)
    if len(segment) >= 16 and mixed:
        return False
    return len(segment) < 32 and _SEGMENT.fullmatch(segment) is not None


# Under a password or secret name a path must read as a route or file path that
# says what it is about: lower-case words, one of them naming the subject.
_ROUTE_WORD = re.compile(
    r"[a-z]{1,30}(?:[-_][a-z]{1,30}){0,8}|v\d{1,2}"
    r"|\{[^{}/]{0,64}\}|:[A-Za-z_]\w{0,64}|<[^<>/]{0,64}>"
)
_ROUTE_SUBJECT = re.compile(
    r"password|passwd|pwd|secret|token|credential|auth|login"
)


def _is_route_naming_its_subject(path: str) -> bool:
    segments = [s for s in path.split("/") if s]
    return (
        path.startswith("/")
        and len(segments) > 1
        and all(_ROUTE_WORD.fullmatch(s) for s in segments)
        and any(_ROUTE_SUBJECT.search(s) for s in segments)
    )


def _is_url_component(name: str, value: str) -> bool:
    """A path or address of plain words. Under a password or secret name it
    must also name its subject."""
    if "/" not in value:
        return False
    match = _URL.fullmatch(value)
    if not match:
        return False
    if _kind(name) == "password" or "secret" in name.lower():
        return _is_route_naming_its_subject(match["path"])
    return all(_plain_segment(s) for s in match["path"].split("/") if s)


# --- authentication mechanisms -----------------------------------------------

# A mechanism written as its identifier is a marker for how someone signs in,
# not what they sign in with. Lower case stays a value: it can be a password.
_MECHANISMS = frozenset(
    {"LDAP", "OIDC", "SAML", "SSO", "OAuth", "OAuth2", "OAUTH", "OAUTH2",
     "OpenID", "OPENID", "Kerberos", "KERBEROS", "NTLM", "REVERSE_PROXY"}
)


def _parts(name: str) -> list[str]:
    split = rules._SEPARATORS.split(rules._CAMEL.sub("_", name).lower())
    return [part for part in split if part]


def _is_name_of_thing(name: str, value: str) -> bool:
    """`PK_TOKEN = "token"`: the name says it holds the name of a field, column,
    header, parameter, cookie or key, and the value is a plain identifier."""
    qualified = _THING_WORDS.intersection(_parts(name)[:-1])
    return bool(qualified) and _IDENTIFIER.fullmatch(value) is not None


def _kind(name: str) -> str | None:
    """The shared judgement of a name, plus ``DB_PASS`` and its like."""
    kind = rules._credential_name(name)
    if kind:
        return kind
    parts = _parts(name)
    if len(parts) > 1 and parts[-1] == "pass" and parts[-2] in _SERVICE_WORDS:
        return "password"
    return None


def _literal_is_credential(name: str, value: str) -> bool:
    """A literal value given to ``name``."""
    kind = _kind(name)
    if kind is None:
        return False
    value = value.strip()
    if value.lower() in rules._EMPTY_VALUES or rules._VERSION.fullmatch(value):
        return False
    if value in _MECHANISMS or (kind != "password" and _is_sentence(value)):
        return False
    if value.isdigit():
        return kind == "password"
    return not (
        _is_placeholder(value)
        or _is_url_component(name, value)
        or _is_name_of_thing(name, value)
    )


# --- illustrative connection addresses ---------------------------------------

_USER_WORDS = frozenset({"user", "username"})
_PASSWORD_PLACE_WORDS = frozenset(
    {"password", "passwd", "pass", "pwd", "secret", "token"}
)
_HOST = re.compile(r"[^/\s:?#'\"`|)\]]{0,256}")
_PLACEHOLDER_HOST = re.compile(
    r"(?i)host|hostname|your-?host|server"
    r"|(?:[a-z0-9-]{1,63}\.){0,8}(?:example\.(?:com|org|net)|[a-z0-9-]{1,63}\.example)"
)


def _is_illustrative_address(line: str, match: re.Match) -> bool:
    """``user:password`` shown to say where they go: both are the words for
    themselves, and either they are written in capitals or the host is a
    placeholder too. With a real host in lower case it would work as written."""
    user = match.group(0).split("://", 1)[1].split(":", 1)[0]
    password = match.group(1)
    if user.lower() not in _USER_WORDS:
        return False
    if password.lower() not in _PASSWORD_PLACE_WORDS:
        return False
    if user.isupper() and password.isupper():
        return True
    host = _HOST.match(line, match.end()).group()
    return _PLACEHOLDER_HOST.fullmatch(host) is not None


# --- in every context --------------------------------------------------------

_QUERY = re.compile(
    r"[?&](?P<name>[A-Za-z_][\w.-]{0,64})="
    r"(?P<value><[^<>\n]{0,128}>|[^&\s\"'`#<>)\]\\]{1,512})"
)


def _in_every_context(line: str) -> str | None:
    if _WEBHOOK.search(line):
        return "webhook_address"
    for match in rules._URL_PASSWORD.finditer(line):
        value = match.group(1)
        if value == rules._REFERENCE or _is_placeholder(value):
            continue
        if not _is_illustrative_address(line, match):
            return "url_password"
    for match in _QUERY.finditer(line):
        name, value = match["name"].lower(), match["value"]
        if _is_placeholder(value):
            continue
        if rules._credential_name(match["name"]) or name in ("sig", "signature"):
            if value.lower() not in rules._EMPTY_VALUES:
                return "url_credential"
        elif name in ("key", "auth") and not _IDENTIFIER.fullmatch(value):
            return "url_credential"
    return None


# --- source code -------------------------------------------------------------

_LITERAL = (
    r'(?:"""[^\n]{0,1024}?"""|\'\'\'[^\n]{0,1024}?\'\'\''
    r'|"(?:[^"\\\n]|\\.){0,1024}"'
    r"|'(?:[^'\\\n]|\\.){0,1024}'"
    r"|`(?:[^`\\\n]|\\.){0,1024}`)"
)
_VALUE = r"(?:[rRbBuUfF]{1,2}(?=[\"'])|r#{1,4}(?=\"))?(?P<value>" + _LITERAL + ")"
_NAME = r"(?<![\w.-])(?P<name>[A-Za-z_][\w.-]{0,128})"
_ATOM = (
    r"(?:&[ \t]?)?(?:'\w{1,16}[ \t])?(?:mut[ \t])?[A-Za-z_][\w.:]{0,64}"
    r"(?:\[[^\]=\n]{0,64}\]|<[^>=\n]{0,64}>)?\??"
)
_ANNOTATION = (
    r"(?:[ \t]{0,8}:[ \t]{0,8}" + _ATOM
    + r"(?:[ \t]{0,4}\|[ \t]{0,4}" + _ATOM + r"){0,4})?"
)
_WRAPPER = (
    r"(?:(?:new[ \t]{1,4})?"
    r"(?:SecretStr|SecretBytes|Secret|String|str|bytes|Field|field|mapped_column)"
    r"(?:(?:::|\.)from)?\([ \t]{0,4}(?:default[ \t]{0,4}=[ \t]{0,4})?)?"
)
_CODE_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        # assignment, keyword argument, dictionary entry, comparison
        _NAME + r"(?:[\"'`]?[ \t]{0,4}\])?[\"'`]?" + _ANNOTATION
        + r"[ \t]{0,64}(?::=|=>|===|==|=|:)[ \t]{0,64}" + _WRAPPER + _VALUE,
        # the default of a lookup by name
        r"(?:getenv|environ\.get|\.get|env|config|getOrDefault|setdefault"
        r"|getProperty)\([ \t]{0,4}[\"'](?P<name>[A-Za-z_][\w.-]{0,128})[\"']"
        r"[ \t]{0,4},[ \t]{0,4}(?:default[ \t]{0,4}=[ \t]{0,4})?" + _VALUE,
        # a literal fallback
        _NAME + _ANNOTATION + r"[ \t]{0,8}(?::=|=|:)[^\n]{0,256}?"
        r"(?:\bor\b|\|\||\?\?|unwrap_or(?:_else)?\()[ \t]{0,8}" + _VALUE,
        r"(?:process\.env|import\.meta\.env)(?:\.|\[[\"'])"
        r"(?P<name>[A-Za-z_]\w{0,128})(?:[\"']\])?[ \t]{0,8}(?:\|\||\?\?)"
        r"[ \t]{0,8}" + _VALUE,
        # default=, after a declaration or a command-line option
        _NAME + _ANNOTATION
        + r"[ \t]{0,8}=[^\n]{0,256}?\bdefault(?:_value)?[ \t]{0,4}=[ \t]{0,4}"
        + _VALUE,
        r"(?<![\w-])--(?P<name>[A-Za-z][\w-]{0,64})[\"'][^\n]{0,128}?"
        r"\bdefault[ \t]{0,4}=[ \t]{0,4}" + _VALUE,
    )
)
_CODE_FLAG = re.compile(
    r"(?<![\w-])--(?P<name>[A-Za-z][\w-]{0,64})(?:"
    r"(?P<joined>=|[ \t]{1,16})(?P<bare>[^\s\"'`,)\]]{1,512})"
    r"|(?:=|[ \t]{1,16})(?P<quoted>" + _LITERAL + r")"
    r"|[\"'`][ \t]{0,16},[ \t]{0,16}(?P<item>" + _LITERAL + r"))"
)
_STRING = re.compile(_LITERAL)
# Connection strings and settings written inside one string.
_IN_STRING = re.compile(
    r"(?i)(?:^|[;&\s,])"
    r"(?P<name>password|passwd|pwd|secret|client_secret|token|api[_-]?key"
    r"|AccountKey|SharedAccessKey)"
    r"[ \t]{0,4}=[ \t]{0,4}"
    r"(?P<value>\$?\{[^{}\n]{0,64}\}|<[^<>\n]{0,64}>|[^;&\s,\"'`\\]{1,512})"
)
# A first word that begins a sentence about a value and is not one.
_SENTENCE = frozenset(
    {
        "a", "an", "the", "your", "my", "our", "their", "its", "this", "that",
        "these", "see", "refer", "read", "used", "use", "set", "required",
        "optional", "is", "are", "was", "be", "must", "should", "can", "will",
        "not", "no", "stored", "provided", "generated", "obtained", "leave",
        "if", "when", "for", "to", "in", "of", "or", "and", "from", "with",
        "any", "each", "enter", "create", "get",
    }
)


_SENTENCE_WORD = re.compile(r"[A-Za-z][A-Za-z'()-]{0,30}[.,:;!?]?")


def _is_sentence(value: str) -> bool:
    """Five or more words opening as a sentence does, such as an error message
    stored under the name of what it is about."""
    words = value.split()
    return (
        len(words) >= 5
        and words[0].lower() in _SENTENCE
        and all(_SENTENCE_WORD.fullmatch(word) for word in words)
    )


def _unquoted(literal: str) -> str:
    quote = literal[0]
    size = 3 if literal.startswith(quote * 3) else 1
    return literal[size:-size]


def _is_flag_value(name: str, value: str) -> bool:
    if value == name.replace("-", "_").upper():
        return False  # `--token TOKEN` in a usage line
    return _literal_is_credential(name, value)


def _assigned_in_code(line: str) -> bool:
    return any(
        _literal_is_credential(match["name"], _unquoted(match["value"]))
        for pattern in _CODE_PATTERNS
        for match in pattern.finditer(line)
    )


def _passed_as_flag(line: str) -> bool:
    for match in _CODE_FLAG.finditer(line):
        bare = match["bare"]
        if bare is None:
            value = _unquoted(match["quoted"] or match["item"])
        elif match["joined"] != "=" and bare.lower() in _SENTENCE:
            continue
        else:
            value = bare
        if _is_flag_value(match["name"], value):
            return True
    return False


def _inside_a_string(line: str) -> bool:
    return any(
        _literal_is_credential(match["name"], match["value"])
        for literal in _STRING.finditer(line)
        for match in _IN_STRING.finditer(_unquoted(literal.group()))
    )


def _code_line(line: str) -> str | None:
    if _assigned_in_code(line) or _passed_as_flag(line) or _inside_a_string(line):
        return "credential_value"
    return None


# --- prose -------------------------------------------------------------------

_EMPHASIS = re.compile(r"\*\*|__(?=\W|$)|(?<!\w)__|`")
_ANGLES = re.compile(r"<[^<>\n]{0,128}>")
_BRACES = re.compile(r"\{[A-Za-z_][\w.]{0,64}\}")
_CALL = re.compile(r"[A-Za-z_][\w.]{0,128}(?:\(\)|\([\"'A-Za-z_]|\[[\"'])")
_LOOKUP = re.compile(
    r"(?:os|env|settings|config|process|self|this|request|response|args"
    r"|options|ctx|props|req|res|app)\.[A-Za-z_]"
)
_TYPE_EXPRESSION = re.compile(
    r"(?:Optional|Union|Annotated|List|Dict|Tuple|Sequence|Mapping|Literal"
    r"|Option|Vec|Promise|Array)[\[<]"
)
# "token: explicit registry entry": a plain word with more words after it.
_PLAIN_WORD = re.compile(r"[A-Za-z]{1,20}\.?")
_MORE_WORDS = re.compile(r"[ \t]{1,8}[A-Za-z]{1,30}[ \t]{1,8}[A-Za-z(]")
# "token: Authorization: Bearer": the word is the next label, not a value.
_NEXT_LABEL = re.compile(r"[A-Za-z]{1,40}:")
_TYPE_NAMES = frozenset(
    {"str", "string", "int", "integer", "bool", "boolean", "number", "object",
     "array", "bytes"}
)


def _overlapping(pattern: re.Pattern, line: str) -> Iterator[re.Match]:
    """Every match, including one inside the value of another:
    ``client = Client(api_key="x")`` holds two."""
    position = 0
    while match := pattern.search(line, position):
        yield match
        position = match.end("name")


def _prose_values(line: str) -> Iterator[tuple[str, str, str, str]]:
    """(name, value, separator, rest of the line) for each named value."""
    for match in rules._XML_ELEMENT.finditer(line):
        yield match.group(1), match.group(2), "<", ""
    marked = _ANGLES.sub(rules._REFERENCE, line)
    marked = _BRACES.sub(rules._REFERENCE, marked)
    for match in _overlapping(rules._ASSIGNMENT, marked):
        separator = match["separator"]
        joined = separator == ":" and not match["space"]
        if joined and not match["quote"] and match["value"][:1] not in "\"'":
            continue
        yield match["name"], match["value"], separator, marked[match.end():]
    for pattern in (rules._DOCKER_VARIABLE, rules._FLAG):
        for match in pattern.finditer(marked):
            yield match.group(1), match.group(2), " ", marked[match.end():]


def _is_wording(kind: str, content: str, separator: str, rest: str) -> bool:
    """An unquoted value that is documentation: a type, the next label, or the
    first word of a sentence. Only a type is wording under a password name."""
    if _TYPE_EXPRESSION.match(content):
        return True
    if separator != ":" or kind == "password":
        return False
    if _NEXT_LABEL.fullmatch(content):
        return bool(rest.strip())
    return bool(_PLAIN_WORD.fullmatch(content) and _MORE_WORDS.match(rest))


def _prose_is_credential(name: str, value: str, separator: str, rest: str) -> bool:
    kind = _kind(name)
    # spec 025: empty, version and reference values are not credentials.
    if kind is None or not rules._is_literal(value, kind):
        return False
    value = value.strip().rstrip(",").strip()
    quoted = len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'"
    content = value[1:-1].strip() if quoted else value
    if not quoted:
        word = content.rstrip(".:").lower()
        if word in _TYPE_NAMES:  # a parameter's type
            return False
        if word in _SENTENCE and rest.strip():
            return False
        if _CALL.match(content) or _LOOKUP.match(content):
            return False
        if separator == "=" and content.rstrip(")") == name:
            return False  # a variable passed on under its own name
        if content == name.replace("-", "_").upper():
            return False
        if _is_wording(kind, content, separator, rest):
            return False
    elif kind != "password" and _is_sentence(content):
        return False
    return not (
        content in _MECHANISMS
        or _is_placeholder(content)
        or _is_url_component(name, content)
        or _is_name_of_thing(name, content)
    )


def _prose_line(line: str) -> str | None:
    line = _EMPHASIS.sub("", line)
    resolved = rules._resolve_references(line)
    for name, value, separator, rest in _prose_values(resolved):
        if _prose_is_credential(name, value, separator, rest):
            return "credential_value"
    return None


# --- entry points --------------------------------------------------------------


def _screen(text: str, line_rule) -> str | None:
    text = text.lstrip("\ufeff").replace(rules._REFERENCE, " ")
    if rules._PRIVATE_KEY.search(text):
        return "private_key"
    if rules._TOKEN_FORMATS.search(text):
        return "token_format"
    for line in text.split("\n"):
        if not _HINT.search(line):
            continue
        found = _in_every_context(line) or line_rule(line)
        if found:
            return found
    return None


def find_in_code(text: str) -> str | None:
    return _screen(text, _code_line)


def find_in_prose(text: str) -> str | None:
    if rules._KUBERNETES_SECRET.search(text):
        return "kubernetes_secret"
    return _screen(text, _prose_line)

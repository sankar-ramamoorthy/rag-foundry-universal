"""#548: credential detection in source code and prose (spec 026 FR-025).

The context is the matched line: name, operator and value. Two forms need
their neighbours: a member of an enumeration named after itself, and a cell of
a Markdown table (which is what an uploaded spreadsheet or CSV file becomes).
Nothing else is parsed. A named value is not a credential only when it is a
generic placeholder by its form, an ordinary URL component, the name of a thing,
or plainly read from somewhere else. Anything the line does not settle is a
credential. A private key, a recognised key format, a password in a URL (other
than an illustrative address) and a credential-bearing query parameter are
credentials in every context.

Returns the name of the rule that matched, never the value. Every pattern uses
bounded repetition.
"""

from __future__ import annotations

import re
from typing import Iterator

from src.core.screening import rules

_HINT = re.compile(
    r"(?i)pass|pwd|secret|token|key|credential|sig|auth|curl|mysql|mariadb|://"
    r"|-----BEGIN"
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
    if _is_status_word(name, value):
        return False
    return not (
        _is_placeholder(value)
        or _is_url_component(name, value)
        or _is_name_of_thing(name, value)
    )


def _is_status_word(name: str, value: str) -> bool:
    """`PASS = "pass"` beside `FAIL = "fail"`: an outcome, not a password."""
    return _parts(name) == ["pass"] and value.lower() in ("pass", "passed", "passing")


# --- values that only stand for one -------------------------------------------

# Used where a literal would otherwise be read as written: comments, commands,
# headers and addresses (2026-12-26). `your-api-key` and `YOUR_TOKEN` say what
# to put there; `changeme` still does not.
_STAND_IN = re.compile(
    r"(?i:(?:my[-_])?your[-_][A-Za-z0-9_-]{1,64}|[A-Za-z0-9_-]{1,64}[-_]here)"
    r"|(?:[A-Z]{1,20}_){0,6}(?:PASSWORD|PASS|TOKEN|SECRET|KEY|PAT)"
    r"(?:_[A-Z]{1,20}){0,3}"
)


def _is_stand_in(value: str) -> bool:
    return (
        rules._REFERENCE in value
        or value.startswith("$")
        or _is_placeholder(value)
        or _STAND_IN.fullmatch(value) is not None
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

# `{data['name']}` in a formatted string is an expression, quotes and all.
_INTERPOLATION = (
    r"\$?\{[A-Za-z_]\w{0,64}(?:\.[A-Za-z_]\w{0,64}|\(\)"
    r"|\[(?:'[\w.-]{0,64}'|\"[\w.-]{0,64}\"|\w{1,64})\]){0,6}\}"
)
_QUERY = re.compile(
    r"[?&](?P<name>[A-Za-z_][\w.-]{0,64})="
    r"(?P<value><[^<>\n]{0,128}>|" + _INTERPOLATION
    + r"|[^&\s\"'`#<>)\]\\]{1,512})"
)


def _in_an_address(line: str) -> str | None:
    """A password, or a token alone, in the user information of an address."""
    for match in rules._URL_PASSWORD.finditer(line):
        value = match.group(1)
        if value == rules._REFERENCE or _is_placeholder(value):
            continue
        if not _is_illustrative_address(line, match):
            return "url_password"
    for match in rules._URL_TOKEN.finditer(line):
        if rules._is_url_token(match["user"]) and not _is_stand_in(match["user"]):
            return "url_credential"
    return None


def _in_every_context(line: str) -> str | None:
    if _WEBHOOK.search(line):
        return "webhook_address"
    if found := _in_an_address(line):
        return found
    if _in_a_command(line):
        return "credential_value"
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


# --- commands and headers ----------------------------------------------------

_ARGUMENT = r"(?P<password>[^\s\"'`\\]{1,512})"
_COMMANDS = tuple(
    re.compile(pattern)
    for pattern in (
        r"(?<![\w-])curl[ \t][^\n]{0,512}?(?<![\w-])"
        r"(?:-[A-Za-z]{0,6}u[ \t]{0,8}|--(?:proxy-)?user(?:[ \t]{1,8}|=))"
        r"[\"']?(?P<user>[^\s:\"']{1,256}):" + _ARGUMENT,
        # `-p` joined to its value; with a space it is a database name
        r"(?<![\w-])(?:mysql|mysqldump|mysqladmin|mariadb)[ \t]"
        r"[^\n|;&]{0,512}?(?<=[ \t])-p[\"']?(?![0-9.]{1,45}:\d)" + _ARGUMENT,
        r"(?<![\w-])sshpass[ \t]{1,8}(?:-[A-Za-oq-z]{1,8}[ \t]{1,8}){0,4}"
        r"-p[ \t]{0,8}[\"']?" + _ARGUMENT,
    )
)
_BEARER = re.compile(
    r"(?i)(?<![\w-])authorization[\"'`]?[ \t]{0,8}[:=,][ \t]{0,8}[\"'`]?"
    r"[ \t]{0,4}bearer[ \t]{1,8}(?P<token>[A-Za-z0-9._~+/=-]{8,1024})"
)
_USER_PLACES = frozenset({"user", "username"})


def _in_a_command(line: str) -> bool:
    """A literal credential given to curl, mysql or sshpass, or sent as a
    bearer token."""
    for pattern in _COMMANDS:
        for match in pattern.finditer(line):
            password = match["password"]
            user = match.groupdict().get("user") or ""
            if user.lower() in _USER_PLACES and (
                password.lower() in _PASSWORD_PLACE_WORDS
            ):
                continue  # `user:password`: says where they go
            if not _is_stand_in(password):
                return True
    for match in _BEARER.finditer(line):
        token = match["token"]
        generated = any(c.isdigit() for c in token) and any(c.isalpha() for c in token)
        if generated and not _is_stand_in(token):
            return True
    return False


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
        + r"[ \t]{0,64}(?::=|=>|===|==|=|:)[ \t]{0,64}(?:\([ \t]{0,4})?"
        + _WRAPPER + _VALUE,
        # a setter or builder call given the value itself
        r"(?<![A-Za-z0-9])set_?(?P<name>[A-Za-z]\w{0,64})\([ \t]{0,4}" + _VALUE
        + r"(?=[ \t]{0,4}[),])",
        r"\.(?P<name>password|passwd|passphrase|secret|client_secret|clientSecret"
        r"|token|api_key|apiKey)\([ \t]{0,4}" + _VALUE + r"(?=[ \t]{0,4}\))",
        # a name and its value passed as two arguments
        r"(?:\.put|\.putIfAbsent|setProperty|Map\.entry)\([ \t]{0,4}"
        r"[\"'](?P<name>[A-Za-z_][\w.-]{0,128})[\"'][ \t]{0,4},[ \t]{0,4}" + _VALUE,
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
# `Map.of(…)` and `dict([…])` hold any number of name and value pairs.
_PAIRS_CALL = re.compile(r"(?<![\w.])(?:Map\.of\(|dict\([ \t]{0,4}[\[(])")
_PAIR = re.compile(
    r"[\"'](?P<name>[A-Za-z_][\w.-]{0,128})[\"'][ \t]{0,4},[ \t]{0,4}" + _VALUE
)
# A numeric password needs no quotes.
_DIGITS = re.compile(
    _NAME + r"(?:[\"'`]?[ \t]{0,4}\])?[\"'`]?" + _ANNOTATION
    + r"[ \t]{0,64}(?::=|=>|===|==|=|:)[ \t]{0,64}(?P<digits>\d{4,32})(?![\w.])"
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


# A letters-only prefix joined to a name, such as `"bad-" + NAME`: the value
# is built elsewhere. Never under a password name.
_PREFIX = re.compile(r"[A-Za-z]{1,12}(?:[-_.:=/ ][A-Za-z]{1,12}){0,2}[-_.:=/ ]")
_JOINED_TO_A_NAME = re.compile(r"[ \t]{0,8}\+[ \t]{0,8}[A-Za-z_]")


def _is_built_from_a_name(name: str, value: str, rest: str) -> bool:
    return (
        _kind(name) == "other"
        and _PREFIX.fullmatch(value) is not None
        and _JOINED_TO_A_NAME.match(rest) is not None
    )


def _assigned_in_code(line: str) -> bool:
    for pattern in _CODE_PATTERNS:
        for match in pattern.finditer(line):
            name, value = match["name"], _unquoted(match["value"])
            if _is_built_from_a_name(name, value, line[match.end("value") :]):
                continue
            if _literal_is_credential(name, value):
                return True
    if _PAIRS_CALL.search(line):
        for match in _PAIR.finditer(line):
            if _literal_is_credential(match["name"], _unquoted(match["value"])):
                return True
    return any(
        _kind(match["name"]) == "password" for match in _DIGITS.finditer(line)
    )


# `PASSWORD: "password",` among `TEXT: "text",`: a list of kinds, not a secret.
_MEMBER = re.compile(
    r"[ \t]{0,64}(?P<name>[A-Z][A-Z0-9_]{0,64})[ \t]{0,8}[:=][ \t]{0,8}"
    r"(?P<quote>[\"'])(?P<value>[a-z0-9_-]{1,64})(?P=quote)[ \t]{0,8},?[ \t]{0,8}"
)
_NEIGHBOURS = 6
_SIBLINGS_NEEDED = 2


def _self_named(line: str) -> str | None:
    """The member's name if its value is that name in lower case."""
    match = _MEMBER.fullmatch(line)
    if not match:
        return None
    plain = str.maketrans("", "", "_-")
    name = match["name"].lower().translate(plain)
    return match["name"] if match["value"].translate(plain) == name else None


def _is_enumeration_member(lines: list[str], index: int) -> bool:
    """A self-named member with at least two others, for things that are not
    credentials, directly around it."""
    if _self_named(lines[index]) is None:
        return False
    siblings = 0
    for step in (-1, 1):
        for distance in range(1, _NEIGHBOURS + 1):
            at = index + step * distance
            if not 0 <= at < len(lines):
                break
            name = _self_named(lines[at])
            if name is None:
                break
            siblings += _kind(name) is None
    return siblings >= _SIBLINGS_NEEDED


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


def _is_wording(name: str, content: str, separator: str, rest: str) -> bool:
    """An unquoted value that is documentation: a type, the next label, or the
    first word of a sentence. Only a type is wording under a password name."""
    if _TYPE_EXPRESSION.match(content):
        return True
    if separator != ":" or _kind(name) == "password":
        return False
    # "Second pass: it's the …": after a bare `pass` and a colon, only something
    # written as a value, ending the line, is one.
    if _parts(name) == ["pass"]:
        ends = _ENDS_THE_LINE.fullmatch(rest) is not None
        return not (ends and _looks_like_a_value(content))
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
        if _is_wording(name, content, separator, rest):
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


# --- comments and docstrings --------------------------------------------------

# A string, so that a marker inside one is passed over, or a comment marker.
_PYTHON_COMMENT = re.compile(_LITERAL + r"|(?P<comment>#(?![\[!]))")
_C_COMMENT = re.compile(
    _LITERAL + r"|(?P<comment>//|/\*|^[ \t]{0,64}\*(?=[ \t]))"
)
_PYTHON_TOKEN = re.compile(r'"""|\'\'\'|"(?:[^"\\\n]|\\.){0,1024}"'
                           r"|'(?:[^'\\\n]|\\.){0,1024}'|#")


def _docstring_text(lines: list[str]) -> dict[int, str]:
    """The text each line holds inside a triple-quoted Python string."""
    inside, found = "", {}
    for index, line in enumerate(lines):
        at = 0
        while True:
            if inside:
                end = line.find(inside, at)
                found[index] = line[at:] if end < 0 else line[at:end]
                if end < 0:
                    break
                inside, at = "", end + 3
                continue
            match = _PYTHON_TOKEN.search(line, at)
            if not match or match.group() == "#":
                break
            if match.group() in ('"""', "'''"):
                inside = match.group()
            at = match.end()
    return found


def _comment_text(line: str, python: bool) -> str:
    for match in (_PYTHON_COMMENT if python else _C_COMMENT).finditer(line):
        if match["comment"] is not None:
            return line[match.end() :]
    return ""


def _reads_as_a_reference(value: str) -> bool:
    """`db_password`, `newToken`, `config.api_key`: the name of the thing."""
    if not re.fullmatch(r"[A-Za-z_]\w{0,64}(?:\.[A-Za-z_]\w{0,64}){0,6}", value):
        return False
    last = value.rsplit(".", 1)[-1]
    return len(_parts(last)) > 1 and _kind(last) is not None


_ENDS_THE_LINE = re.compile(
    r"[ \t]{0,8}(?:[),;.]|\*/|-->|#.{0,256}|//.{0,256})?[ \t]{0,8}"
)


def _in_a_comment(text: str) -> bool:
    """An unquoted value in a comment or docstring (a quoted one is found by
    the code patterns). It counts when it is written as a value: assigned with
    ``=``, or looking like one, or ending the line after a password name."""
    if not _HINT.search(text):
        return False
    text = rules._resolve_references(_EMPHASIS.sub("", text))
    for name, value, separator, rest in _prose_values(text):
        if value[:1] in "\"'" or not _prose_is_credential(name, value, separator, rest):
            continue
        content = value.strip().rstrip(".,:")
        if (
            _is_stand_in(content)
            or _reads_as_a_reference(content)
            or content.lower() in _CELL_WORDS
            or content.lower() == name.lower()
        ):
            continue
        assigned = separator != ":"
        ends = _ENDS_THE_LINE.fullmatch(rest) is not None
        if _kind(name) == "password":
            if ends or _looks_like_a_value(content):
                return True
        elif (assigned and ends) or (
            len(content) >= 8 and any(c.isdigit() for c in content)
        ):
            return True
    return False


# --- tables ------------------------------------------------------------------

_RULE_ROW = re.compile(
    r"[ \t]{0,8}\|?[ \t]{0,8}:?-{3,}:?[ \t]{0,8}"
    r"(?:\|[ \t]{0,8}:?-{3,}:?[ \t]{0,8}){0,128}\|?[ \t]{0,8}"
)
_CELL_BREAK = re.compile(r"(?<!\\)\|")
_MAX_CELLS = 64
# What a cell says about a field without being its value.
_CELL_WORDS = frozenset(
    {
        "yes", "no", "required", "optional", "n/a", "na", "tbd", "unset",
        "empty", "hidden", "redacted", "masked", "string", "str", "int",
        "integer", "bool", "boolean", "number", "object", "array", "bytes",
        "text", "varchar", "char", "uuid", "json", "blob", "hash", "hashed",
        "encrypted", "secret", "random", "generated",
    }
)


def _cells(line: str) -> list[str]:
    line = line.strip().removeprefix("|").removesuffix("|")
    return [
        _EMPHASIS.sub("", cell).strip()
        for cell in _CELL_BREAK.split(line, maxsplit=_MAX_CELLS)
    ]


_LABEL_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,64}")


def _label(cell: str) -> str | None:
    """The cell as a credential name (`Admin Password`, `API key`), or None."""
    words = cell.rstrip(":").split()
    if not 0 < len(words) <= 3 or not all(map(_LABEL_WORD.fullmatch, words)):
        return None
    name = "_".join(words)
    return name if _kind(name) else None


def _cell_is_credential(name: str, value: str) -> bool:
    """A cell holding the value of ``name``: one word that is not a type, a
    flag or a description. A token or key must also look generated, since a
    table of tokens often holds ordinary words."""
    value = value.strip("\"'")
    if not value or " " in value or not any(c.isalnum() for c in value):
        return False
    lowered = value.lower().rstrip(".:")
    if lowered in _CELL_WORDS or lowered == name.lower() or _CALL.match(value):
        return False
    if _kind(name) == "other" and not (
        len(value) >= 8
        and any(c.isdigit() for c in value)
        and any(c.isalpha() for c in value)
    ):
        return False
    return _literal_is_credential(name, value)


def _looks_like_a_value(cell: str) -> bool:
    return any(c.isdigit() or c in "!@#$%^&*+=" for c in cell)


def _table_has_credential(header: list[str], rows: list[list[str]]) -> bool:
    columns: dict[int, str] = {}
    headed = False
    for number, cells in enumerate([header, *rows]):
        # The first row with more than a title in it names the columns.
        names_columns = not headed and sum(map(bool, cells)) > 1
        headed = headed or names_columns
        for at, cell in enumerate(cells):
            if not names_columns and at in columns:
                if _cell_is_credential(columns[at], cell):
                    return True
            name = _label(cell)
            if name and at + 1 < len(cells):
                value = cells[at + 1]
                # A plain word counts only beside a row's own name; in the row
                # of column names or further along it is usually another label.
                named_row = at == 0 and not names_columns
                if (named_row or _looks_like_a_value(value)) and (
                    _cell_is_credential(name, value)
                ):
                    return True
        if names_columns:
            columns = {at: name for at, c in enumerate(cells) if (name := _label(c))}
    return False


def _in_a_table(text: str) -> bool:
    lines = text.split("\n")
    at = 1
    while at < len(lines):
        if "|" not in lines[at] or not _RULE_ROW.fullmatch(lines[at]):
            at += 1
            continue
        end = at + 1
        while end < len(lines) and "|" in lines[end]:
            end += 1
        rows = [_cells(line) for line in lines[at + 1 : end]]
        if _table_has_credential(_cells(lines[at - 1]), rows):
            return True
        at = end
    return False


# --- entry points --------------------------------------------------------------

_JOINED_LINES = 8


def _logical(lines: list[str], index: int) -> str:
    """The line with what continues it: an argument or value wrapped after an
    opening parenthesis, or a command continued with a backslash."""
    line = lines[index]
    for following in lines[index + 1 : index + _JOINED_LINES]:
        ended = line.rstrip()
        if ended.endswith("("):
            line = ended + following.lstrip()
        elif ended.endswith("\\"):
            line = ended[:-1] + " " + following.lstrip()
        else:
            break
    return line


def _screen(text: str, line_rule, comment_of=None) -> str | None:
    text = text.lstrip("\ufeff").replace(rules._REFERENCE, " ")
    if rules._PRIVATE_KEY.search(text):
        return "private_key"
    if rules._TOKEN_FORMATS.search(text):
        return "token_format"
    lines = text.split("\n")
    for index, line in enumerate(lines):
        whole = _logical(lines, index)
        if not _HINT.search(whole):
            continue
        found = _in_every_context(whole)
        if not found:
            found = line_rule(whole)
            if found and line_rule is _code_line:
                if _is_enumeration_member(lines, index):
                    continue
        if not found and comment_of and _in_a_comment(comment_of(index, line)):
            found = "credential_value"
        if found:
            return found
    return None


def find_in_code(text: str, *, python: bool = True) -> str | None:
    lines = text.split("\n")
    docstrings = _docstring_text(lines) if python and _HINT.search(text) else {}

    def comment_of(index: int, line: str) -> str:
        if index in docstrings:
            return docstrings[index]
        return _comment_text(line, python)

    return _screen(text, _code_line, comment_of)


def find_in_prose(text: str) -> str | None:
    if rules._KUBERNETES_SECRET.search(text):
        return "kubernetes_secret"
    found = _screen(text, _prose_line)
    if found:
        return found
    if "|" in text and _HINT.search(text) and _in_a_table(text):
        return "credential_value"
    return None

"""Remove authentication material from a repository address (#608).

Spec 026 FR-016 and FR-023: a credential embedded in an address is used to
clone and is never stored, logged or returned, and repository identity does
not depend on it. An address that holds no credential is returned exactly as
given, so existing repository identifiers do not move.
"""
from __future__ import annotations

import re

_HELPER = re.compile(r"^([A-Za-z][\w+.-]*::)(.*)$", re.S)
_URL = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)://([^/?#]*)(.*)$", re.S)
_HOST_PORT = re.compile(r"(?P<host>\[[^\[\]@]*\]|[^\[\]:@]*)(?P<port>:\d*)?")
_SCP_WITH_PASSWORD = re.compile(r"^([\w.+-]+):[^/@]*@([\w.-]+:.*)$", re.S)
_CREDENTIAL_PARAMETER = re.compile(
    r"token|secret|passw|pwd|key|auth|sig|credential", re.I
)
_SSH_SCHEMES = {"ssh", "git+ssh", "ssh+git"}


class UnreadableAddress(ValueError):
    """The credential cannot be told apart from the rest of the address."""

    def __init__(self) -> None:
        # Never include the address: it may hold the credential.
        super().__init__(
            "The repository address could not be read safely. Percent-encode "
            "any special characters in its user name or password."
        )


def _without_credential_parameters(text: str) -> str:
    return "&".join(
        part
        for part in text.split("&")
        if not _CREDENTIAL_PARAMETER.search(part.partition("=")[0])
    )


def _strip_url(scheme: str, authority: str, rest: str) -> str:
    userinfo, at, host = authority.rpartition("@")
    parsed = _HOST_PORT.fullmatch(host)
    if parsed is None:
        raise UnreadableAddress
    # "user:12/34@host" reads as host "user", port 12: a password with an
    # unencoded "/", "?" or "#".
    name = parsed["host"]
    if (
        not at
        and parsed["port"]
        and "@" in rest
        and "." not in name
        and name != "localhost"
        and not name.startswith("[")
    ):
        raise UnreadableAddress

    if at:
        user = userinfo.partition(":")[0] if scheme.lower() in _SSH_SCHEMES else ""
        host = f"{user}@{host}" if user else host

    before_fragment, hash_mark, fragment = rest.partition("#")
    path, question, query = before_fragment.partition("?")
    clean_query = _without_credential_parameters(query)
    clean_fragment = _without_credential_parameters(fragment)
    if clean_query != query:
        question = "?" if clean_query else ""
    if clean_fragment != fragment:
        hash_mark = "#" if clean_fragment else ""

    return (
        f"{scheme}://{host}{path}{question}{clean_query}"
        f"{hash_mark}{clean_fragment}"
    )


def strip_credentials(address: str) -> str:
    """Return the address without its credential, or unchanged if it has none.

    Raises UnreadableAddress rather than guess where a credential ends.
    """
    text = address.strip()
    prefix = ""
    helper = _HELPER.match(text)
    if helper:
        prefix, text = helper.groups()

    url = _URL.match(text)
    if url:
        clean = _strip_url(*url.groups())
    else:
        scp = _SCP_WITH_PASSWORD.match(text)
        clean = f"{scp[1]}@{scp[2]}" if scp else text

    return address if clean == text else prefix + clean

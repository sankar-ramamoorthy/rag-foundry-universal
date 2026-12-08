"""Logging setup and safe failure descriptions (issue #505).

Logging is configured once, when the service starts. Only this service's own
loggers follow LOG_LEVEL. Third-party libraries can write whole requests at
DEBUG (LiteLLM, the OpenAI SDK), so the root logger stays at WARNING whatever
LOG_LEVEL says. LITELLM_LOG is the one explicit switch for LiteLLM's own
output; setting it to DEBUG records request content in the logs.

Exception messages are never logged: a provider's error text can echo the
request, and the credential sent with it.
"""

import logging
import os
import traceback

APP_LOGGERS = ("src", "shared")
LITELLM_LOGGERS = ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy")


def _level(variable: str, default: int) -> int:
    value = logging.getLevelName(os.getenv(variable, "").strip().upper())
    return value if isinstance(value, int) else default


def configure_logging() -> None:
    logging.basicConfig()
    logging.getLogger().setLevel(logging.WARNING)
    for name in APP_LOGGERS:
        logging.getLogger(name).setLevel(_level("LOG_LEVEL", logging.INFO))
    for name in LITELLM_LOGGERS:
        logging.getLogger(name).setLevel(_level("LITELLM_LOG", logging.WARNING))


def describe_error(exc: BaseException) -> str:
    """The type and HTTP status of a failure, never its message."""
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    return f"error={type(exc).__name__} status={status}"


def error_location(exc: BaseException) -> str:
    """Where a failure happened: code locations, no messages or values."""
    return "".join(traceback.format_tb(exc.__traceback__)).rstrip()

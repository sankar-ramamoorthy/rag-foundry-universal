"""Logging setup and safe failure descriptions (issue #505).

Logging is configured once, when the service starts. Only this service's own
loggers follow LOG_LEVEL. LiteLLM, the OpenAI SDK and httpx can write whole
requests, including credential headers their own filters do not recognise, so
they are held at WARNING and the environment switches that turn that output on
are ignored. Per-request capture is the supported way to see a request: it is
opt-in, redacted, size-limited and readable by its owner only.

Exception messages are never logged: a provider's error text can echo the
request, and the credential sent with it.
"""

import logging
import os
import traceback

APP_LOGGERS = ("src", "shared")
LIBRARY_LOGGERS = (
    "LiteLLM",
    "LiteLLM Router",
    "LiteLLM Proxy",
    "openai",
    "httpx",
    "httpcore",
)
DUMP_SWITCHES = (
    "LITELLM_LOG",
    "OPENAI_LOG",
    "LITELLM_PRINT_STANDARD_LOGGING_PAYLOAD",
)

logger = logging.getLogger(__name__)


def _level(variable: str, default: int) -> int:
    value = logging.getLevelName(os.getenv(variable, "").strip().upper())
    return value if isinstance(value, int) else default


def configure_logging() -> None:
    logging.basicConfig()
    logging.getLogger().setLevel(logging.WARNING)
    for name in APP_LOGGERS:
        logging.getLogger(name).setLevel(_level("LOG_LEVEL", logging.INFO))
    for name in LIBRARY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    for switch in DUMP_SWITCHES:
        # popped, not only overridden: LiteLLM re-reads some of these per call
        if os.environ.pop(switch, None) is not None:
            logger.warning(
                "%s is ignored: it writes requests and credentials to the logs. "
                "Use per-request capture instead.",
                switch,
            )


def describe_error(exc: BaseException) -> str:
    """The type and HTTP status of a failure, never its message."""
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    return f"error={type(exc).__name__} status={status}"


def error_location(exc: BaseException) -> str:
    """Where a failure happened: code locations, no messages or values."""
    return "".join(traceback.format_tb(exc.__traceback__)).rstrip()

"""The inference gateway (spec 022, ADR-060): control plane and completion route."""

import logging

from src.gateway import credentials, transport

logger = logging.getLogger(__name__)


def start() -> None:
    """Prepare the gateway's credentials and its TLS context when the service starts.

    Never raises: a failure leaves the gateway routes disabled (or, for the TLS
    context, completions unavailable) and the rest of the service, Ask included,
    running as before. Each step is independent of the other. The exception's text
    is not logged because it can name paths or values.
    """
    try:
        credentials.ensure()
    except Exception:  # noqa: BLE001 - start-up must not depend on the gateway
        logger.warning("gateway credentials could not be prepared")
    try:
        transport.prepare()
    except Exception:  # noqa: BLE001 - nor on the gateway's TLS settings
        logger.warning("gateway TLS settings could not be prepared")

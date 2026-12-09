"""The inference gateway (spec 022, ADR-060). Slice 1: the control plane."""

import logging

from src.gateway import credentials

logger = logging.getLogger(__name__)


def start() -> None:
    """Prepare the gateway's credentials when the service starts.

    Never raises: a failure leaves the gateway routes disabled and the rest of
    the service, Ask included, running as before. The exception's text is not
    logged because it can name paths or values.
    """
    try:
        credentials.ensure()
    except Exception:  # noqa: BLE001 - start-up must not depend on the gateway
        logger.warning("gateway credentials could not be prepared")

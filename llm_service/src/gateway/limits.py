"""Built-in ceilings and fixed values (spec 022 FR-018, FR-029, FR-049).

The ceilings are the gateway's own, separate from Ask's. An administrator can
change them at run time up to the highest settable value; the run-duration
ceiling starts at the current 300-second investigation limit plus the 15
seconds the worker may live beyond it.
"""

from typing import Dict

BUILTIN: Dict[str, int] = {
    "max_output_tokens": 8192,
    "timeout_seconds": 300,
    "context_window": 32768,
    "max_request_bytes": 1048576,
    "run_seconds": 315,
}

HIGHEST: Dict[str, int] = {
    "max_output_tokens": 1000000,
    "timeout_seconds": 3615,
    "context_window": 4194304,
    "max_request_bytes": 33554432,
    "run_seconds": 3615,
}

# A pin outlives the run it was issued for by this long. Fixed, not a share.
PIN_MARGIN_SECONDS = 60

# The runtime passes the pin to its worker in a small request file.
MAX_PIN_BYTES = 4096

# The control-plane bodies are small; anything larger is refused unread.
MAX_CONTROL_BODY_BYTES = 65536

# Longest connection name and model route a pin may carry (printable ASCII).
MAX_NAME_LENGTH = 128
MAX_ROUTE_LENGTH = 256

"""Entry point: ``foundry-mcp --approval PATH`` (stdio)."""

from __future__ import annotations

import argparse
import os
import sys

from .config import APPROVAL_ENV, ConfigError, load_approval
from .server import build_server, configure_logging


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="foundry-mcp",
        description="Read-only MCP adapter over the Foundry product API.",
    )
    parser.add_argument(
        "--approval",
        default=os.environ.get(APPROVAL_ENV),
        help=f"path to the approval record (or set {APPROVAL_ENV}); no default",
    )
    args = parser.parse_args(argv)
    configure_logging()
    try:
        approval = load_approval(args.approval)
    except ConfigError as exc:
        print(f"foundry-mcp: cannot start: {exc}", file=sys.stderr)
        return 2
    build_server(approval).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

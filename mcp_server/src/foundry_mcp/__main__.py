"""Entry point (stdio). ``foundry-mcp`` serves the approval store (spec 031);
``--approval PATH`` serves one legacy record, as the pilot did (FR-090). A
command (``install``, ``approve``, ...) as the first argument manages approvals
instead of serving."""

from __future__ import annotations

import argparse
import os
import sys

from . import cli, host
from .config import APPROVAL_ENV, ConfigError, load_approval
from .server import build_server, build_store_server, configure_logging


def _refuse(reason: str) -> int:
    print(f"foundry-mcp: cannot start: {reason}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in cli.COMMANDS:
        return cli.main(argv)
    parser = argparse.ArgumentParser(
        prog="foundry-mcp",
        description="Read-only MCP adapter over the Foundry product API.",
    )
    parser.add_argument(
        "--approval",
        help=f"serve one legacy approval record (or set {APPROVAL_ENV})",
    )
    parser.add_argument(
        "--store",
        metavar="PATH",
        help="the approval store, read on every call; default: the user's own",
    )
    parser.add_argument(
        "--alias",
        action="append",
        metavar="NAME",
        help="serve only this approval; may be repeated",
    )
    args = parser.parse_args(argv)
    configure_logging()

    record = args.approval
    if record is None:
        record = os.environ.get(APPROVAL_ENV)
    if args.store is not None:
        if record is not None:
            return _refuse(
                f"give --store or an approval record (--approval, {APPROVAL_ENV}), "
                "not both"
            )
        if not args.store:
            return _refuse("--store needs a path")
    if record is None:
        if args.alias is not None and not all(a.strip() for a in args.alias):
            return _refuse("--alias needs a name")
        restriction = None if args.alias is None else frozenset(args.alias)
        build_store_server(host.store_path(args.store), restriction).run("stdio")
        return 0

    if args.alias is not None:
        return _refuse("--alias does not apply to an approval record")
    try:
        approval = load_approval(record)
    except ConfigError as exc:
        return _refuse(str(exc))
    build_server(approval).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

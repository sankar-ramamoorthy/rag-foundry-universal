"""Entry point (stdio): ``foundry-mcp --approval PATH``, or
``foundry-mcp --store PATH [--alias NAME]...`` (spec 031; not yet released).
A command (``approve``, ``revoke``, ...) as the first argument manages the
store instead of serving."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import cli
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
        help=f"path to the approval record (or set {APPROVAL_ENV}); no default",
    )
    parser.add_argument(
        "--store",
        metavar="PATH",
        help="read approvals from this approval store on every call",
    )
    parser.add_argument(
        "--alias",
        action="append",
        metavar="NAME",
        help="with --store: serve only this approval; may be repeated",
    )
    args = parser.parse_args(argv)
    configure_logging()

    if args.store is not None:
        if args.approval is not None or os.environ.get(APPROVAL_ENV):
            return _refuse(
                f"give --store or an approval record (--approval, {APPROVAL_ENV}), "
                "not both"
            )
        if not args.store:
            return _refuse("--store needs a path")
        if args.alias is not None and not all(a.strip() for a in args.alias):
            return _refuse("--alias needs a name")
        restriction = None if args.alias is None else frozenset(args.alias)
        build_store_server(Path(args.store), restriction).run("stdio")
        return 0

    if args.alias is not None:
        return _refuse("--alias applies only with --store")
    record = args.approval
    if record is None:
        record = os.environ.get(APPROVAL_ENV)
    try:
        approval = load_approval(record)
    except ConfigError as exc:
        return _refuse(str(exc))
    build_server(approval).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

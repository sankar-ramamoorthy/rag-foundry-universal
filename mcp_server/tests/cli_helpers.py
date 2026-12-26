"""Run a command against the fake Foundry, with a pretend terminal."""

from __future__ import annotations

import io
from pathlib import Path

from fake_foundry import FakeFoundry
from foundry_mcp import cli
from foundry_mcp.client import ProductClient
from foundry_mcp.store import read_store

ORIGIN = "http://foundry.test"


class Terminal(io.StringIO):
    def __init__(self, *lines: str, tty: bool = True, on_read=None) -> None:
        super().__init__("".join(f"{line}\n" for line in lines))
        self.tty, self.on_read = tty, on_read

    def isatty(self) -> bool:
        return self.tty

    def readline(self, *args):
        if self.on_read:
            self.on_read()
        return super().readline(*args)


class Commands:
    def __init__(self, directory: Path, fake: FakeFoundry) -> None:
        self.path = directory / "approvals.json"
        self.fake = fake
        self.output = ""

    def factory(self, origin: str) -> ProductClient:
        return ProductClient(origin, transport=self.fake.transport())

    def run(self, *argv: str, types=(), stdin=None, tty: bool = True) -> int:
        out = Terminal(tty=tty)
        code = cli.main(
            [*argv, "--store", str(self.path)],
            stdin=stdin if stdin is not None else Terminal(*types, tty=tty),
            out=out,
            factory=self.factory,
        )
        self.output = out.getvalue()
        return code

    def approve(self, *extra: str, types=("httpx",), **over) -> int:
        """A first approval of the fake repository."""
        return self.run(
            "approve", "httpx", "--origin", ORIGIN,
            "--destination", "local test client only",
            "--client", "claude-code", *extra, types=types, **over,
        )

    def entry(self):
        (only,) = read_store(self.path).entries
        return only

"""``install``, and the defaults it gives ``approve`` (spec 031 FR-044, FR-070,
FR-071; SC-U1, SC-U2, SC-U7, SC-S8; owner rulings of 2026-12-26).

The clients' own commands are played by ``FakeClients``; its ``get`` output
follows what Claude Code 2.1.358 and Codex 0.180.0 print.
"""

import io
import sys

import pytest

from cli_helpers import ORIGIN, Commands, Terminal
from foundry_mcp import cli, clients
from foundry_mcp.install import is_registration_of, server_command
from foundry_mcp.store import read_store

pytestmark = pytest.mark.integration


class FakeClients:
    def __init__(self, *present: str) -> None:
        self.present = set(present or ("claude", "codex"))
        self.servers: dict[str, list[str]] = {}
        self.calls: list[list[str]] = []
        self.shadowed: dict[str, list[str]] = {}

    def which(self, executable: str) -> str | None:
        return f"/bin/{executable}" if executable in self.present else None

    def run(self, argv) -> clients.Result:
        argv = list(argv)
        self.calls.append(argv)
        executable, _, verb = argv[:3]
        if verb == "add":
            self.servers[executable] = argv[argv.index("--") + 1 :]
        elif verb == "remove":
            self.servers.pop(executable, None)
        elif verb == "get":
            command = self.shadowed.get(executable) or self.servers.get(executable)
            if command is None:
                return clients.Result(1, "No MCP server named foundry")
            return clients.Result(
                0,
                "foundry:\n  Scope: User config\n  Type: stdio\n"
                f"  Command: {command[0]}\n  Args: {' '.join(command[1:])}\n",
            )
        return clients.Result(0, "")


class Installed(Commands):
    def __init__(self, directory, fake, tools: FakeClients) -> None:
        super().__init__(directory, fake)
        self.tools = tools

    def run(self, *argv, types=(), stdin=None, tty=True) -> int:
        out = Terminal(tty=tty)
        code = cli.main(
            [*argv, "--store", str(self.path)],
            stdin=stdin if stdin is not None else Terminal(*types, tty=tty),
            out=out,
            factory=self.factory,
            run=self.tools.run,
            which=self.tools.which,
        )
        self.output = out.getvalue()
        return code

    def first(self, *extra, types=("httpx",)) -> int:
        return self.run(
            "approve", "httpx", "--origin", ORIGIN,
            "--destination", "local test client only", *extra, types=types,
        )


@pytest.fixture
def commands(tmp_path, fake):
    return Installed(tmp_path, fake, FakeClients())


def test_install_registers_every_client_found_in_one_command(commands):
    assert commands.run("install") == 0
    command = server_command(str(commands.path.resolve()), [])
    assert commands.tools.servers == {"claude": command, "codex": command}
    assert command[:3] == [sys.executable, "-m", "foundry_mcp"]
    assert [c.key for c in clients.registered(commands.path)] == [
        "claude-code",
        "codex",
    ]
    assert not commands.path.exists()  # installing approves nothing


def test_install_again_changes_nothing(commands):
    commands.run("install")
    commands.tools.calls.clear()
    assert commands.run("install") == 0
    assert {call[2] for call in commands.tools.calls} == {"get"}
    assert "already registered" in commands.output


def test_another_registration_is_never_replaced_unasked(commands):
    pilot = ["uv", "run", "foundry-mcp", "--approval", "/home/u/approval.json"]
    commands.tools.servers["claude"] = list(pilot)
    assert commands.run("install") == 1
    assert commands.tools.servers["claude"] == pilot
    assert "--replace" in commands.output
    assert [c.key for c in clients.registered(commands.path)] == ["codex"]
    assert commands.run("install", "--replace") == 0
    assert "--store" in commands.tools.servers["claude"]


def test_a_registration_that_takes_precedence_is_reported(commands):
    commands.tools.shadowed["claude"] = ["other", "server"]
    assert commands.run("install", "--replace") == 1
    assert "takes precedence" in commands.output


@pytest.mark.parametrize("scope", ["Local", "Project"])
@pytest.mark.parametrize("flags", [(), ("--replace",)])
def test_a_project_registration_is_left_to_its_own_remove_command(
    tmp_path, fake, scope, flags
):
    """`--replace` changes user-wide registrations only, so it is not offered."""
    tools = FakeClients("claude")
    remove = "To remove this server, run: claude mcp remove foundry -s local"
    tools.run = lambda argv: (
        tools.calls.append(list(argv))
        or clients.Result(0, f"foundry:\n  Scope: {scope} config\n\n{remove}")
    )
    commands = Installed(tmp_path, fake, tools)
    assert commands.run("install", *flags) == 1
    assert {call[2] for call in tools.calls} == {"get"}  # nothing was changed
    assert remove in commands.output
    assert "run foundry-mcp install again" in commands.output
    assert "--replace" not in commands.output


def test_install_only_what_is_there(tmp_path, fake):
    only = Installed(tmp_path, fake, FakeClients("codex"))
    assert only.run("install", "--client", "claude-code") == 1
    assert only.run("install") == 0
    assert set(only.tools.servers) == {"codex"}
    none = Installed(tmp_path, fake, FakeClients("neither"))
    assert none.run("install") == 1
    assert "no supported client" in none.output


def test_an_alias_restriction_is_registered(commands):
    assert commands.run("install", "--alias", "httpx") == 0
    assert commands.tools.servers["codex"][-2:] == ["--alias", "httpx"]


@pytest.mark.parametrize(
    "output",
    [
        "foundry:\n  Scope: User config (available in all your projects)\n"
        "  Status: - Not checked\n  Type: stdio\n  Command: /v/bin/python\n"
        "  Args: -m foundry_mcp --store /s/approvals.json\n",
        "foundry\n  enabled: true\n  transport: stdio\n  command: /v/bin/python\n"
        "  args: -m foundry_mcp --store /s/approvals.json\n  cwd: -\n  env: -\n",
    ],
)
def test_what_each_client_prints_is_recognised(output):
    command = ["/v/bin/python", "-m", "foundry_mcp", "--store", "/s/approvals.json"]
    assert is_registration_of(output, command)
    assert not is_registration_of(output, [*command, "--alias", "a"])
    assert not is_registration_of(output, ["/other/python", *command[1:]])


def add_second(fake):
    fake.add_repository(
        "22222222-2222-4222-8222-222222222222",
        "44444444-4444-4444-8444-444444444444",
    ).name = "second"


# --- approving after install ------------------------------------------------------


def test_a_new_approval_is_for_the_installed_clients_and_says_so(commands):
    commands.run("install")
    assert commands.first() == 0
    assert commands.entry().clients == ("claude-code", "codex-mcp-client")
    assert "claude-code, codex-mcp-client  (installed" in commands.output


def test_the_name_a_person_types_becomes_the_name_the_client_reports(commands):
    assert commands.first("--client", "codex") == 0
    assert commands.entry().clients == ("codex-mcp-client",)


def test_a_renewal_after_a_second_client_is_installed_keeps_the_binding(
    tmp_path, fake
):
    """SC-S8."""
    tools = FakeClients("claude")
    commands = Installed(tmp_path, fake, tools)
    commands.run("install")
    commands.first()
    tools.present.add("codex")
    commands.run("install")
    fake.current_generation = "33333333-3333-4333-8333-333333333333"
    assert commands.run("approve", "httpx", types=("httpx",)) == 0
    assert commands.entry().clients == ("claude-code",)
    assert "(installed" not in commands.output


def test_the_last_destination_is_offered_and_still_confirmed(commands, fake):
    commands.run("install")
    commands.first()
    add_second(fake)
    assert commands.run("approve", "second", types=()) == 1  # not confirmed
    assert len(read_store(commands.path).entries) == 1
    assert commands.run("approve", "second", types=("second",)) == 0
    shown = "local test client only  (as your last approval"
    assert shown in commands.output
    entry = read_store(commands.path).entries[1]
    assert entry.disclosure_destination == "local test client only"


def test_an_existing_approval_keeps_its_own_destination(commands, fake):
    commands.run("install")
    commands.first()
    add_second(fake)
    commands.run("approve", "second", "--destination", "hosted", types=("second",))
    fake.current_generation = "33333333-3333-4333-8333-333333333333"
    assert commands.run("approve", "httpx", types=("httpx",)) == 0
    first = read_store(commands.path).entries[0]
    assert first.disclosure_destination == "local test client only"


# --- prompts in place of options --------------------------------------------------


def test_the_first_approval_asks_for_what_it_needs(commands):
    commands.run("install")
    answers = (ORIGIN, "1", "my model provider", "httpx")
    assert commands.run("approve", types=answers) == 0
    assert commands.entry().disclosure_destination == "my model provider"
    assert "1. httpx" in commands.output
    assert "Where is Foundry" in commands.output


@pytest.mark.parametrize(
    "argv, needed",
    [
        (["approve", "httpx"], "--origin"),
        (["approve", "httpx", "--origin", ORIGIN], "--destination"),
        (["approve", "--origin", ORIGIN], "name the repository"),
    ],
)
def test_without_a_terminal_nothing_is_asked(commands, argv, needed):
    assert commands.run(*argv, stdin=io.StringIO("x\n" * 5)) == 1
    assert needed in commands.output
    assert not commands.path.exists()


def test_an_empty_answer_changes_nothing(commands):
    assert commands.run("approve", types=("",)) == 1
    assert not commands.path.exists()


# --- doctor -----------------------------------------------------------------------


def test_doctor_checks_the_registrations(commands):
    commands.run("install")
    commands.first("--client", "claude-code")
    assert commands.run("doctor") == 0
    assert "ok       Claude Code: registered" in commands.output
    assert "not for Codex" in commands.output
    del commands.tools.servers["codex"]
    assert commands.run("doctor") == 1
    assert "missing or different" in commands.output


def test_a_fresh_install_is_not_a_problem(commands):
    commands.run("install")
    assert commands.run("doctor") == 0
    assert "nothing approved yet" in commands.output


# --- names, as a real Foundry gives them ------------------------------------------


def test_the_approval_is_called_by_the_short_name(commands, fake):
    """A git repository is listed as owner/name; the user says the name."""
    fake.display_name = "encode/httpx"
    commands.run("install")
    assert commands.first() == 0
    assert commands.entry().alias == "httpx"
    assert "encode/httpx" in commands.output
    assert commands.run("revoke", "httpx") == 0


def test_the_owner_is_added_when_the_short_name_is_taken(commands, fake):
    fake.display_name = "encode/httpx"
    commands.run("install")
    commands.first()
    add_second(fake)
    fork = next(iter(fake.others.values()))
    fork.name, fork.display_name = "httpx", "someone/httpx"
    args = ("approve", "someone/httpx")
    assert commands.run(*args, types=("someone/httpx",)) == 0
    assert read_store(commands.path).entries[1].alias == "someone/httpx"

"""Run the paired Phase 6 occurrence acceptance schedule on a Linux host (#471).

This only sequences the measurement scripts: fresh database, migrations,
vector service and stage processes for every trial and arm, in alternating
order, writing the layout that `compare_occurrence_runs.py` reads. It does not
decide anything; the verdicts come from the comparison tool.

Without --execute it prints the plan and touches nothing (the plan and the run
share one control flow). Running it is the owner-authorised benchmark.

    python scripts/run_occurrence_acceptance.py \\
        --baseline /work/baseline --candidate /work/candidate \\
        --corpus foundry=/work/c1 --corpus c2=/work/c2 --corpus dense=/work/dense \\
        --admin-url postgresql://user:pw@127.0.0.1:55432/postgres \\
        --results DOCS/test_results/_raw/occurrence-run --trials 5 [--execute]

The admin URL must point at a dedicated loopback PostgreSQL instance with no
other clients (pg_stat_wal is cluster-wide).
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlparse, urlunparse
from urllib.request import urlopen
from uuid import uuid4

MAX_TRIALS = 10  # keep equal to occurrence_cost_lib.MAX_TRIALS
ROLES = ("baseline", "candidate")
STAGES = ("full", "unchanged", "edited")
LOOPBACK = ("localhost", "127.0.0.1", "::1")
SUFFIXES = (".py", ".ts", ".java", ".rs")
SNIPPETS = {
    ".py": "\n\ndef acceptance_edit_%(n)d():\n    return %(n)d\n",
    ".ts": "\nexport function acceptanceEdit%(n)d(): number {\n  return %(n)d;\n}\n",
    # An empty class is one occurrence; a class with a method is two (#471).
    ".java": "\nclass AcceptanceEdit%(n)d {\n}\n",
    ".rs": "\npub fn acceptance_edit_%(n)d() -> u32 {\n    %(n)d\n}\n",
}


def trial_order(trial):
    """Odd trials run the baseline first, even trials the candidate first."""
    return ROLES if trial % 2 == 1 else tuple(reversed(ROLES))


def edit_target(corpus):
    """The first sorted source file in a supported language, relative path."""
    for path in sorted(p for p in corpus.rglob("*") if p.is_file()):
        name = path.name
        if path.suffix in SUFFIXES and not name.endswith(".d.ts"):
            if ".git" not in path.relative_to(corpus).parts:
                return path.relative_to(corpus)
    raise SystemExit(f"No Python, TypeScript, Java or Rust file in {corpus}")


def edited_bytes(original, suffix, n):
    """Odd n adds one declaration to the original; even n restores it."""
    if n % 2 == 0:
        return original
    return original + (SNIPPETS[suffix] % {"n": n}).encode()


def redacted(value):
    """Never print the password of a database URL."""
    text = str(value)
    parts = urlparse(text)
    if parts.scheme.startswith("postgres") and parts.password:
        return text.replace(f":{parts.password}@", ":***@")
    return text


def db_url(admin_url, name):
    parts = urlparse(admin_url)
    return urlunparse(parts._replace(path=f"/{name}"))


class Executor:
    def __init__(self, args):
        self.args = args
        self.execute = args.execute
        self.python = args.python
        self.logs = args.results / "logs"
        self.samples = {}

    def say(self, text):
        print(("" if self.execute else "[plan] ") + text, flush=True)

    def run(self, argv, env=None, cwd=None, capture=False):
        self.say(" ".join(redacted(a) for a in argv))
        if not self.execute:
            return ""
        merged = {**os.environ, **(env or {})}
        done = subprocess.run(
            [str(a) for a in argv],
            env=merged,
            cwd=cwd,
            check=True,
            text=True,
            stdout=subprocess.PIPE if capture else None,
        )
        return done.stdout if capture else ""

    def psql(self, sql):
        return self.run(
            ["psql", self.args.admin_url, "-tAc", sql], capture=True
        ).strip()

    def database(self, role, corpus, trial):
        name = f"occurrence_{role}_{corpus}_t{trial}_{uuid4().hex[:6]}_test"
        self.psql(f'CREATE DATABASE "{name}"')
        url = db_url(self.args.admin_url, name)
        env = {"DATABASE_URL": url}
        self.run(
            [self.python, "-m", "alembic", "upgrade", "head"],
            env=env,
            cwd=self.args.checkouts[role],
        )
        return name, url

    def drop(self, name):
        self.psql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')

    def start_service(self, role, url, port):
        checkout = self.args.checkouts[role]
        env = {
            "DATABASE_URL": url,
            "PYTHONPATH": f"{checkout}:{checkout / 'vector_store_service'}",
            "PYTHON_DOTENV_DISABLED": "1",
            "EMBEDDING_PROVIDER": "mock",
            "VECTOR_DIMENSION": "1024",
        }
        argv = [
            self.python, "-m", "uvicorn", "src.api.v1.main:app",
            "--host", "127.0.0.1", "--port", port,
        ]  # fmt: skip
        self.say(f"start vector service ({role}) on 127.0.0.1:{port}")
        if not self.execute:
            return None
        self.logs.mkdir(parents=True, exist_ok=True)
        log = open(self.logs / f"vector-{role}-{port}.log", "w")
        proc = subprocess.Popen(
            [str(a) for a in argv],
            env={**os.environ, **env},
            cwd=checkout / "vector_store_service",
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        for _ in range(60):
            try:
                with urlopen(f"http://127.0.0.1:{port}/health", timeout=2):
                    return proc
            except OSError:
                time.sleep(1)
        proc.kill()
        raise SystemExit(f"Vector service for {role} did not become healthy")

    def stop_service(self, proc):
        if proc is not None:
            proc.terminate()
            proc.wait(timeout=30)

    def stage(self, role, url, port, corpus_dir, stage, state, *, vacuum=False):
        argv = [
            self.python, Path(__file__).with_name("measure_occurrence_ingestion.py"),
            "--implementation", self.args.checkouts[role],
            "--corpus", corpus_dir, "--stage", stage,
            "--vector-url", f"http://127.0.0.1:{port}",
            "--identity-state", state,
        ]  # fmt: skip
        if vacuum:
            argv.append("--vacuum")
        env = {
            "DATABASE_URL": url,
            "PYTHON_DOTENV_DISABLED": "1",
            "EMBEDDING_PROVIDER": "mock",
            "VECTOR_DIMENSION": "1024",
            # The stage's stale-vector cleanup reads this setting, not --vector-url.
            "VECTOR_STORE_SERVICE_URL": f"http://127.0.0.1:{port}",
        }
        out = self.run(argv, env=env, capture=True)
        if not self.execute:
            return None
        lines = [line for line in out.splitlines() if line.strip()]
        return json.loads(lines[-1])

    def reads(self, url, corpus_dir):
        argv = [
            self.python, Path(__file__).with_name("measure_occurrence_reads.py"),
            "--implementation", self.args.checkouts["candidate"],
            "--corpus", corpus_dir,
        ]  # fmt: skip
        out = self.run(argv, env={"DATABASE_URL": url}, capture=True)
        return json.loads(out) if self.execute else None

    def save(self, sample, corpus, role, name):
        folder = self.args.results / corpus / role
        self.say(f"save {folder / name}")
        if self.execute:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(json.dumps(sample, sort_keys=True, indent=1))


def stage_sequence(ex, role, corpus, source, trial, port, *, reads=False):
    """One database, one vector service, full -> unchanged -> edited."""
    args = ex.args
    work = Path(tempfile.mkdtemp(prefix="occurrence-corpus-")) if ex.execute else None
    name, url = ex.database(role, corpus, trial)
    service = ex.start_service(role, url, port)
    try:
        ex.say(f"copy {source} to a private working directory")
        if ex.execute:
            shutil.copytree(source, work / "c", symlinks=True)
        corpus_dir = (work / "c") if work else Path("<working copy>")
        target = args.targets[corpus]
        original = (corpus_dir / target).read_bytes() if ex.execute else b""
        state = (work / "ids.json") if work else Path("<identity state>")
        samples = {}
        for stage in STAGES:
            if stage == "edited":
                ex.say(f"edit 1: add one declaration to {target}")
                if ex.execute:
                    (corpus_dir / target).write_bytes(
                        edited_bytes(original, target.suffix, 1)
                    )
            if stage == "unchanged" and reads and role == "candidate":
                sample = ex.reads(url, corpus_dir)
                ex.save(sample, corpus, role, "reads.json")
            sample = ex.stage(role, url, port, corpus_dir, stage, state)
            ex.save(sample, corpus, role, f"trial{trial}-{stage}.json")
            samples[stage] = sample
        if ex.execute and role == "candidate":
            grew = samples["edited"]["occurrences"] - samples["full"]["occurrences"]
            if grew != 1:
                raise SystemExit(
                    f"{corpus} trial {trial}: the edit added {grew} occurrences, "
                    f"expected 1; {target} may not be an eligible file. "
                    "The trial is not valid."
                )
        return samples
    finally:
        ex.stop_service(service)
        ex.drop(name) if ex.execute else ex.say(f"drop database {name}")
        if work:
            shutil.rmtree(work, ignore_errors=True)


def churn_sequence(ex, corpus, source, port):
    """Candidate only: N add/remove edits, the last with VACUUM -> churn.json."""
    n_edits = ex.args.churn_edits
    work = Path(tempfile.mkdtemp(prefix="occurrence-churn-")) if ex.execute else None
    name, url = ex.database("candidate", f"{corpus}churn", 0)
    service = ex.start_service("candidate", url, port)
    try:
        if ex.execute:
            shutil.copytree(source, work / "c", symlinks=True)
        corpus_dir = (work / "c") if work else Path("<working copy>")
        target = ex.args.targets[corpus]
        original = (corpus_dir / target).read_bytes() if ex.execute else b""
        state = (work / "ids.json") if work else Path("<identity state>")
        fresh = ex.stage("candidate", url, port, corpus_dir, "full", state)
        ex.save(fresh, corpus, "candidate", "churn-00-full.json")
        for n in range(1, n_edits + 1):
            ex.say(f"churn edit {n}/{n_edits}: {'add' if n % 2 else 'restore'}")
            if ex.execute:
                (corpus_dir / target).write_bytes(
                    edited_bytes(original, target.suffix, n)
                )
            last = n == n_edits
            sample = ex.stage(
                "candidate", url, port, corpus_dir, "edited", state, vacuum=last
            )
            ex.save(
                sample,
                corpus,
                "candidate",
                "churn.json" if last else f"churn-{n:02d}.json",
            )
    finally:
        ex.stop_service(service)
        ex.drop(name) if ex.execute else ex.say(f"drop database {name}")
        if work:
            shutil.rmtree(work, ignore_errors=True)


def revision(checkout):
    out = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    return out.stdout.strip() or "unknown"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument(
        "--corpus", action="append", required=True, metavar="NAME=DIR",
        help="repeatable; every corpus gets the full paired schedule",
    )  # fmt: skip
    parser.add_argument("--admin-url", required=True)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--trials", type=int, default=5, help="trials to run now")
    parser.add_argument(
        "--first-trial",
        type=int,
        default=1,
        help="number of the first trial; use 6 to repeat inconclusive measures "
        "(churn and reads are taken only when this is 1)",
    )
    parser.add_argument("--churn-edits", type=int, default=20)
    parser.add_argument("--base-port", type=int, default=18100)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    if urlparse(args.admin_url).hostname not in LOOPBACK:
        parser.error("Use a dedicated loopback PostgreSQL instance")
    last = args.first_trial + args.trials - 1
    if args.trials < 1 or args.first_trial < 1 or args.churn_edits < 2:
        parser.error("--trials and --first-trial must be at least 1, --churn-edits 2")
    if last > MAX_TRIALS:
        parser.error(
            f"trials may not go beyond trial {MAX_TRIALS} (the bounded maximum)"
        )
    args.last_trial = last
    args.corpora = {}
    for item in args.corpus:
        name, _, directory = item.partition("=")
        if not re.fullmatch(r"[a-z0-9]{1,16}", name) or not Path(directory).is_dir():
            parser.error(f"--corpus {item!r}: expected NAME=EXISTING_DIRECTORY")
        args.corpora[name] = Path(directory).resolve()
    args.checkouts = {
        "baseline": args.baseline.resolve(),
        "candidate": args.candidate.resolve(),
    }
    args.targets = {n: edit_target(d) for n, d in args.corpora.items()}
    return args


def main(argv=None):
    args = parse_args(argv)
    ex = Executor(args)
    if args.execute and sys.platform != "linux":
        raise SystemExit("Peak RSS needs Linux ru_maxrss; run this on the Linux host")
    manifest = {
        "baseline_revision": revision(args.baseline),
        "candidate_revision": revision(args.candidate),
        "first_trial": args.first_trial,
        "last_trial": args.last_trial,
        "churn_edits": args.churn_edits,
        "edit_targets": {n: str(t) for n, t in args.targets.items()},
        "corpora": {n: str(d) for n, d in args.corpora.items()},
    }
    ex.say("manifest " + json.dumps(manifest, sort_keys=True))
    if args.execute:
        args.results.mkdir(parents=True, exist_ok=True)
        for earlier in sorted(args.results.glob("run-manifest-*.json")):
            before = json.loads(earlier.read_text())
            same = all(
                before.get(k) == manifest[k]
                for k in ("baseline_revision", "candidate_revision", "edit_targets")
            )
            if not same:
                raise SystemExit(
                    f"{earlier.name} used different revisions or edit targets; "
                    "trials from different builds must not be mixed"
                )
        manifest["postgres"] = ex.psql("SELECT version()")
        name = f"run-manifest-{args.first_trial:02d}-{args.last_trial:02d}.json"
        (args.results / name).write_text(json.dumps(manifest, sort_keys=True, indent=1))
    port = args.base_port
    for corpus, source in args.corpora.items():
        for trial in range(args.first_trial, args.last_trial + 1):
            for role in trial_order(trial):
                stage_sequence(
                    ex, role, corpus, source, trial, port,
                    reads=(trial == 1),
                )  # fmt: skip
        if args.first_trial == 1:
            churn_sequence(ex, corpus, source, port)
    compare = Path(__file__).with_name("compare_occurrence_runs.py")
    ex.say(f"next: {args.python} {compare} {args.results} --json verdicts.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())

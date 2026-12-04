"""Build the exported corpora for the Phase 6 cost benchmark (#471).

    python scripts/build_occurrence_corpus.py c2 --out DIR
    python scripts/build_occurrence_corpus.py foundry --out DIR [--rev 3fcdb07]
    python scripts/build_occurrence_corpus.py dense --out DIR [--declarations 10000]

`c2` fetches each pinned repository of corpus-c2.json by commit (network, shallow)
and exports only its source files plus its licence file. `foundry` exports a
revision of this repository with `git archive`. `dense` writes one synthetic Java
file with many declarations, because no real file is dense enough to exercise a
late page. Each command prints the corpus digest, which the runner records too.
"""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

try:  # run as a script, or imported as scripts.build_occurrence_corpus
    from occurrence_cost_lib import corpus_digest
except ImportError:
    from scripts.occurrence_cost_lib import corpus_digest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "DOCS/evaluations/declaration-survival/corpus-c2.json"
LICENSE_NAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENSE-MIT", "COPYING")


def wanted(relative, suffixes, excluded):
    """True for a source path of a selected language that is not excluded."""
    path = "/" + relative.replace("\\", "/")
    return path.endswith(tuple(suffixes)) and not any(
        fragment in path for fragment in excluded
    )


def validate_manifest(manifest):
    """Every repository is pinned by a full commit and declares its licence."""
    problems = []
    for repo in manifest["repositories"]:
        commit = repo.get("commit", "")
        if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
            problems.append(f"{repo.get('name')}: commit is not a full SHA-1")
        if not repo.get("license"):
            problems.append(f"{repo.get('name')}: licence not recorded")
        if repo.get("language") not in manifest["include_suffixes"]:
            problems.append(f"{repo.get('name')}: language has no suffix list")
    return problems


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def export_repository(repo, manifest, out):
    suffixes = manifest["include_suffixes"][repo["language"]]
    excluded = manifest["exclude_path_fragments"]
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        git("init", "-q", cwd=work)
        git(
            "config", "core.autocrlf", "false", cwd=work
        )  # byte-identical on every host
        git("fetch", "-q", "--depth", "1", repo["url"], repo["commit"], cwd=work)
        git("checkout", "-q", "FETCH_HEAD", cwd=work)
        copied = 0
        for path in sorted(work.rglob("*")):
            relative = path.relative_to(work).as_posix()
            if ".git/" in relative + "/" or not path.is_file():
                continue
            licence = path.parent == work and path.name in LICENSE_NAMES
            if licence or wanted(relative, suffixes, excluded):
                target = out / repo["name"] / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
                copied += not licence
        return copied


def build_c2(out):
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    problems = validate_manifest(manifest)
    if problems:
        raise SystemExit("Invalid corpus manifest: " + "; ".join(problems))
    return {
        r["name"]: export_repository(r, manifest, out) for r in manifest["repositories"]
    }


def build_foundry(out, rev):
    archive = subprocess.run(
        ["git", "archive", "--format=tar", rev],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(out)], input=archive, check=True)
    return {
        "revision": subprocess.check_output(
            ["git", "rev-parse", rev], cwd=ROOT, text=True
        ).strip()
    }


def dense_source(count):
    lines = ["class Dense {"]
    lines += [f"    void m{i}() {{}}" for i in range(count)]
    lines.append("}")
    return "\n".join(lines) + "\n"


def build_dense(out, count):
    (out / "Dense.java").write_text(dense_source(count), encoding="utf-8")
    return {"declarations": count + 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", choices=["c2", "foundry", "dense"])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--rev", default="3fcdb07")
    parser.add_argument("--declarations", type=int, default=10000)
    args = parser.parse_args()
    if args.out.exists() and any(args.out.iterdir()):
        parser.error("--out must be a new or empty directory")
    args.out.mkdir(parents=True, exist_ok=True)
    detail = {
        "c2": lambda: build_c2(args.out),
        "foundry": lambda: build_foundry(args.out, args.rev),
        "dense": lambda: build_dense(args.out, args.declarations),
    }[args.corpus]()
    print(
        json.dumps(
            {
                "corpus": args.corpus,
                "out": str(args.out),
                "sha256": corpus_digest(args.out),
                "detail": detail,
            }
        )
    )


if __name__ == "__main__":
    sys.exit(main())

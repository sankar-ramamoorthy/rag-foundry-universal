"""Apply the Phase 6 occurrence tolerances to paired benchmark results (#471).

Result layout, one runner stdout JSON per file (stage: full, unchanged, edited):

    RESULTS/<corpus>/<baseline|candidate>/trial<N>-<stage>.json
    RESULTS/<corpus>/candidate/reads.json   from measure_occurrence_reads.py
    RESULTS/<corpus>/candidate/churn.json   optional: the runner's output with
        --vacuum after the last of a fixed edit sequence

Trial N of the baseline pairs with trial N of the candidate. Prints one table
per corpus. A failed tolerance is an owner decision, so the exit status is 0
unless --strict is given; missing samples always exit 2.
"""

import argparse
import json
from pathlib import Path
import re
import sys

try:
    import occurrence_cost_lib as lib
except ImportError:
    from scripts import occurrence_cost_lib as lib

STAGES = ("full", "unchanged", "edited")
NAME = re.compile(r"trial(\d+)-(full|unchanged|edited)\.json$")


def load_trials(corpus_dir):
    trials = {"baseline": {s: {} for s in STAGES}, "candidate": {s: {} for s in STAGES}}
    for role in trials:
        for path in sorted((corpus_dir / role).glob("trial*-*.json")):
            match = NAME.search(path.name)
            if match:
                number, stage = int(match.group(1)), match.group(2)
                trials[role][stage][number] = json.loads(path.read_text())
    paired = {role: {} for role in trials}
    for stage in STAGES:
        common = sorted(
            trials["baseline"][stage].keys() & trials["candidate"][stage].keys()
        )
        for role in trials:
            paired[role][stage] = [trials[role][stage][n] for n in common]
    return paired


def churn_rows(corpus_dir, paired):
    path = corpus_dir / "candidate" / "churn.json"
    full = paired["candidate"].get("full")
    if not path.exists() or not full:
        return [{"measure": "storage_after_churn", "verdict": "missing"}]
    after = json.loads(path.read_text()).get("relations_after_vacuum")
    if not after:
        return [{"measure": "storage_after_churn", "verdict": "missing"}]

    def occurrence_bytes(relations):
        return relations.get("declaration_blocks", 0) + relations.get(
            "document_nodes", 0
        )

    return [
        lib.churn_verdict(
            occurrence_bytes(full[0]["relations_after"]), occurrence_bytes(after)
        )
    ]


def report(results):
    out = {}
    for corpus_dir in sorted(
        p
        for p in results.iterdir()
        if p.is_dir() and ((p / "baseline").is_dir() or (p / "candidate").is_dir())
    ):
        paired = load_trials(corpus_dir)
        entry = lib.evaluate_corpus(paired)
        reads = corpus_dir / "candidate" / "reads.json"
        entry["reads"] = (
            lib.evaluate_reads(json.loads(reads.read_text()))
            if reads.exists()
            else [{"measure": "reads", "verdict": "missing"}]
        )
        entry["churn"] = churn_rows(corpus_dir, paired)
        entry["trials"] = {s: len(paired["candidate"][s]) for s in STAGES}
        out[corpus_dir.name] = entry
    return out


def render(report_by_corpus):
    lines = []
    for corpus, entry in report_by_corpus.items():
        lines += [f"## {corpus} (paired trials per stage: {entry['trials']})", ""]
        lines += [
            "| Stage | Measure | Delta / value | Allowed | Verdict |",
            "| --- | --- | --- | --- | --- |",
        ]
        for stage in (*STAGES, "reads", "churn"):
            for row in entry[stage]:
                delta = row.get("delta")
                allowed = row.get("allowed")
                note = f" ({row['note']})" if row.get("note") else ""
                problems = "; ".join(row.get("problems", []))
                shown = "" if delta is None else format(delta, ".4g")
                limit = "" if allowed is None else format(allowed, ".4g")
                unit = row.get("unit", "")
                tail = f" {problems}" if problems else ""
                lines.append(
                    f"| {stage} | {row['measure']} | {shown} {unit} | {limit} | "
                    f"{row['verdict']}{note}{tail} |"
                )
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--json", type=Path, help="also write the verdicts as JSON")
    parser.add_argument(
        "--strict", action="store_true", help="exit 1 when any verdict fails"
    )
    args = parser.parse_args()
    data = report(args.results)
    if args.json:
        args.json.write_text(json.dumps(data, indent=2, sort_keys=True))
    print(render(data))
    verdicts = [
        r["verdict"]
        for e in data.values()
        for k, rows in e.items()
        if k != "trials"
        for r in rows
    ]
    if "missing" in verdicts:
        return 2
    return 1 if args.strict and "fail" in verdicts else 0


if __name__ == "__main__":
    sys.exit(main())

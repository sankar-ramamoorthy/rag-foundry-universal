"""Apply the Phase 6 occurrence tolerances to paired benchmark results (#471).

Result layout, one runner stdout JSON per file (stage: full, unchanged, edited):

    RESULTS/<corpus>/<baseline|candidate>/trial<N>-<stage>.json
    RESULTS/<corpus>/candidate/reads.json   from measure_occurrence_reads.py
    RESULTS/<corpus>/candidate/churn-00-full.json   the churn lifecycle's fresh load
    RESULTS/<corpus>/candidate/churn.json   the runner's output with --vacuum
        after the last of a fixed edit sequence

Trial N of the baseline pairs with trial N of the candidate. Prints one table
per corpus. A failed tolerance is an owner decision, so the exit status is 0
unless --strict is given. Exit 2: samples are missing. Exit 3: a measure is
inconclusive (fewer than --min-trials paired trials, or paired values that
straddle the bound with a spread larger than the bound); repeat trials up to
MAX_TRIALS in all, after which it stays inconclusive for the owner to decide.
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
    """declaration_blocks alone, against the churn lifecycle's own fresh load."""
    folder = corpus_dir / "candidate"
    path = folder / "churn.json"
    fresh_path = folder / "churn-00-full.json"
    if fresh_path.exists():
        fresh = json.loads(fresh_path.read_text())
    elif paired["candidate"].get("full"):
        fresh = paired["candidate"]["full"][0]
    else:
        fresh = None
    if not path.exists() or fresh is None:
        return [{"measure": "storage_after_churn", "verdict": "missing"}]
    churn = json.loads(path.read_text())
    after = churn.get("relations_after_vacuum")
    start = fresh["relations_after"].get("declaration_blocks")
    if not after or not start:
        return [{"measure": "storage_after_churn", "verdict": "missing"}]
    rows = [lib.churn_verdict(start, after["declaration_blocks"])]
    before_vacuum = (churn.get("relations_after") or {}).get("declaration_blocks")
    if before_vacuum:
        dead = (churn.get("storage_breakdown") or {}).get("declaration_blocks", {})
        rows.append(
            {
                "measure": "blocks_before_vacuum",
                "delta": before_vacuum / start,
                "unit": "ratio",
                "verdict": "diagnostic",
                "note": f"dead tuples {dead.get('dead_tuples', 'n/a')} before vacuum",
            }
        )
    return rows


def report(results, min_trials=lib.MIN_TRIALS):
    out = {}
    for corpus_dir in sorted(
        p
        for p in results.iterdir()
        if p.is_dir() and ((p / "baseline").is_dir() or (p / "candidate").is_dir())
    ):
        paired = load_trials(corpus_dir)
        entry = lib.evaluate_corpus(paired, min_trials)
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
                if row.get("range"):
                    low, high = row["range"]
                    note += f" [range {low:.4g} to {high:.4g}, {row['trials']} trials]"
                if row.get("reason"):
                    note += f" {row['reason']}"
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


def repetition_advice(data):
    """Which corpora to repeat for inconclusive measures, within MAX_TRIALS."""
    lines = []
    for corpus, entry in data.items():
        names = sorted(
            {
                f"{stage}:{r['measure']}"
                for stage in STAGES
                for r in entry[stage]
                if r["verdict"] == "inconclusive"
            }
        )
        if not names:
            continue
        done = max(entry["trials"].values())
        if done < lib.MAX_TRIALS:
            more = min(lib.MIN_TRIALS, lib.MAX_TRIALS - done)
            lines.append(
                f"{corpus}: inconclusive {', '.join(names)}. Repeat: run the driver "
                f"with --corpus {corpus}=... --first-trial {done + 1} --trials {more}."
            )
        else:
            lines.append(
                f"{corpus}: still inconclusive after {done} trials "
                f"({', '.join(names)}); this is the owner's decision."
            )
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--json", type=Path, help="also write the verdicts as JSON")
    parser.add_argument(
        "--strict", action="store_true", help="exit 1 when any verdict fails"
    )
    parser.add_argument(
        "--min-trials",
        type=int,
        default=lib.MIN_TRIALS,
        help="paired trials needed for a verdict (lower only for a pre-flight)",
    )
    args = parser.parse_args()
    data = report(args.results, args.min_trials)
    if args.json:
        args.json.write_text(json.dumps(data, indent=2, sort_keys=True))
    print(render(data))
    advice = repetition_advice(data)
    for line in advice:
        print(line)
    verdicts = [
        r["verdict"]
        for e in data.values()
        for k, rows in e.items()
        if k != "trials"
        for r in rows
    ]
    if "missing" in verdicts:
        return 2
    if "inconclusive" in verdicts:
        return 3
    return 1 if args.strict and "fail" in verdicts else 0


if __name__ == "__main__":
    sys.exit(main())

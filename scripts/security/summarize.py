"""The security paper's result tables, recomputed from the per-run result files.

    python scripts/security/summarize.py runs/sec-final [--app wackopicko]
    python scripts/security/summarize.py runs/sec-final-bwapp2 --app bwapp

Reads every `sec__<app>__<front>__*.json` that `security/campaign.py` wrote under the
directory and prints, per application, for each front end (Katalyze's explorer, ZAP's own
crawlers): documented detectable vulnerabilities found per run, mean and range, under

- the pre-set rule (fixed before the runs): `score.found_detectable`, as `campaign.score()`
  matched alerts to documented vulnerabilities by class and page;
- the strict rule (post-hoc): a vulnerability counts only if one of its matched alerts
  names a parameter (a DOM-XSS alert on a page URL with a payload fragment names none);

each with the two-sided Mann-Whitney U p-value and the Vargha-Delaney A12 (Katalyze against
ZAP), the union over runs, and what the front end left in ZAP's site tree before the
active scan (mean navigation seconds, paths, requests, documented paths reached).
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from scipy import stats

FRONTS = ("katalyze", "zap")


def strict_found(by_vulnerability: dict) -> set[str]:
    return {
        vid
        for vid, entry in by_vulnerability.items()
        if entry["detectable"] and any(alert.get("param") for alert in entry["alerts"])
    }


def preset_found(by_vulnerability: dict) -> set[str]:
    return {vid for vid, e in by_vulnerability.items() if e["detectable"] and e["found"]}


def a12(a: list[float], b: list[float]) -> float:
    return sum((x > y) + 0.5 * (x == y) for x in a for y in b) / (len(a) * len(b))


def mann_whitney(a: list[float], b: list[float]) -> float:
    if len(set(a) | set(b)) == 1:
        return 1.0
    return float(stats.mannwhitneyu(a, b, alternative="two-sided").pvalue)


def _range(values: list[float]) -> str:
    return f"{statistics.mean(values):.1f} ({min(values):g}-{max(values):g})"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("root", type=Path)
    parser.add_argument("--app", help="only this application (default: every one found)")
    args = parser.parse_args()

    runs: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for path in sorted(args.root.rglob("sec__*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if args.app and record["app"] != args.app:
            continue
        runs[(record["app"], record["front"])].append(record)

    for app in sorted({app for app, _ in runs}):
        groups = {front: runs.get((app, front), []) for front in FRONTS}
        if not all(groups.values()):
            print(f"{app}: missing a front end ({ {f: len(g) for f, g in groups.items()} })")
            continue
        detectable = groups["katalyze"][0]["score"]["detectable"]
        print(f"{app}: runs " + ", ".join(f"{f} {len(g)}" for f, g in groups.items())
              + f"; {detectable} documented detectable vulnerabilities")
        for rule, found in (("pre-set", preset_found), ("strict", strict_found)):
            sets = {f: [found(r["score"]["by_vulnerability"]) for r in g]
                    for f, g in groups.items()}
            counts = {f: [float(len(s)) for s in v] for f, v in sets.items()}
            k, z = counts["katalyze"], counts["zap"]
            unions = {f: sorted(set().union(*v)) for f, v in sets.items()}
            print(f"  found per run, {rule:7}  katalyze {_range(k):14} zap {_range(z):14}"
                  f"  MWU p {mann_whitney(k, z):.3f}  A12 {a12(k, z):.2f}"
                  f"  union {len(unions['katalyze'])} / {len(unions['zap'])}"
                  f"  ({' '.join(unions['katalyze'])} / {' '.join(unions['zap'])})")
        for label, field in (
            ("navigation s", lambda r: r["navigation"].get("explore_s", 0.0)),
            ("paths", lambda r: r["reached_before_scan"]["paths"]),
            ("requests", lambda r: r["reached_before_scan"]["messages"]),
            ("documented paths reached",
             lambda r: r["reached_before_scan"].get("documented_paths_reached")),
        ):
            values = {f: [field(r) for r in g] for f, g in groups.items()}
            if any(v is None for vs in values.values() for v in vs):
                continue
            print(f"  {label:25} " + "  ".join(
                f"{f} {statistics.mean(v):.1f} (max {max(v):g})" for f, v in values.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

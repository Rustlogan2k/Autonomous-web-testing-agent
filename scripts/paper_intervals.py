"""Intervals and equivalence bounds for the paper's "no difference" claims.

    python scripts/paper_intervals.py [--resamples 20000] [--seed 0]

Post-hoc analysis (added 2026-12-01, after every result was in): it changes no number in the
paper, it only puts an interval on differences the paper calls not significant. A
non-significant test does not show that two tools are level, so for each comparison this
prints the difference, its 95% interval, and the equivalence bound: the smallest margin d for
which a two one-sided tests (TOST) procedure at alpha 0.05 declares the difference to lie
within +-d, i.e. the larger end of the 90% interval in absolute value. A bound of 2.0 reads
"the data rule out a difference larger than 2.0 points"; no margin is chosen in advance.

Main benchmark (branch coverage, `scripts/compare_with_webrled.py`'s result files): the
difference of each agent's six-application average (the mean of its six per-application
means) from WebRLED's ten runs and from the count-based explorer's ten runs. Two intervals:

- Welch: the average difference has variance sum_app (s1^2/n1 + s2^2/n2) / 36, with
  Welch-Satterthwaite degrees of freedom;
- bootstrap: runs are resampled with replacement within each application and tool, and the
  percentile interval of the average difference is taken (it makes no normality assumption).

The equivalence bound uses the Welch 90% interval.

Held-out benchmark (server line coverage, `scripts/heldout/score.py`'s collection): the same
per application, for each agent against WebRLED as we ran it.
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import random
import statistics
import sys
from pathlib import Path

from scipy import stats

ROOT = Path(__file__).resolve().parents[1]


def _script(name: str, path: Path):  # noqa: ANN202
    """Import a sibling script by its path, so that nothing is added to `sys.path`."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_compare = _script("compare_with_webrled", ROOT / "scripts" / "compare_with_webrled.py")
APPS, OUR_RESULTS, branch_coverage = _compare.APPS, _compare.OUR_RESULTS, _compare.branch_coverage
collect = _script("heldout_score", ROOT / "scripts" / "heldout" / "score.py").collect

#: Main-benchmark agents, in the order of the paper's tables (Tables 3 and 5).
AGENTS = [
    ("hybrid_final_v5", "count-based explorer"),
    ("hybrid_curiosity_v5_pub", "curiosity, WebExplor's settings"),
    ("hybrid_goexplore_v5", "Go-Explore, learned returns"),
    ("hybrid_curiosity_v5", "curiosity Q-learning"),
    ("hybrid_bandit_v5", "bandit (untuned)"),
    ("hybrid_deep_v5", "deep curiosity DQN"),
    ("hybrid_final_v8", "round 4 (post-hoc)"),
    ("hybrid_final_v9t", "round 5 ablation (post-hoc)"),
    ("hybrid_final_v9", "round 5, named primary"),
]
REFERENCE = "hybrid_final_v5"
WEBRLED = "runs/gha-webrled/results"
#: Held-out sources, as in the paper's held-out table: (agent, directory, applications or None).
HELDOUT = [
    ("WebRLED", "runs/heldout-webrled", None),
    ("hybrid_final_v5", "runs/heldout-final", None),
    ("hybrid_curiosity_v5_pub", "runs/heldout-final", None),
    ("hybrid_final_v8", "runs/heldout-v8", None),
    ("hybrid_final_v9", "runs/heldout-v9", ["timeoff", "agilefant", "gadael"]),
    ("hybrid_final_v9", "runs/heldout-v9-parabank", ["parabank"]),  # rerun after the hang fix
]
HELDOUT_APPS = ["timeoff", "parabank", "agilefant", "gadael"]


def _variance_of_mean(values: list[float]) -> float:
    return statistics.variance(values) / len(values) if len(values) > 1 else 0.0


def welch_interval(
    groups: list[tuple[list[float], list[float]]], level: float
) -> tuple[float, float, float]:
    """Mean over `groups` of (mean(a) - mean(b)), and its Welch interval at `level`."""
    k = len(groups)
    diff = statistics.mean(statistics.mean(a) - statistics.mean(b) for a, b in groups)
    parts = [(_variance_of_mean(a), len(a), _variance_of_mean(b), len(b)) for a, b in groups]
    variance = sum(va + vb for va, _, vb, _ in parts) / k**2
    if variance == 0:
        return diff, diff, diff
    denominator = sum(
        (va**2 / (na - 1) if na > 1 else 0.0) + (vb**2 / (nb - 1) if nb > 1 else 0.0)
        for va, na, vb, nb in parts
    ) / k**4
    dof = variance**2 / denominator
    half = float(stats.t.ppf(0.5 + level / 2, dof)) * math.sqrt(variance)
    return diff, diff - half, diff + half


def bootstrap_interval(
    groups: list[tuple[list[float], list[float]]], resamples: int, rng: random.Random
) -> tuple[float, float]:
    """95% percentile interval of the mean-over-groups difference, resampling within groups."""
    draws = []
    for _ in range(resamples):
        total = 0.0
        for a, b in groups:
            total += statistics.fmean(rng.choices(a, k=len(a))) - statistics.fmean(
                rng.choices(b, k=len(b))
            )
        draws.append(total / len(groups))
    draws.sort()
    return draws[int(0.025 * resamples)], draws[int(0.975 * resamples) - 1]


def report(
    label: str,
    groups: list[tuple[list[float], list[float]]],
    resamples: int,
    rng: random.Random,
) -> None:
    diff, lo, hi = welch_interval(groups, 0.95)
    _, lo90, hi90 = welch_interval(groups, 0.90)
    blo, bhi = bootstrap_interval(groups, resamples, rng)
    bound = max(abs(lo90), abs(hi90))
    print(
        f"  {label:34} {diff:+6.2f}  Welch [{lo:+6.2f}, {hi:+6.2f}]"
        f"  bootstrap [{blo:+6.2f}, {bhi:+6.2f}]  equivalence bound {bound:5.2f}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--resamples", type=int, default=20_000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = random.Random(args.seed)

    webrled = branch_coverage([WEBRLED], None)
    runs = {arm: branch_coverage(OUR_RESULTS, arm) for arm, _ in AGENTS}
    print("Main benchmark, six-application average, difference in points (95% intervals)")
    for reference_name, reference in [("WebRLED", webrled), (REFERENCE, runs[REFERENCE])]:
        print(f"against {reference_name}:")
        for arm, description in AGENTS:
            if arm == REFERENCE and reference_name == REFERENCE:
                continue
            ours = runs[arm]
            if not all(ours[app] for app in APPS):
                print(f"  {arm}: missing applications")
                continue
            counts = "/".join(str(len(ours[app])) for app in APPS)
            label = f"{description} (n={counts})" if len(set(counts.split("/"))) > 1 else (
                f"{description} (n={len(ours[APPS[0]])})"
            )
            report(label, [(ours[app], reference[app]) for app in APPS], args.resamples, rng)

    print("\nHeld-out benchmark, per application, difference from WebRLED in points")
    heldout: dict[tuple[str, str], list[float]] = {}
    for agent, directory, apps in HELDOUT:
        collected = collect(ROOT / directory)
        for app in HELDOUT_APPS:
            if apps is None or app in apps:
                heldout.setdefault((app, agent), []).extend(collected.get((app, agent), []))
    for app in HELDOUT_APPS:
        reference = heldout.get((app, "WebRLED"), [])
        if not reference:
            print(f"{app}: no valid WebRLED result")
            continue
        print(f"{app}:")
        for agent in dict.fromkeys(agent for agent, _, _ in HELDOUT if agent != "WebRLED"):
            values = heldout.get((app, agent), [])
            if values:
                report(f"{agent} (n={len(values)})", [(values, reference)], args.resamples, rng)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

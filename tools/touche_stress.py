"""Smallest number of positive missing judgments able to reverse the pooled result."""

import csv
import json
import math
import sys
from collections import defaultdict

if __package__:
    from .touche import ARMS, ROOT, K, rounded
else:
    from touche import ARMS, ROOT, K, rounded


def frontier(orders, known, counts, documents, cutoff=K):
    """Best achievable change per budget for one topic, allowing grades 0, 1 and 2."""
    weights = defaultdict(float)
    for sign, ranking in zip((-1, 1), orders, strict=True):
        for i, doc in enumerate(ranking[:cutoff], 2):
            weights[doc] += sign / math.log2(i)
    observed = math.fsum(
        (2 ** known[d] - 1) * w for d, w in weights.items() if d in known
    )
    missing = {d: w for d, w in weights.items() if d not in known}
    unseen = documents - sum(counts) - len(missing)
    if unseen < 0 or not counts[1] + counts[2]:
        raise ValueError("inconsistent topic size or ideal")
    # Off-list positives move only the ideal. K free positions suffice to
    # saturate it, even if every missing on-list pair is assigned grade zero.
    pool = [(weight, doc) for doc, weight in missing.items()]
    pool.extend((0.0, None) for _ in range(min(cutoff, unseen)))
    pool.sort(key=lambda item: (-item[0], str(item[1]) if item[1] is not None else ""))
    candidates = []
    discounts = [1 / math.log2(i + 2) for i in range(cutoff)]
    for used in range(len(pool) + 1):
        for twos in range(used + 1):
            ones = used - twos
            ideal = 3 * sum(discounts[: counts[2] + twos]) + sum(
                discounts[counts[2] + twos : counts[2] + twos + counts[1] + ones]
            )
            numerator = (
                observed
                + 3 * sum(w for w, _ in pool[:twos])
                + sum(w for w, _ in pool[twos:used])
            )
            value = numerator / ideal
            if len(candidates) <= used or value > candidates[used][0] + 1e-14:
                witness = [
                    (doc, 2 if i < twos else 1)
                    for i, (_, doc) in enumerate(pool[:used])
                ]
                if len(candidates) <= used:
                    candidates.append((value, witness))
                else:
                    candidates[used] = (value, witness)
    # An at-most budget can keep a cheaper solution.
    return {
        i: record
        for i, record in enumerate(candidates)
        if not i or record[0] > max(v for v, _ in candidates[:i]) + 1e-14
    }


def allocate(frontiers):
    """Max-plus convolution, retaining one feasible assignment for each total."""
    state = {0: (0.0, [])}
    for q, curve in sorted(frontiers.items()):
        new = {}
        for previous, (value, chosen) in state.items():
            for n, (delta, assignment) in curve.items():
                budget = previous + n
                if budget not in new or value + delta > new[budget][0] + 1e-14:
                    new[budget] = (
                        value + delta,
                        chosen + ([(q, assignment)] if n else []),
                    )
        state = new
    return state


def solve(folder):
    summary = json.loads((folder / "summary.json").read_text())
    rows = defaultdict(lambda: defaultdict(list))
    known = defaultdict(dict)
    with (folder / "top.csv").open() as inp:
        for r in csv.DictReader(inp):
            q = int(r["topic"])
            rows[q][r["arm"]].append(r["id"])
            if r["grade"] != "":
                known[q][r["id"]] = int(r["grade"])
    curves = {}
    with (folder / "topics.csv").open() as inp:
        for r in csv.DictReader(inp):
            q = int(r["topic"])
            counts = [int(r[f"grade{i}"]) for i in range(3)]
            curve = frontier(
                [rows[q][a] for a in ARMS],
                known[q],
                counts,
                summary["run"]["documents"],
            )
            if (
                abs(curve[0][0] - float(r["delta"])) > 1e-9
                or abs(max(v for v, _ in curve.values()) - float(r["hi"])) > 1e-9
            ):
                raise ValueError(f"frontier disagrees with existing endpoints on {q}")
            curves[q] = curve
    score = allocate(curves)
    n = len(curves)
    if (
        not n
        or n != summary["quality"]["topics"]
        or abs(score[0][0] / n - summary["quality"]["delta"]) > 1e-9
    ):
        raise ValueError("topic set or base delta changed")
    crossing = min(b for b, (s, _) in score.items() if s > 0)
    output = {
        "minimum_positive_pairs": crossing,
        "best_mean_delta_at_most": [
            max(v for x, (v, _) in score.items() if x <= b) / n
            for b in range(crossing + 1)
        ],
        "one_hypothetical_completion": [
            {"topic": q, "id": d, "grade": g}
            for q, pairs in score[crossing][1]
            for d, g in pairs
        ],
    }
    return json.dumps(rounded(output), indent=2) + "\n"


if __name__ == "__main__":
    folder = ROOT / "results/touche"
    file = folder / "stress.json"
    text = solve(folder)
    if sys.argv[1:] == ["--write"]:
        file.write_text(text)
    elif sys.argv[1:] or file.read_text() != text:
        raise SystemExit("Unexpected argument or different Touché stress result")
    report = json.loads(text)
    print("Minimum positive pairs", report["minimum_positive_pairs"])
    print(
        "Best mean deltas at last two budgets", report["best_mean_delta_at_most"][-2:]
    )

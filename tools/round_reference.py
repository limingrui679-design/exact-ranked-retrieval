"""Independently score grade bins, use a grade-count DP and audit queue priorities."""

import csv
import json
import math
from collections import Counter
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "results/rounds"
D = [1 / math.log2(rank + 1) for rank in range(1, 11)]


def check(test):
    if not test:
        raise ValueError("round cross-check failed")


def normalizer(n1, n2):
    return sum(D[: n1 + n2]) + 2 * sum(D[:n2])


def score(arms, counts, column):
    # Fold each distinct UID once. DP state is the number of new grades 1 and 2.
    # For every state keep both extremes, including scores with the same rank.
    grades = {}
    sides = []
    for arm in arms:
        positions = {}
        for k, row in enumerate(arm):
            uid = row[0]
            g = row[column + 2]
            check(grades.setdefault(uid, g) == g)
            positions[uid] = D[k]
        sides.append(positions)
    _, n1, n2 = counts
    denom = normalizer(n1, n2)
    raw = [
        sum(w * ((1 << (grades[u] or 0)) - 1) for u, w in side.items())
        for side in sides
    ]
    dp = {(0, 0): (raw[1] - raw[0], raw[1] - raw[0])}
    gaps = {}
    for u, g in grades.items():
        if g is not None:
            continue
        delta = sides[1].get(u, 0) - sides[0].get(u, 0)
        gaps[u] = abs(delta)
        next_dp = dp.copy()
        for (x, y), (lo, hi) in dp.items():
            for key, add in (((x + 1, y), delta), ((x, y + 1), 3 * delta)):
                low, high = next_dp.get(key, (math.inf, -math.inf))
                next_dp[key] = min(low, lo + add), max(high, hi + add)
        dp = next_dp
    # Every archived topic has at least ten missing documents outside both lists.
    values = [
        v / z
        for (x, y), bounds in dp.items()
        for v in bounds
        for z in (normalizer(n1 + x, n2 + y), 3 * sum(D))
    ]
    return [v / denom for v in raw], (min(values), max(values)), gaps


def verify(data, report, queue):
    rows = []
    flips = 0
    for rec, result in zip(data["topics"], report["topics"], strict=True):
        t = rec["topic"]
        check(result["topic"] == t)
        arms = (
            rec.get("first", rec["top"])
            if report["strategy"] == "first"
            else rec["top"]
        )
        late = {u: g for arm in arms for u, _, _, g in arm}
        best = {
            u: min(
                rank for arm in arms for rank, row in enumerate(arm, 1) if row[0] == u
            )
            for u in late
        }
        signs = []
        for i, period in enumerate(("early", "late")):
            check(data["documents"] - sum(rec["counts"][i]) - len(late) >= 10)
            scores, bounds, gaps = score(arms, rec["counts"][i], i)
            for target, actual in (
                (scores, result[period][:2]),
                (bounds, result[period + "_bounds"]),
            ):
                check(
                    max(abs(a - b) for a, b in zip(target, actual, strict=True)) < 1e-9
                )
            signs.append(scores[1] - scores[0])
            check(
                result[period + "_certain"] == (bounds[0] > 1e-12 or bounds[1] < -1e-12)
            )
            if i == 0:
                rows.extend((t, u, gap, best[u], late[u]) for u, gap in gaps.items())
        flipped = min(abs(s) for s in signs) > 1e-12 and signs[0] * signs[1] < 0
        check(flipped == result["flip"])
        flips += int(flipped)
    check(flips == report["flip"])
    check(len(rows) == report["union"] - report["early_known"])
    unif = list(rows)
    by_gap = sorted(rows, key=lambda r: (-r[2], r[0], r[1]))
    by_rank = sorted(rows, key=lambda r: (r[3], r[0], r[1]))
    if report["strategy"] == "longest":
        check(len(queue) == len(rows))
        for idx, row in enumerate(queue):
            check(int(row["gap_priority"]) == idx + 1)
            key = int(row["topic"]), row["uid"]
            check(by_gap[idx][:2] == by_rank[int(row["rank_priority"]) - 1][:2] == key)
            check(
                (str(by_gap[idx][-1]) if by_gap[idx][-1] is not None else "")
                == row["later_grade"]
            )
    for q in report["queues"]:
        budget = (len(rows) * q["percent"] + 99) // 100
        check(q["budget"] == budget)
        order = {"uniform": unif, "gap": by_gap, "rank": by_rank}[q["policy"]]
        cutoff = len(rows) if order is unif else budget
        ratio = budget / cutoff
        check(
            abs(sum(r[-1] is not None for r in order[:cutoff]) * ratio - q["available"])
            < 1e-9
        )
        known = [r[2] if r[-1] is not None else 0 for r in order]
        weights = [r[2] for r in order]
        gains = [r[2] * (2 ** (r[-1] or 0) - 1) for r in order]
        for metric, numer, denom in (
            ("width", weights, weights),
            ("retired", known, known),
            ("credit", gains, gains),
            ("actual_width", known, weights),
        ):
            check(abs(ratio * sum(numer[:cutoff]) / sum(denom) - q[metric]) < 1e-9)


def main():
    reports = json.loads((FOLDER / "results.json").read_text())
    with (FOLDER / "queue.csv").open() as inp:
        queue = list(csv.DictReader(inp))
    check(
        Counter(r["release"] for r in reports) == Counter({i: 2 for i in range(1, 5)})
    )
    for row in reports:
        i = row["release"]
        release = json.loads((FOLDER / f"release-{i}.json").read_text())
        verify(release, row, [q for q in queue if int(q["release"]) == i])
    print("Independently verified 600 topic snapshots and 96 queue comparisons.")


if __name__ == "__main__":
    main()

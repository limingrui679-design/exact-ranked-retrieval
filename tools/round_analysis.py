"""Rescore fixed runs as judgments arrive and audit two prospective review queues."""

import argparse
import csv
import io
import json
import math
from collections import Counter
from statistics import fmean

from tools.audit import require
from tools.round_source import OUT, ROOT
from tools.touche import topic_bounds

DEPTH = 10
PERCENTS = (10, 25, 50, 100)


def discount(rank):
    return 1 / math.log2(rank + 1) if rank else 0.0


def dcg(grades):
    return math.fsum(
        (2 ** (grade or 0) - 1) * discount(rank) for rank, grade in enumerate(grades, 1)
    )


def ideal(counts):
    require(len(counts) == 3, "expected three grade bins")
    _, ones, twos = counts
    require(min(counts) >= 0 and ones + twos > 0, "invalid grade counts")
    return dcg(([2] * min(twos, 10) + [1] * min(ones, 10))[:DEPTH])


def orientation(x):
    return 0 if abs(x) < 1e-12 else (1 if x > 0 else -1)


def topic(record, documents, first=False):
    arms = record.get("first", record["top"]) if first else record["top"]
    t = record["topic"]
    counts = record["counts"]
    require(all(len(h) == 3 for h in counts), "expected three grade bins")
    require(
        len(arms) == 2
        and len(counts) == 2
        and all(a <= b for a, b in zip(*counts, strict=True)),
        "invalid snapshots",
    )
    ranks = {}
    grades = {}
    for j, arm in enumerate(arms):
        require(
            len(arm) == DEPTH and len({v[0] for v in arm}) == DEPTH,
            "invalid depth or duplicate",
        )
        require(arm == sorted(arm, key=lambda v: (-v[1], v[0])), "invalid order")
        for pos, (uid, score, a, b) in enumerate(arm, 1):
            require(
                score > 0 and (a is None or a == b) and b in (None, 0, 1, 2),
                "grade change or bad score",
            )
            require(
                grades.setdefault(uid, (a, b)) == (a, b), "shared grade disagreement"
            )
            ranks.setdefault(uid, [0, 0])[j] = pos
    out = {"topic": t}
    for col, key in enumerate(("early", "late")):
        histogram = Counter(v[col] for v in grades.values())
        require(
            all(histogram[g] <= counts[col][g] for g in (0, 1, 2)),
            "incorrect grade counts",
        )
        norm = ideal(counts[col])
        short, long = [dcg(r[2 + col] for r in arm) / norm for arm in arms]
        out[key] = [short, long, long - short]
        out[key + "_known"] = len(grades) - histogram[None]
        out[key + "_ideal"] = norm
        known = {d: pair[col] for d, pair in grades.items() if pair[col] is not None}
        lo, hi = topic_bounds(
            *[[v[0] for v in side] for side in arms], known, counts[col], documents
        )
        require(
            lo - 1e-12 <= long - short <= hi + 1e-12, "point estimate outside bounds"
        )
        out[key + "_bounds"] = [lo, hi]
        out[key + "_certain"] = lo > 1e-12 or hi < -1e-12
    require(
        out["early_bounds"][0] <= out["late_bounds"][0] + 1e-12
        and out["early_bounds"][1] >= out["late_bounds"][1] - 1e-12,
        "range expanded with more evidence",
    )
    a, b = (orientation(out[k][2]) for k in ("early", "late"))
    out.update(
        union=len(grades),
        flip=a * b < 0,
        tie_change=(a == 0) != (b == 0),
        same_rank=[r[0] for r in arms[0]] == [r[0] for r in arms[1]],
    )
    missing = []
    for uid, (r0, r1) in sorted(ranks.items()):
        a, b = grades[uid]
        if a is None:
            missing.append(
                {
                    "topic": t,
                    "uid": uid,
                    "short": r0,
                    "long": r1,
                    "weight": abs(discount(r1) - discount(r0)),
                    "best": min(x for x in (r0, r1) if x),
                    "late": b,
                }
            )
    return out, missing


def order(pairs, policy):
    # No late judgment or label availability enters either priority.
    def priority(p):
        value = -p["weight"] if policy == "gap" else p["best"]
        return value, p["topic"], p["uid"]

    require(policy in {"gap", "rank"}, "unknown priority")
    return sorted(pairs, key=priority)


def queue(pairs, policy, pct):
    """Expected totals under uniform review are exact, including integer rounding."""
    n = len(pairs)
    require(n and 0 < pct <= 100, "empty pool or invalid budget")
    k = math.ceil(n * pct / 100)
    if policy == "uniform":
        active, factor = pairs, k / n
    else:
        active, factor = order(pairs, policy)[:k], 1.0

    def share(metric):
        denom = math.fsum(metric(p) for p in pairs)
        if denom == 0:
            return None
        return factor * math.fsum(metric(p) for p in active) / denom

    known = [p for p in active if p["late"] is not None]
    return {
        "policy": policy,
        "percent": pct,
        "budget": k,
        "available": len(known) * factor,
        "pool": n,
        "width": share(lambda p: p["weight"]),
        "retired": share(lambda p: p["weight"] if p["late"] is not None else 0),
        "credit": share(lambda p: p["weight"] * (2 ** (p["late"] or 0) - 1)),
        "actual_width": factor
        * math.fsum(p["weight"] for p in known)
        / math.fsum(p["weight"] for p in pairs)
        if any(p["weight"] for p in pairs)
        else None,
    }


def mean_scores(rows):
    values = {}
    for key in ("early", "late"):
        values[key] = [fmean(row[key][i] for row in rows) for i in range(3)]
        values[key + "_bounds"] = [
            fmean(row[key + "_bounds"][j] for row in rows) for j in (0, 1)
        ]
        values[key + "_certain"] = sum(row[key + "_certain"] for row in rows)
        values[key + "_known"] = sum(row[key + "_known"] for row in rows)
    for key in ("flip", "tie_change", "union", "same_rank"):
        values[key] = sum(row[key] for row in rows)
    values["n"] = len(rows)
    values["ideal_changes"] = sum(r["early_ideal"] != r["late_ideal"] for r in rows)
    return values


def analyze(data, first):
    rows = []
    missing = []
    i = data["release"]
    require(
        [r["topic"] for r in data["topics"]] == list(range(1, 26 + 5 * i)),
        "invalid topic sequence",
    )
    for rec in data["topics"]:
        row, pairs = topic(rec, data["documents"], first)
        rows.append(row)
        missing.extend(pairs)
    stats = mean_scores(rows)
    require(
        len(missing) == stats["union"] - stats["early_known"], "queue size mismatch"
    )
    stats["remaining"] = sum(p["late"] is None for p in missing)
    stats["total_width"] = 3 * math.fsum(p["weight"] for p in missing) / len(rows)
    stats["common"] = mean_scores(rows[:30])
    stats["new"] = mean_scores(rows[30:]) if i > 1 else None
    stats["release"] = i
    stats["documents"] = data["documents"]
    stats["strategy"] = "first" if first else "longest"
    stats["queues"] = [
        queue(missing, policy, pct)
        for pct in PERCENTS
        for policy in ("gap", "rank", "uniform")
    ]
    stats["topics"] = rows
    return stats, missing


def rounded(v):
    if isinstance(v, dict):
        return {k: rounded(z) for k, z in v.items()}
    if isinstance(v, list):
        return [rounded(z) for z in v]
    return round(v, 10) if isinstance(v, float) else v


def products():
    reports = []
    ledger = io.StringIO()
    w = csv.writer(ledger, lineterminator="\n")
    w.writerow(
        [
            "release",
            "topic",
            "uid",
            "keywords_rank",
            "expanded_rank",
            "gap_priority",
            "rank_priority",
            "later_grade",
        ]
    )
    for i in range(1, 5):
        data = json.loads((OUT / f"release-{i}.json").read_text())
        require(i == data["release"], "mismatched release")
        primary, pairs = analyze(data, False)
        control, _ = analyze(data, True)
        reports.extend((rounded(primary), rounded(control)))
        position = {
            (p["topic"], p["uid"]): j for j, p in enumerate(order(pairs, "rank"), 1)
        }
        for j, p in enumerate(order(pairs, "gap"), 1):
            t, uid = p["topic"], p["uid"]
            w.writerow(
                (
                    i,
                    t,
                    uid,
                    p["short"] or "",
                    p["long"] or "",
                    j,
                    position[t, uid],
                    p["late"],
                )
            )
    snapshots = []
    for report in reports:
        source = json.loads((OUT / f"release-{report['release']}.json").read_text())
        rows = []
        for r in source["topics"]:
            pair = (
                r.get("first", r["top"]) if report["strategy"] == "first" else r["top"]
            )
            rows.append([[[u, a, b] for u, _, a, b in arm] for arm in pair])
        snapshots.append(dict(report, ranks=rows))
    return {
        OUT / "queue.csv": ledger.getvalue(),
        OUT / "results.json": json.dumps(reports, indent=2) + "\n",
        ROOT / "docs" / "rounds-data.js": "window.releases = "
        + json.dumps(snapshots, separators=(",", ":"))
        + ";\n",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    for path, text in products().items():
        if args.write:
            path.write_text(text)
        elif path.read_text() != text:
            raise SystemExit(f"unexpected results in {path.name}")
        print("Rebuilt", path.name)


if __name__ == "__main__":
    main()

"""Replay all five rankers on the full BEIR Webis Touché 2020 v2 collection."""

import argparse
import csv
import hashlib
import io
import json
import math
import subprocess
import tempfile
from array import array
from collections import Counter, defaultdict
from heapq import nsmallest
from pathlib import Path
from random import Random
from statistics import fmean
from zipfile import ZipFile

if __package__:
    from . import audit
    from .prepare import tokens
else:
    import audit
    from prepare import tokens

ROOT = Path(__file__).resolve().parents[1]
SHA256 = "1a706ed9c03ecc75cf012495bd8e37b761f7b0350a939910d0f54862e26fc601"
BASE = "webis-touche2020/"
K = 10
ARMS = ("question", "with_description")


def query_pairs(rows):
    """Use the same topic twice. The assessor narrative is never a query field."""
    queries = {}
    for row in rows:
        topic = int(row["_id"])
        short = tokens(row["text"])
        description = tokens(row["metadata"]["description"])
        audit.require(
            topic > 0 and topic not in queries and short and description,
            "invalid topic",
        )
        queries[topic] = short, short + " " + description
    return queries


def reference_inputs(archive, folder, queries):
    # Sorted string IDs give the engine and oracle a common ascending tie order.
    with archive.open(BASE + "corpus.jsonl") as inp:
        names = sorted(json.loads(line)["_id"] for line in inp)
    ids = {name: i for i, name in enumerate(names)}
    audit.require(len(ids) == len(names) and all(ids), "invalid argument IDs")
    lengths = array("I", [0]) * len(ids)
    # The oracle stores only lists addressed by a query. Every term contributes
    # to document length. The native index gets every token, including rare ones.
    lists = {
        t: (array("I"), array("I")) for query in queries.values() for t in query.split()
    }
    with archive.open(BASE + "corpus.jsonl") as inp, (folder / "docs").open("w") as out:
        for line in inp:
            row = json.loads(line)
            index = ids[row["_id"]]
            text = tokens(row["title"] + " " + row["text"])
            print(index, text, sep="\t", file=out)
            words = text.split()
            lengths[index] = len(words)
            for term, frequency in Counter(w for w in words if w in lists).items():
                docs, counts = lists[term]
                docs.append(index)
                counts.append(frequency)
    return names, lengths, lists


def oracle(queries, lengths, lists):
    """Full accumulation without access to C++ impact values or thresholds."""
    size = len(lengths)
    mean = sum(lengths) / size
    for docs, counts in lists.values():
        df = len(docs)
        idf = math.log1p((size - df + 0.5) / (df + 0.5))
        for pos, (doc, tf) in enumerate(zip(docs, counts)):
            norm = 1.2 * (0.25 + 0.75 * lengths[doc] / mean)
            counts[pos] = math.floor(1e6 * idf * tf * 2.2 / (tf + norm) + 0.5)
    reference = {}
    for key, text in queries.items():
        scores = [0] * size
        additions = 0
        for word in sorted(set(text.split())):
            for doc, impact in zip(*lists[word]):
                if impact:
                    scores[doc] += impact
                    additions += 1
        top = nsmallest(K, ((-s, d) for d, s in enumerate(scores) if s))
        reference[key] = [(d, -s) for s, d in top], size - scores.count(0), additions
    return reference


def retrieve(archive, folder, engine):
    pairs = query_pairs(
        map(json.loads, archive.read(BASE + "queries.jsonl").splitlines())
    )
    audit.require(len(pairs) == 49, "unexpected topic count")
    queries = {2 * q + i: pair[i] for q, pair in pairs.items() for i in range(2)}
    names, lengths, lists = reference_inputs(archive, folder, queries)
    print("Documents", len(names), "tokens", sum(lengths), flush=True)
    reference = oracle(queries, lengths, lists)
    del lists
    with (folder / "queries").open("w") as out:
        for key, text in sorted(queries.items()):
            print(key, text, sep="\t", file=out)
    print("Independent exhaustive rankings ready", flush=True)
    subprocess.run(
        [
            str(engine.resolve()),
            "--docs",
            folder / "docs",
            "--queries",
            folder / "queries",
            "--k",
            str(K),
            "--rankings",
            folder / "ranks",
            "--work",
            folder / "work",
            "--storage",
            folder / "storage",
        ],
        check=True,
    )
    work = audit.validate_outputs(
        audit.read_tsv(folder / "ranks"),
        audit.read_tsv(folder / "work"),
        K,
        reference,
        queries,
    )
    (storage,) = audit.read_tsv(folder / "storage")
    layout = {k: int(v) for k, v in storage.items()}
    audit.require(
        layout["blocks"] == (len(names) + 63) // 64
        and layout["dense_slots"]
        == (layout["terms"] - layout["sparse_terms"]) * layout["blocks"]
        and layout["payload_bytes"]
        == 8 * layout["dense_slots"] + 16 * layout["sparse_pairs"]
        and layout["dense_bytes"] == 8 * layout["terms"] * layout["blocks"],
        "unexpected bound layout on a 64-bit host",
    )
    # Only after all scores and orderings are fixed do we read the labels.
    ids = set(names)
    grades = defaultdict(dict)
    source = io.StringIO(archive.read(BASE + "qrels/test.tsv").decode("utf-8"))
    for r in csv.DictReader(source, delimiter="\t"):
        q, d, g = int(r["query-id"]), r["corpus-id"], int(r["score"])
        audit.require(
            q in pairs and d in ids and g in (0, 1, 2) and d not in grades[q],
            "invalid judgment",
        )
        grades[q][d] = g
    audit.require(
        set(grades) == set(pairs) and all(any(s.values()) for s in grades.values()),
        "unjudged or all-negative topic",
    )
    rows = []
    for q in sorted(pairs):
        for i, arm in enumerate(ARMS):
            key = 2 * q + i
            for rank, (doc, score) in enumerate(reference[key][0], 1):
                rows.append(
                    {
                        "topic": q,
                        "arm": arm,
                        "rank": rank,
                        "id": names[doc],
                        "score": score,
                        "grade": grades[q].get(names[doc], ""),
                    }
                )
    costs = {
        arm: {
            method: sum(work[2 * q + i, method]["posting_scores_added"] for q in pairs)
            for method in audit.METHODS
        }
        for i, arm in enumerate(ARMS)
    }
    return (
        rows,
        {
            "documents": len(names),
            "tokens": sum(lengths),
            "storage": layout,
            "exact_lists": len(work),
            "added": costs,
        },
        grades,
    )


def topic_bounds(before, after, grades, counts, documents, *, cutoff=K):
    """Sharp min/max of delta nDCG. Both lists use the SAME completed qrels."""
    coef = defaultdict(float)
    for sign, order in ((-1, before), (1, after)):
        for rank, doc in enumerate(order[:cutoff], start=2):
            coef[doc] += sign / math.log2(rank)
    fixed = math.fsum(w * (2 ** grades[d] - 1) for d, w in coef.items() if d in grades)
    missing = sorted(w for d, w in coef.items() if d not in grades)
    n = len(missing)
    outside = documents - sum(counts) - n
    audit.require(outside >= 0, "negative unseen population")
    audit.require(counts[1] + counts[2] > 0, "missing positive grade")
    prefix = [0.0]
    for rank in range(2, cutoff + 2):
        prefix.append(prefix[-1] + 1 / math.log2(rank))

    def ideal(twos, ones):
        return 2 * prefix[min(twos, cutoff)] + prefix[min(twos + ones, cutoff)]

    lo, hi = float("inf"), -float("inf")
    for a in range(n + 1):
        for b in range(n - a + 1):
            # For a fixed grade histogram, sorting the coefficients is exact.
            worst = fixed + 3 * sum(missing[:a]) + sum(missing[a : a + b])
            best = fixed + 3 * sum(missing[n - a :]) + sum(missing[n - a - b : n - a])
            # Unseen documents outside both lists only affect the denominator.
            for extra in (0, outside):
                denominator = ideal(counts[2] + a + extra, counts[1] + b)
                lo, hi = min(lo, worst / denominator), max(hi, best / denominator)
    return lo, hi


def paired_interval(delta, trials=8192):
    rng = Random(20261219)
    sample = sorted(fmean(rng.choices(delta, k=len(delta))) for _ in range(trials))
    return [sample[math.floor(0.025 * trials)], sample[math.ceil(0.975 * trials) - 1]]


def compare(rows, histograms, documents):
    by_topic = defaultdict(lambda: defaultdict(list))
    labels = defaultdict(dict)
    for r in rows:
        q, arm, doc, score = int(r["topic"]), r["arm"], r["id"], int(r["score"])
        audit.require(
            q in histograms and arm in ARMS and doc and score > 0,
            "unknown key or score",
        )
        order = by_topic[q][arm]
        audit.require(
            len(order) + 1 == int(r["rank"]) <= K
            and all(d != doc for _, d in order)
            and (not order or order[-1] < (-score, doc)),
            "rank, order or duplicate",
        )
        order.append((-score, doc))
        label = None if r["grade"] == "" else int(r["grade"])
        audit.require(
            label in (0, 1, 2, None) and labels[q].setdefault(doc, label) == label,
            "contradictory grades",
        )
    audit.require(set(by_topic) == set(histograms), "incomplete topic set")
    details = []
    for q in sorted(by_topic):
        counts = histograms[q]
        known = {d: g for d, g in labels[q].items() if g is not None}
        seen = Counter(known.values())
        audit.require(
            len(counts) == 3
            and all(seen[i] <= counts[i] for i in range(3))
            and counts[1] + counts[2] > 0,
            "invalid grade counts",
        )
        audit.require(all(len(by_topic[q][a]) == K for a in ARMS), "missing top ten")
        orders = [[d for _, d in by_topic[q][a]] for a in ARMS]
        low, high = topic_bounds(*orders, known, counts, documents)
        detail = {
            "topic": q,
            "grade0": counts[0],
            "grade1": counts[1],
            "grade2": counts[2],
        }
        best = [2] * counts[2] + [1] * counts[1]
        for arm, order in zip(ARMS, orders):
            values = [known.get(doc, 0) for doc in order]
            detail[arm + "_judged"] = sum(d in known for d in order)
            detail[arm + "_recall"] = sum(x > 0 for x in values) / len(best)
            for metric, weights in [("ndcg", (0, 1, 3)), ("linear", (0, 1, 2))]:

                def gain(scores, weights=weights):
                    return math.fsum(
                        weights[x] / math.log2(i) for i, x in enumerate(scores[:K], 2)
                    )

                detail[arm + "_" + metric] = gain(values) / gain(best)
        delta = detail["with_description_ndcg"] - detail["question_ndcg"]
        audit.require(
            low - 1e-12 <= delta <= high + 1e-12, "observed delta outside bounds"
        )
        detail.update(
            overlap=len(set(orders[0]) & set(orders[1])), delta=delta, lo=low, hi=high
        )
        details.append(detail)

    def mean(field):
        return fmean(r[field] for r in details)

    deltas = [r["delta"] for r in details]
    summary = {
        "topics": len(details),
        "grades": [sum(c[i] for c in histograms.values()) for i in range(3)],
        "cutoff": K,
        "mean_overlap": mean("overlap"),
        "delta": mean("delta"),
        "paired_interval": paired_interval(deltas),
        "wins": sum(d > 1e-12 for d in deltas),
        "losses": sum(d < -1e-12 for d in deltas),
        "completion_range": [mean("lo"), mean("hi")],
        "wins_under_all_completions": sum(r["lo"] > 1e-12 for r in details),
        "losses_under_all_completions": sum(r["hi"] < -1e-12 for r in details),
    }
    for arm in ARMS:
        summary[arm] = {
            "ndcg": mean(arm + "_ndcg"),
            "linear": mean(arm + "_linear"),
            "recall": mean(arm + "_recall"),
            "judged": sum(r[arm + "_judged"] for r in details),
        }
    return details, summary


def rounded(x):
    if isinstance(x, float):
        return round(x, 9) or 0.0
    if isinstance(x, list):
        return [rounded(v) for v in x]
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    return x


def render(rows, run, counts):
    details, summary = compare(rows, counts, run["documents"])
    return {
        "top.csv": audit.csv_text(rows),
        "topics.csv": audit.csv_text([rounded(item) for item in details]),
        "summary.json": json.dumps(
            {"archive_sha256": SHA256, "run": run, "quality": rounded(summary)},
            indent=2,
        )
        + "\n",
    }


def offline(files):
    """Recompute metrics from the released ranks and judgment counts."""
    rows = list(csv.DictReader(io.StringIO(files["top.csv"])))
    summary = json.loads(files["summary.json"])
    counts = {
        int(row["topic"]): tuple(int(row[f"grade{i}"]) for i in range(3))
        for row in csv.DictReader(io.StringIO(files["topics.csv"]))
    }
    audit.require(
        len(counts) == 49
        and len(rows) == 980
        and sum(sum(c) for c in counts.values()) == 2214,
        "incomplete snapshot",
    )
    audit.require(
        render(rows, summary["run"], counts) == files, "relevance snapshot differs"
    )


def replay(source, engine):
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    audit.require(digest == SHA256, "unexpected Touché archive")
    with ZipFile(source) as z, tempfile.TemporaryDirectory() as tmp:
        rows, run, grades = retrieve(z, Path(tmp), engine)
    counts = {
        q: tuple(Counter(g.values())[i] for i in range(3)) for q, g in grades.items()
    }
    files = render(rows, run, counts)
    offline(files)
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--engine", type=Path, default=ROOT / "build/retrieve")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    output = replay(args.archive, args.engine)
    dest = ROOT / "results/touche"
    if args.write:
        dest.mkdir(exist_ok=True)
    for path, content in output.items():
        if args.write:
            (dest / path).write_bytes(content.encode())
        else:
            audit.require(
                (dest / path).read_bytes() == content.encode(), f"changed {path}"
            )
    print(output["summary.json"])

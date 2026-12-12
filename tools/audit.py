"""Independently score and check ranked output at three cutoffs on BEIR SciFact."""

import argparse
import csv
import gzip
import io
import math
import shutil
import subprocess
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("exhaustive", "dense", "wand", "block_max", "best_first")
CUTOFFS = (1, 10, 100)
COUNTERS = (
    "candidates_scored",
    "posting_scores_added",
    "bound_checks",
    "seek_calls",
    "blocks_checked",
    "blocks_skipped",
)
LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def records(path):
    entries = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        for line in stream:
            identifier, tokens = line.rstrip("\r\n").split("\t", 1)
            i = int(identifier)
            require(
                i >= 0 and i not in entries, f"invalid or duplicate id {identifier}"
            )
            entries[i] = tokens.translate(LOWER).split()
    return entries


class ReferenceIndex:
    """Exhaustive scoring, with no thresholds, pruning or relevance judgments."""

    def __init__(self, documents):
        n = len(documents)
        require(n, "empty document collection")
        length = {d: len(words) for d, words in documents.items()}
        mean = sum(length.values()) / n
        require(mean > 0, "collection has no tokens")
        frequencies = defaultdict(list)
        for d, words in documents.items():
            for term, tf in Counter(words).items():
                frequencies[term].append((d, tf))
        self.postings = {}
        for term, pairs in frequencies.items():
            df = len(pairs)
            idf = math.log1p((n - df + 0.5) / (df + 0.5))
            postings = []
            for doc, tf in pairs:
                norm = 1.2 * (0.25 + 0.75 * length[doc] / mean)
                impact = math.floor(1_000_000 * idf * tf * 2.2 / (tf + norm) + 0.5)
                if impact > 0:
                    postings.append((doc, impact))
            self.postings[term] = postings

    def search(self, tokens):
        candidates = Counter()
        score_adds = 0
        for term in set(tokens):
            for doc, impact in self.postings.get(term, ()):
                candidates[doc] += impact
                score_adds += 1
        top = sorted(candidates.items(), key=lambda pair: (-pair[1], pair[0]))
        return top[: max(CUTOFFS)], len(candidates), score_adds


def read_tsv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def judgments(path, queries, docs):
    grades = defaultdict(dict)
    for row in read_tsv(path):
        q, d, r = (int(row[f]) for f in ("query_id", "doc_id", "relevance"))
        require(q in queries and d in docs and r >= 0, "qrel outside collection")
        require(d not in grades[q], "duplicate qrel pair")
        grades[q][d] = r
    require(
        grades.keys() == queries.keys()
        and all(any(g.values()) for g in grades.values()),
        "missing judged queries or positive labels",
    )
    return grades


def metrics(docs, grades, cutoff):
    positives = sum(r > 0 for r in grades.values())
    require(positives > 0, "recall needs at least one positive judgement")
    gains = [grades.get(d, 0) for d in docs[:cutoff]]
    found = sum(r > 0 for r in gains)

    def dcg(rels):
        return sum((2**value - 1) / math.log2(i + 2) for i, value in enumerate(rels))

    return (
        positives,
        found,
        found / positives,
        dcg(gains) / dcg(sorted(grades.values(), reverse=True)[:cutoff]),
    )


def validate_outputs(rank_rows, work_rows, k, reference, query_ids):
    """Require full ranked equality, a complete work ledger and accurate exhaustive counts."""
    rankings = defaultdict(dict)
    for row in rank_rows:
        q, method = int(row["query_id"]), row["method"]
        rank = int(row["rank"])
        require(
            q in query_ids
            and method in METHODS
            and int(row["k"]) == k
            and 1 <= rank <= k,
            "invalid ranking key",
        )
        positions = rankings[q, method]
        require(rank not in positions, "duplicate ranking position")
        positions[rank] = (int(row["doc_id"]), int(row["score"]))
    work = {}
    for row in work_rows:
        q, method = int(row["query_id"]), row["method"]
        require(
            q in query_ids
            and method in METHODS
            and int(row["k"]) == k
            and (q, method) not in work,
            "invalid or duplicate work key",
        )
        full, candidate_count, adds = reference[q]
        top = full[:k]
        require(int(row["returned"]) == len(top), "incorrect number returned")
        require(
            rankings[q, method] == dict(enumerate(top, start=1)),
            f"ranking or score mismatch q={q} k={k} method={method}",
        )
        counts = {key: int(row[key]) for key in COUNTERS}
        candidates, scored = counts["candidates_scored"], counts["posting_scores_added"]
        require(all(x >= 0 for x in counts.values()), "negative work")
        require(
            len(top) <= candidates <= candidate_count and candidates <= scored <= adds,
            "invalid work denominator",
        )
        if method in {"exhaustive", "dense"}:
            require(
                candidates == candidate_count and scored == adds,
                "exhaustive work mismatch",
            )
            require(
                not any(counts[x] for x in COUNTERS[2:]),
                "unexpected exhaustive overhead",
            )
        if method not in {"block_max", "best_first"}:
            require(
                counts["blocks_checked"] == counts["blocks_skipped"] == 0,
                "unexpected block counts",
            )
        require(
            counts["blocks_skipped"] <= counts["blocks_checked"],
            "impossible block pruning",
        )
        work[q, method] = counts
    require(len(work) == len(query_ids) * len(METHODS), "missing work rows")
    return work


def csv_text(rows, delimiter=",", fields=None):
    out = io.StringIO()
    writer = csv.DictWriter(
        out,
        fieldnames=fields or tuple(rows[0]),
        delimiter=delimiter,
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def product(data, engine):
    corpus = records(data / "docs.tsv.gz")
    queries = records(data / "queries.tsv.gz")
    require(queries, "query set is empty")
    index = ReferenceIndex(corpus)
    # The relevance file is read after the oracle has fixed every score and ranking.
    reference = {q: index.search(words) for q, words in queries.items()}
    grade = judgments(data / "qrels.tsv", queries, corpus)
    by_query, summary, ten = [], [], []
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        for name in ("docs.tsv", "queries.tsv"):
            with (
                gzip.open(data / (name + ".gz"), "rb") as inp,
                (tmp / name).open("wb") as outf,
            ):
                shutil.copyfileobj(inp, outf)
        for k in CUTOFFS:
            ranked_path, work_path = tmp / "rank.tsv", tmp / "work.tsv"
            subprocess.run(
                [
                    str(engine.resolve()),
                    "--docs",
                    str(tmp / "docs.tsv"),
                    "--queries",
                    str(tmp / "queries.tsv"),
                    "--k",
                    str(k),
                    "--rankings",
                    str(ranked_path),
                    "--work",
                    str(work_path),
                ],
                check=True,
            )
            work = validate_outputs(
                read_tsv(ranked_path), read_tsv(work_path), k, reference, queries
            )
            for method in METHODS:
                totals = Counter()
                recalls, ndcgs = [], []
                for q in sorted(queries):
                    full, candidate_count, all_adds = reference[q]
                    best = full[:k]
                    if k == 10 and method == "exhaustive":
                        for rank, (doc, score) in enumerate(best, start=1):
                            ten.append(
                                {
                                    "query_id": q,
                                    "rank": rank,
                                    "doc_id": doc,
                                    "score": score,
                                }
                            )
                    n_rel, found, recall, ndcg = metrics(
                        [d for d, _ in best], grade[q], k
                    )
                    counts = work[q, method]
                    saved = all_adds - counts["posting_scores_added"]
                    row = dict(
                        k=k,
                        query_id=q,
                        method=method,
                        unique_terms=len(set(queries[q])),
                        returned=len(best),
                        relevant=n_rel,
                        relevant_retrieved=found,
                        recall=f"{recall:.8f}",
                        ndcg=f"{ndcg:.8f}",
                        ranking_matches_oracle=1,
                        **counts,
                        candidates_saved=candidate_count - counts["candidates_scored"],
                        posting_additions_saved=saved,
                    )
                    by_query.append(row)
                    totals.update(counts)
                    totals["exhaustive_additions"] += all_adds
                    totals["exhaustive_candidates"] += candidate_count
                    totals["queries_with_fewer_posting_additions"] += saved > 0
                    recalls.append(recall)
                    ndcgs.append(ndcg)
                n = len(recalls)
                savings = (
                    1 - totals["posting_scores_added"] / totals["exhaustive_additions"]
                    if totals["exhaustive_additions"]
                    else 0
                )
                summary.append(
                    dict(
                        k=k,
                        method=method,
                        queries=n,
                        identical_rankings=n,
                        macro_recall=f"{math.fsum(recalls) / n:.8f}",
                        macro_ndcg=f"{math.fsum(ndcgs) / n:.8f}",
                        **{key: totals[key] for key in COUNTERS},
                        posting_additions_saved=totals["exhaustive_additions"]
                        - totals["posting_scores_added"],
                        posting_savings_fraction=f"{savings:.8f}",
                        candidates_saved=totals["exhaustive_candidates"]
                        - totals["candidates_scored"],
                        queries_with_fewer_posting_additions=totals[
                            "queries_with_fewer_posting_additions"
                        ],
                        queries_with_equal_posting_additions=n
                        - totals["queries_with_fewer_posting_additions"],
                    )
                )
    return {
        "per-query.csv": csv_text(by_query),
        "summary.csv": csv_text(summary),
        "top10.tsv.gz": csv_text(ten, "\t", ("query_id", "rank", "doc_id", "score")),
    }


def run(data, results, engine, write=False):
    for name, content in product(data, engine).items():
        path = results / name
        expected = content.encode("ascii")
        if write:
            results.mkdir(parents=True, exist_ok=True)
            if name.endswith(".gz"):
                with (
                    path.open("wb") as stream,
                    gzip.GzipFile(
                        filename="", fileobj=stream, mode="wb", mtime=0
                    ) as out,
                ):
                    out.write(expected)
            else:
                path.write_bytes(expected)
        else:
            actual = (
                gzip.decompress(path.read_bytes())
                if name.endswith(".gz")
                else path.read_bytes()
            )
            require(actual == expected, f"published artifact differs: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results")
    parser.add_argument("--engine", type=Path, default=ROOT / "build/retrieve")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    run(args.data_dir, args.results_dir, args.engine, args.write)
    print(
        "Verified all five methods against the integer-score oracle at k=1, 10 and 100."
    )


if __name__ == "__main__":
    main()

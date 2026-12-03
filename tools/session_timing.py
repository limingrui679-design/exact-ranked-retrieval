"""Compare separate CLI processes with one interactive session on fixed queries."""

import argparse
import csv
import gzip
import json
import platform
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "build/session-timing.json")
    args = parser.parse_args()
    with gzip.open(ROOT / "data/queries.tsv.gz", "rt", encoding="utf-8") as f:
        rows = [line.rstrip("\n").split("\t", 1) for line in f]
    # Select evenly spaced file positions before observing their timings or relevance scores.
    sample = rows[::25]
    expected = {qid: [] for qid, _ in sample}
    with gzip.open(ROOT / "results/top10.tsv.gz", "rt", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            if row["query_id"] in expected:
                expected[row["query_id"]].append(
                    (int(row["doc_id"]), int(row["score"]))
                )
    command = [
        sys.executable,
        str(ROOT / "tools/search.py"),
        "--jsonl",
        "--limit",
        "10",
    ]
    query_input = "".join(query + "\n" for _, query in sample)
    trial_results = []
    for trial in range(4):
        order = ["one_process_per_query", "one_shared_process"]
        if trial % 2:
            order.reverse()
        for mode in order:
            start = perf_counter()
            if mode == "one_shared_process":
                text = subprocess.check_output(command, input=query_input, text=True)
            else:
                text = "".join(
                    subprocess.check_output([*command, query], text=True)
                    for _, query in sample
                )
            elapsed = perf_counter() - start
            outputs = [json.loads(line) for line in text.splitlines()]
            if len(outputs) != len(sample):
                raise ValueError("Missing query result")
            for (qid, query), answer in zip(sample, outputs, strict=True):
                observed = [(hit["doc_id"], hit["score"]) for hit in answer["hits"]]
                if answer["query"] != query or observed != expected[qid]:
                    raise ValueError(f"Ranking differs for {qid}")
            trial_results.append(
                {"trial": trial + 1, "mode": mode, "seconds": round(elapsed, 6)}
            )
    medians = {
        mode: statistics.median(
            [r["seconds"] for r in trial_results if r["mode"] == mode]
        )
        for mode in order
    }
    report = {
        "system": platform.system(),
        "architecture": platform.machine(),
        "query_ids": [int(qid) for qid, _ in sample],
        "limit": 10,
        "method": "dense",
        "trials": trial_results,
        "median_seconds_per_workload": medians,
        "all_ranked_ids_and_integer_scores_match_oracle": True,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(medians)


if __name__ == "__main__":
    main()

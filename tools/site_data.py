"""Build the web explorer directly from the verified rankings and measured timings."""

import argparse
import csv
import gzip
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def pairs(name):
    with gzip.open(ROOT / f"data/{name}.tsv.gz", "rt", encoding="utf8") as stream:
        return dict(line.rstrip("\n").split("\t", 1) for line in stream)


def payload():
    titles, queries = pairs("titles"), pairs("queries")
    with (ROOT / "data/qrels.tsv").open() as stream:
        judged = {
            (r["query_id"], r["doc_id"])
            for r in csv.DictReader(stream, delimiter="\t")
            if int(r["relevance"]) > 0
        }
    hits = defaultdict(list)
    with gzip.open(ROOT / "results/top10.tsv.gz", "rt") as stream:
        for r in csv.DictReader(stream, delimiter="\t"):
            q, doc = r["query_id"], r["doc_id"]
            hits[q].append([doc, int(r["score"]), (q, doc) in judged])
    docs = {doc: titles[doc] for rows in hits.values() for doc, _, _ in rows}
    with (ROOT / "results/summary.csv").open() as stream:
        summary = list(csv.DictReader(stream))
    timings = json.loads((ROOT / "results/latency.json").read_text())
    return {
        "summary": summary,
        "timing": timings,
        "docs": docs,
        "claims": [
            {"id": q, "text": text, "hits": hits[q]} for q, text in queries.items()
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    data = json.dumps(payload(), ensure_ascii=False, separators=(",", ":")) + "\n"
    dest = ROOT / "docs/evidence.json"
    if parser.parse_args().check:
        if dest.read_text() != data:
            raise SystemExit("Explorer data differ from the verified benchmark.")
    else:
        dest.write_text(data)

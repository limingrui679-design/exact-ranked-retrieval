"""Search SciFact titles and abstracts using one exact in-memory index."""

import argparse
import gzip
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from prepare import tokens

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("dense", "wand", "block_max", "exhaustive", "best_first")


def queries(words, interactive):
    if words:
        yield " ".join(words)
        return
    if interactive:
        print("Enter one query per line. Use Ctrl-D to finish.", file=sys.stderr)
    while True:
        if interactive:
            print("query> ", end="", file=sys.stderr, flush=True)
        line = sys.stdin.readline()
        if not line:
            return
        yield line.rstrip("\r\n")


def search(process, query, titles):
    process.stdin.write(tokens(query) + "\n")
    process.stdin.flush()
    hits = []
    for line in process.stdout:
        if line == "\n":
            return hits
        doc_id, score = map(int, line.rstrip("\n").split("\t"))
        hits.append({"doc_id": doc_id, "score": score, "title": titles[doc_id]})
    raise RuntimeError("The search engine stopped before sending a complete result")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "query", nargs="*", help="query words; omit to read one query per line"
    )
    parser.add_argument("--limit", "-k", type=int, default=5)
    parser.add_argument("--engine", type=Path, default=ROOT / "build/retrieve")
    parser.add_argument("--method", choices=METHODS, default="dense")
    parser.add_argument(
        "--jsonl",
        action="store_true",
        help="one JSON result per query; scores are integer millionths",
    )
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    if args.query and not tokens(" ".join(args.query)):
        parser.error("The query needs at least one ASCII letter or digit.")
    if not args.engine.is_file():
        parser.error("Build the engine first with 'make build/retrieve'.")
    with gzip.open(ROOT / "data/titles.tsv.gz", "rt", encoding="utf-8") as fp:
        titles = {
            int(doc_id): title
            for doc_id, title in (line.rstrip("\n").split("\t", 1) for line in fp)
        }
    with tempfile.TemporaryDirectory() as tmp:
        docs = Path(tmp) / "docs.tsv"
        with gzip.open(ROOT / "data/docs.tsv.gz", "rb") as src, docs.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        with subprocess.Popen(
            [
                args.engine.resolve(),
                "--docs",
                docs,
                "--serve",
                args.method,
                "--k",
                str(args.limit),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        ) as process:
            for query in queries(args.query, sys.stdin.isatty() and not args.jsonl):
                hits = search(process, query, titles)
                if args.jsonl:
                    print(
                        json.dumps({"query": query, "hits": hits}, ensure_ascii=False),
                        flush=True,
                    )
                else:
                    if not args.query:
                        print(query)
                    if not hits:
                        print("No matching papers in this corpus.")
                    for rank, row in enumerate(hits, start=1):
                        print(
                            f"{rank:>2}. {row['title']}  [paper {row['doc_id']}, score {row['score'] / 1e6:.4f}]"
                        )
                    sys.stdout.flush()
            process.stdin.close()
            if process.wait():
                raise SystemExit("The search engine failed")


if __name__ == "__main__":
    main()

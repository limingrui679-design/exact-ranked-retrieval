"""Look up scientific paper titles with the compiled exact BM25 engine."""

import argparse
import csv
import gzip
import shutil
import subprocess
import tempfile
from pathlib import Path

from prepare import tokens

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "query", nargs="+", help="search words or a quoted query string"
    )
    parser.add_argument("--limit", "-k", type=int, default=5)
    parser.add_argument("--engine", type=Path, default=ROOT / "build/retrieve")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    if not args.engine.is_file():
        parser.error("Build the engine first with 'make build/retrieve'.")
    normalized_query = tokens(" ".join(args.query))
    if not normalized_query:
        parser.error("The query needs at least one ASCII letter or digit.")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        with (
            gzip.open(ROOT / "data/docs.tsv.gz", "rb") as src,
            (work / "docs.tsv").open("wb") as dst,
        ):
            shutil.copyfileobj(src, dst)
        (work / "query.tsv").write_text(
            "1\t" + normalized_query + "\n", encoding="utf-8"
        )
        subprocess.run(
            [
                args.engine.resolve(),
                "--docs",
                work / "docs.tsv",
                "--queries",
                work / "query.tsv",
                "--k",
                str(args.limit),
                "--rankings",
                work / "ranks.tsv",
                "--work",
                work / "work.tsv",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        with (work / "ranks.tsv").open() as fp:
            hits = [
                row
                for row in csv.DictReader(fp, delimiter="\t")
                if row["method"] == "wand"
            ]
    if not hits:
        print("No matching papers in this corpus.")
        return
    with gzip.open(ROOT / "data/titles.tsv.gz", "rt", encoding="utf-8") as fp:
        titles = dict(line.rstrip("\n").split("\t", 1) for line in fp)
    for row in hits:
        print(
            f"{row['rank']:>2}. {titles[row['doc_id']]}  [paper {row['doc_id']}, score {int(row['score']) / 1e6:.4f}]"
        )


if __name__ == "__main__":
    main()

"""Apply the unchanged SciFact rankers and independent scorer to the BEIR NFCorpus test split."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

import audit
from prepare import tokens

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "efe5be03f8c5b86a5870102d0599d227c8c6e2484328e68c6522560385671b0b"


def integer_ids(rows, prefix):
    mapped = {}
    for row in rows:
        key = row["_id"]
        label = key.removeprefix(prefix)
        if not key.startswith(prefix) or not label.isdigit() or int(label) in mapped:
            raise ValueError(f"Unexpected source ID {key}")
        mapped[int(label)] = row
    return mapped


def evaluate(archive, engine):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE:
        raise ValueError(
            "NFCorpus archive checksum differs from the registered release"
        )
    with ZipFile(archive) as z:
        docs = integer_ids(
            map(json.loads, z.read("nfcorpus/corpus.jsonl").splitlines()), "MED-"
        )
        queries = integer_ids(
            map(json.loads, z.read("nfcorpus/queries.jsonl").splitlines()), "PLAIN-"
        )
        qrels = list(
            csv.DictReader(
                io.StringIO(z.read("nfcorpus/qrels/test.tsv").decode()), delimiter="\t"
            )
        )
    judged = set()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        with (path / "qrels.tsv").open("w") as out:
            print("query_id\tdoc_id\trelevance", file=out)
            for row in qrels:
                q = int(row["query-id"].removeprefix("PLAIN-"))
                d = int(row["corpus-id"].removeprefix("MED-"))
                if q not in queries or d not in docs:
                    raise ValueError("qrel identifier missing")
                judged.add(q)
                print(q, d, int(row["score"]), sep="\t", file=out)
        for name, collection in [
            ("docs", docs),
            ("queries", {i: queries[i] for i in judged}),
        ]:
            with gzip.open(path / (name + ".tsv.gz"), "wt") as out:
                for i, r in sorted(collection.items()):
                    txt = tokens((r.get("title", "") + " " + r["text"]).strip())
                    print(i, txt, sep="\t", file=out)
        outputs = audit.product(path, engine)
    return outputs["summary.csv"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--engine", type=Path, default=ROOT / "build/retrieve")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    output = evaluate(args.archive, args.engine)
    dest = ROOT / "results/nfcorpus.csv"
    corpora = {}
    for name, n_docs, content in [
        ("NFCorpus", 3633, output),
        ("SciFact", 5183, (ROOT / "results/summary.csv").read_text()),
    ]:
        grouped = {}
        for row in csv.DictReader(io.StringIO(content)):
            point = grouped.setdefault(
                row["k"],
                {
                    "queries": int(row["queries"]),
                    "documents": n_docs,
                    "ndcg": float(row["macro_ndcg"]),
                },
            )
            point[row["method"]] = int(row["posting_scores_added"])
        corpora[name] = grouped
    demo = ROOT / "docs/corpus-comparison.json"
    bundle = json.dumps(corpora, indent=2) + "\n"
    if args.write:
        dest.write_bytes(output.encode())
        demo.write_text(bundle)
    elif demo.read_text() != bundle:
        raise SystemExit("Interactive corpus results differ")
    elif dest.read_bytes() != output.encode():
        raise SystemExit("NFCorpus summary differs")

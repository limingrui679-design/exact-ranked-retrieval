"""Apply the unchanged SciFact rankers and independent scorer to the BEIR NFCorpus test split."""

import argparse
import csv
import gzip
import io
import json
import tempfile
from pathlib import Path

if __package__:
    from . import audit, nfcorpus_source
    from .prepare import tokens
else:
    import audit
    import nfcorpus_source
    from prepare import tokens

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = nfcorpus_source.ARCHIVE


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
    return evaluate_members(nfcorpus_source.extract(archive.read_bytes()), engine)


def evaluate_members(files, engine):
    docs = integer_ids(map(json.loads, files["corpus.jsonl"].splitlines()), "MED-")
    queries = integer_ids(
        map(json.loads, files["queries.jsonl"].splitlines()), "PLAIN-"
    )
    qrels = list(
        csv.DictReader(io.StringIO(files["qrels/test.tsv"].decode()), delimiter="\t")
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
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("archive", type=Path, nargs="?")
    source.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch the UKP archive with a pinned BEIR fallback",
    )
    source.add_argument(
        "--mirror", action="store_true", help="Check the pinned BEIR files directly"
    )
    parser.add_argument("--engine", type=Path, default=ROOT / "build/retrieve")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.archive:
        output = evaluate(args.archive, args.engine)
    else:
        files = nfcorpus_source.mirror() if args.mirror else nfcorpus_source.fetch()
        output = evaluate_members(files, args.engine)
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

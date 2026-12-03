"""Reproduce the BEIR SciFact test retrieval files with the Python standard library."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import urllib.request
from collections import Counter
from http.client import IncompleteRead
from pathlib import Path
from zipfile import ZipFile

DATA = Path(__file__).resolve().parents[1] / "data"
CACHE = Path.home() / ".cache/portfolio-benchmarks/exact-ranked-retrieval/scifact.zip"
URL = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip"
ZIP_SHA = "536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165"
ZIP_MD5 = "5f7d1de60b170fc8027bb7898e2efca1"
TOKEN = re.compile(r"[a-z0-9]+")
TITLES = {
    "docs": "corpus.jsonl",
    "queries": "queries.jsonl",
    "judgments": "qrels/test.tsv",
}
FILES = ("docs.tsv.gz", "queries.tsv.gz", "qrels.tsv", "titles.tsv.gz")
QRELS_HEADER = "query_id\tdoc_id\trelevance\n"


def sha(content):
    return hashlib.sha256(content).hexdigest()


def download(url, stage):
    # libcurl negotiates the transfer and follows redirects; the caller checks the complete digest.
    if client := shutil.which("curl"):
        subprocess.run(
            [
                client,
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--connect-timeout",
                "15",
                "--output",
                str(stage),
                url,
            ],
            check=True,
        )
        return
    request = urllib.request.Request(
        url, headers={"User-Agent": "public-benchmark-data/1"}
    )
    with (
        urllib.request.urlopen(request, timeout=120) as source,
        stage.open("wb") as out,
    ):
        shutil.copyfileobj(source, out)


def obtain(path):
    if path.exists():
        if sha(path.read_bytes()) == ZIP_SHA:
            return
        if path != CACHE:
            raise ValueError("Supplied path contains a different archive")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        stage = Path(fp.name)
    try:
        for attempt in range(2):
            try:
                download(URL, stage)
                if sha(stage.read_bytes()) != ZIP_SHA:
                    raise ValueError("Official archive checksum mismatch")
                stage.replace(path)
                return
            except (OSError, IncompleteRead, ValueError, subprocess.CalledProcessError):
                if attempt:
                    raise
    finally:
        stage.unlink(missing_ok=True)


def tokens(text):
    return " ".join(TOKEN.findall(text.lower()))


def numeric(value):
    if not re.fullmatch(r"[0-9]+", str(value)):
        raise ValueError(f"Invalid numerical ID or score {value!r}")
    return int(value)


def load_terms(content, fields):
    terms = {}
    for line in content.splitlines():
        row = json.loads(line)
        i = numeric(row["_id"])
        if i in terms:
            raise ValueError(f"Duplicate ID {i}")
        normalized = tokens(" ".join(row[k] for k in fields))
        if not normalized:
            raise ValueError(f"No terms for ID {i}")
        terms[i] = normalized
    return terms


def load_judgments(content, columns):
    reader = csv.DictReader(io.StringIO(content.decode("ascii")), delimiter="\t")
    if reader.fieldnames != list(columns):
        raise ValueError(f"Unexpected judgment schema {reader.fieldnames}")
    relevance = {}
    for row in reader:
        key = numeric(row[columns[0]]), numeric(row[columns[1]])
        if key in relevance or set(row) != set(columns):
            raise ValueError("Duplicate judgment or incorrect field count")
        relevance[key] = numeric(row[columns[2]])
    return relevance


def title_table(content):
    titles = {}
    for row in map(json.loads, content.splitlines()):
        titles[numeric(row["_id"])] = re.sub(r"[\t\r\n]+", " ", row["title"])
    return "".join(f"{i}\t{titles[i]}\n" for i in sorted(titles)).encode("utf-8")


def term_table(rows):
    return "".join(f"{i}\t{rows[i]}\n" for i in sorted(rows)).encode("ascii")


def reconstruct(path):
    raw = path.read_bytes()
    if sha(raw) != ZIP_SHA:
        raise ValueError("Source archive checksum mismatch")
    with ZipFile(io.BytesIO(raw)) as zipped:
        members = {k: zipped.read("scifact/" + name) for k, name in TITLES.items()}
    docs = load_terms(members["docs"], ("title", "text"))
    all_queries = load_terms(members["queries"], ("text",))
    relevance = load_judgments(members["judgments"], ("query-id", "corpus-id", "score"))
    if any(q not in all_queries or d not in docs for q, d in relevance):
        raise ValueError("Judgment refers to a missing query or document")
    queries = {q: all_queries[q] for q, _ in relevance}
    qr = QRELS_HEADER + "".join(
        f"{q}\t{d}\t{relevance[q, d]}\n" for q, d in sorted(relevance)
    )
    files = dict(
        zip(
            FILES,
            (
                term_table(docs),
                term_table(queries),
                qr.encode("ascii"),
                title_table(members["docs"]),
            ),
        )
    )
    manifest = {
        "dataset": "SciFact, BEIR test split",
        "source_url": URL,
        "archive_sha256": ZIP_SHA,
        "upstream_md5": ZIP_MD5,
        "source_sha256": {
            f"scifact/{TITLES[k]}": sha(content) for k, content in members.items()
        },
        "release_sha256_uncompressed": {k: sha(v) for k, v in files.items()},
        "upstream_queries_including_other_splits": len(all_queries),
        "selection": "Exactly the unique queries in scifact/qrels/test.tsv; entire corpus.",
        "tokenizer": "Lowercase text, extract [a-z0-9]+, preserve occurrences and order.",
        "licenses": {
            "abstracts": "ODC-By 1.0",
            "claims_and_evidence_annotations": "CC BY 4.0",
        },
        "statistics": compute_stats(docs, queries, relevance),
    }
    return files, manifest


def compute_stats(docs, queries, relevance):
    vocabulary = set()
    lengths = []
    for doc in docs.values():
        words = doc.split()
        lengths.append(len(words))
        vocabulary.update(words)
    return {
        "documents": len(docs),
        "queries": len(queries),
        "judgments": len(relevance),
        "document_tokens": sum(lengths),
        "document_vocabulary": len(vocabulary),
        "shortest_document_tokens": min(lengths),
        "longest_document_tokens": max(lengths),
        "query_tokens": sum(len(q.split()) for q in queries.values()),
        "distinct_relevant_documents": len({d for _, d in relevance}),
        "relevance_grades": {
            str(x): n for x, n in sorted(Counter(relevance.values()).items())
        },
    }


def parse_terms(content):
    rows = {}
    previous = -1
    for line in content.decode("ascii").splitlines():
        raw_id, terms = line.split("\t")
        i = numeric(raw_id)
        if i <= previous or not terms or tokens(terms) != terms:
            raise ValueError(
                "Invalid term table order, duplicate ID, or unnormalised text"
            )
        rows[i] = terms
        previous = i
    return rows


def verify(where):
    manifest = json.loads((where / "source.json").read_text())
    files = {}
    for name in FILES:
        path = where / name
        files[name] = (
            gzip.decompress(path.read_bytes())
            if name.endswith(".gz")
            else path.read_bytes()
        )
    if (
        manifest["archive_sha256"] != ZIP_SHA
        or {k: sha(v) for k, v in files.items()}
        != manifest["release_sha256_uncompressed"]
    ):
        raise ValueError("Published checksums do not match")
    docs, queries = [parse_terms(files[name]) for name in FILES[:2]]
    title_lines = [
        line.split("\t")
        for line in files["titles.tsv.gz"].decode("utf-8").split("\n")[:-1]
    ]
    if [numeric(row[0]) for row in title_lines] != list(docs) or any(
        len(row) != 2 or not row[1].strip() for row in title_lines
    ):
        raise ValueError("Title metadata do not cover all document IDs")
    judgments = load_judgments(files[FILES[2]], ("query_id", "doc_id", "relevance"))
    if (len(docs), len(queries), len(judgments)) != (5183, 300, 339):
        raise ValueError("Unexpected corpus, test query, or relevance counts")
    if (
        set(queries) != {q for q, _ in judgments}
        or any(d not in docs for _, d in judgments)
        or list(judgments) != sorted(judgments)
        or set(judgments.values()) != {1}
    ):
        raise ValueError("Judgments do not match the pinned test split")
    if compute_stats(docs, queries, judgments) != manifest["statistics"]:
        raise ValueError("Computed release statistics disagree with manifest")
    return files, manifest


def write(where, files, manifest):
    where.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=where) as staging:
        folder = Path(staging)
        for k, content in files.items():
            path = folder / k
            if k.endswith(".gz"):
                with (
                    path.open("wb") as out,
                    gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as fp,
                ):
                    fp.write(content)
            else:
                path.write_bytes(content)
        (folder / "source.json").write_text(
            json.dumps(manifest, sort_keys=True, indent=2) + "\n"
        )
        verify(folder)
        for name in (*FILES, "source.json"):
            (folder / name).replace(where / name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--raw", type=Path, help="existing official ZIP or alternate download cache"
    )
    p.add_argument(
        "--fetch",
        action="store_true",
        help="fetch and compare against the original BEIR distribution",
    )
    p.add_argument(
        "--write",
        action="store_true",
        help="regenerate the four data files and manifest",
    )
    p.add_argument("--data-dir", type=Path, default=DATA)
    args = p.parse_args()
    if args.write and not (args.fetch or args.raw):
        p.error("--write requires --fetch or --raw")
    if args.fetch or args.raw:
        path = args.raw or CACHE
        if args.fetch:
            obtain(path)
        files, manifest = reconstruct(path)
        if args.write:
            write(args.data_dir, files, manifest)
        if verify(args.data_dir) != (files, manifest):
            raise ValueError("Raw reconstruction differs from published data")
    else:
        _, manifest = verify(args.data_dir)
    stats = manifest["statistics"]
    print(
        f"Verified {stats['documents']:,} documents, {stats['queries']} test queries and {stats['judgments']} relevance judgments."
    )


if __name__ == "__main__":
    main()

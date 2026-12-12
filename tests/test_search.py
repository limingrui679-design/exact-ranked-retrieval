"""Exercise the public client and the native line-delimited input protocol."""

import csv
import gzip
import json
import subprocess
import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIENT = [sys.executable, str(ROOT / "tools/search.py")]
ENGINE = ROOT / "build/retrieve"


class PublicClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(
            ["make", "build/retrieve"], cwd=ROOT, check=True, stdout=subprocess.DEVNULL
        )

    def test_stream_all_judged_queries_matches_independent_oracle(self):
        with gzip.open(ROOT / "data/queries.tsv.gz", "rt", encoding="utf-8") as f:
            queries = [line.rstrip("\n").split("\t", 1) for line in f]
        expected = defaultdict(list)
        with gzip.open(ROOT / "results/top10.tsv.gz", "rt", encoding="utf-8") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                expected[row["query_id"]].append(
                    (int(row["doc_id"]), int(row["score"]))
                )
        text = subprocess.check_output(
            [*CLIENT, "--jsonl", "-k", "10"],
            text=True,
            input="".join(query + "\n" for _, query in queries),
        )
        records = [json.loads(line) for line in text.splitlines()]
        self.assertEqual(len(records), len(queries))
        for (qid, query), record in zip(queries, records, strict=True):
            self.assertEqual(record["query"], query)
            self.assertTrue(all(hit["title"] for hit in record["hits"]))
            self.assertEqual(
                [(h["doc_id"], h["score"]) for h in record["hits"]], expected[qid]
            )

    def test_native_serves_results_before_eof_for_every_method(self):
        with tempfile.TemporaryDirectory() as folder:
            docs = Path(folder) / "docs.tsv"
            docs.write_text("42\tsleep\n11\tsleep\n97\tmemory\n")
            for name in ("dense", "wand", "exhaustive", "block_max", "best_first"):
                with (
                    self.subTest(name=name),
                    subprocess.Popen(
                        [ENGINE, "--docs", docs, "--serve", name, "--k", "2"],
                        text=True,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                    ) as proc,
                ):
                    for query, ids in [
                        ("sleep", [11, 42]),
                        ("", []),
                        ("no-such-term", []),
                        ("memory", [97]),
                    ]:
                        proc.stdin.write(query + "\n")
                        proc.stdin.flush()
                        actual = []
                        for row in proc.stdout:
                            if row == "\n":
                                break
                            actual.append(int(row.split("\t")[0]))
                        self.assertEqual(actual, ids)
                    proc.stdin.close()
                    self.assertEqual(proc.wait(), 0)

    def test_one_shot_normalizes_punctuation_and_reports_unknown(self):
        output = subprocess.check_output(
            [*CLIENT, "--method", "wand", "--jsonl", "-k", "1", "SlEEp!"], text=True
        )
        with gzip.open(ROOT / "data/titles.tsv.gz", "rt", encoding="utf-8") as f:
            titles = dict(line.rstrip("\n").split("\t", 1) for line in f)
        hit = json.loads(output)["hits"][0]
        self.assertEqual(titles[str(hit["doc_id"])], hit["title"])
        output = subprocess.check_output(
            [*CLIENT, "zzxwvrqtnonexistentterm"], text=True
        )
        self.assertEqual(output.strip(), "No matching papers in this corpus.")

import math
import unittest

from tools.audit import (
    COUNTERS,
    METHODS,
    ReferenceIndex,
    judgments,
    metrics,
    validate_outputs,
)


class OracleTests(unittest.TestCase):
    def test_exact_scores_and_ties_with_external_ids(self):
        index = ReferenceIndex(
            {96: ["cat", "cat"], 140: ["dog", "bird"], 6: ["cat", "cat"]}
        )
        result, touched, adds = index.search(["cat", "cat", "missing"])
        single = math.floor(1e6 * math.log(1.6) * 2 * 2.2 / 3.2 + 0.5)
        self.assertEqual(result, [(6, single), (96, single)])
        self.assertEqual((touched, adds), (2, 2))
        self.assertEqual(index.search(["unknown"]), ([], 0, 0))

    def test_scores_round_each_term_before_sum(self):
        idx = ReferenceIndex({1: ["c", "d"], 2: ["c", "e"], 3: ["x", "y"]})
        for d, total in idx.search(["c", "d"])[0]:
            self.assertEqual(
                total, sum(dict(idx.search([t])[0]).get(d, 0) for t in ("c", "d"))
            )

    def test_recall_denominator_and_discounted_rank(self):
        qrels = {2: 1, 3: 2, 8: 0}
        n, found, rec, ndcg = metrics([100, 3, 2], qrels, 2)
        self.assertEqual((n, found, rec), (2, 1, 0.5))
        self.assertAlmostEqual(ndcg, 3 / math.log2(3) / (3 + 1 / math.log2(3)))
        self.assertEqual(metrics([], qrels, 1), (2, 0, 0.0, 0.0))

    def test_tampering_with_ranks_scores_or_work_is_detected(self):
        reference = {9: ([(11, 3), (16, 3)], 2, 4), 10: ([], 0, 0)}
        rank = [
            {"query_id": 9, "method": m, "k": 1, "rank": 1, "doc_id": 11, "score": 3}
            for m in METHODS
        ]
        work = []
        for q in reference:
            for m in METHODS:
                counts = dict.fromkeys(COUNTERS, 0)
                counts.update(
                    candidates_scored=2 if q == 9 else 0,
                    posting_scores_added=4 if q == 9 else 0,
                )
                work.append(
                    dict(query_id=q, method=m, k=1, returned=int(q == 9), **counts)
                )
        validate_outputs(rank, work, 1, reference, reference)
        for field, replacement in (("doc_id", 16), ("score", 4), ("rank", 2)):
            corrupted = [dict(rank[0], **{field: replacement}), *rank[1:]]
            with self.assertRaises(ValueError):
                validate_outputs(corrupted, work, 1, reference, reference)
        with self.assertRaisesRegex(ValueError, "exhaustive work"):
            validate_outputs(
                rank,
                [dict(work[0], posting_scores_added=3), *work[1:]],
                1,
                reference,
                reference,
            )
        with self.assertRaisesRegex(ValueError, "missing work"):
            validate_outputs(rank, work[:-1], 1, reference, reference)

    def test_qrel_requires_exact_query_and_document_universe(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "q.tsv"
            path.write_text("query_id\tdoc_id\trelevance\n1\t7\t1\n")
            self.assertEqual(judgments(path, {1: []}, {7: []})[1], {7: 1})
            for queries, docs in (({1: [], 2: []}, {7: []}), ({1: []}, {8: []})):
                with self.assertRaises(ValueError):
                    judgments(path, queries, docs)

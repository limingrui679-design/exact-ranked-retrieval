import json
import unittest
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import round_reference as ref
from tools import round_source as source
from tools.round_analysis import analyze, order, queue, topic


class RoundTests(unittest.TestCase):
    def setUp(self):
        self.release = json.loads((source.OUT / "release-4.json").read_text())
        self.item = self.release["topics"][25]

    def test_delayed_information_cannot_change_queue(self):
        _, before = topic(self.item, self.release["documents"])
        record = deepcopy(self.item)
        for arm in record["top"]:
            for row in arm:
                if row[2] is None:
                    row[3] = None
        record["counts"][1] = record["counts"][0]
        _, after = topic(record, self.release["documents"])
        self.assertTrue(any(p["late"] is not None for p in before))
        for policy in ("rank", "gap"):
            self.assertEqual(
                [p["uid"] for p in order(before, policy)],
                [p["uid"] for p in order(after, policy)],
            )

    def test_missing_differs_from_zero_and_rank_overlap_cancels(self):
        arm = [[str(j), 20 - j, None, None] for j in range(10)]
        arm[0][2:] = [0, 0]
        record = {"topic": 1, "counts": [[1, 1, 10], [1, 1, 10]], "top": [arm, arm]}
        summary, waiting = topic(record, 100)
        self.assertEqual((summary["early_known"], len(waiting)), (1, 9))
        self.assertEqual(summary["late_bounds"], [0, 0])
        self.assertIsNone(queue(waiting, "rank", 25)["width"])
        self.assertEqual(queue(waiting, "gap", 25)["budget"], 3)
        self.assertIsNone(queue(waiting, "uniform", 50)["credit"])

    def test_every_budget_is_optimal_on_small_union(self):
        _, pairs = topic(self.item, self.release["documents"])
        self.assertGreater(len(pairs), 2)
        for k in range(len(pairs) + 1):
            optimum = max(
                sum(p["weight"] for p in chosen) for chosen in combinations(pairs, k)
            )
            achieved = sum(p["weight"] for p in order(pairs, "gap")[:k])
            self.assertAlmostEqual(achieved, optimum)

    def test_reject_mutations(self):
        for bad in ([-1, 0], [1, 2], [None, 8]):
            copy = deepcopy(self.item)
            copy["top"][0][0][2:] = bad
            with self.assertRaises(ValueError):
                topic(copy, self.release["documents"])
        malformed = deepcopy(self.item)
        malformed["counts"][0].insert(0, 0)
        malformed["counts"][1].insert(0, 0)
        with self.assertRaisesRegex(ValueError, "bins"):
            topic(malformed, self.release["documents"])
        row = deepcopy(self.item)
        row["top"][0][1] = row["top"][0][0]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            topic(row, self.release["documents"])

    def test_independent_bounds_and_actual_reversals(self):
        primary, _ = analyze(self.release, False)
        self.assertEqual([r["topic"] for r in primary["topics"] if r["flip"]], [26, 44])
        choice = primary["topics"][25]
        self.assertGreater(choice["early"][2], 0)
        self.assertLess(choice["late_bounds"][1], 0)
        _, bounds, _ = ref.score(self.item["top"], self.item["counts"][1], 1)
        self.assertAlmostEqual(choice["late_bounds"][1], bounds[1])

    def test_uid_collision_and_sentinel(self):
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "meta"
            f.write_text(
                "cord_uid,title,abstract\nabcdefgh,Z,alpha\nabcdefgh,a,b\nabcdefgh,0,\n"
            )
            main, first, n = source.load_metadata(f, {"abcdefgh"})
            self.assertEqual(
                (main["abcdefgh"], first["abcdefgh"], n), ("a b", "z alpha", 3)
            )
            f.write_text("1 5 abcdefgh -1\n1 4 x 0\n")
            judged, removed, pending = source.grades(f, {"abcdefgh"}, {2})
            self.assertFalse(judged)
            self.assertEqual(removed, [(1, "x")])
            self.assertEqual(pending, [(1, "abcdefgh")])
            f.write_text("1 4 x 1\n")
            with self.assertRaisesRegex(ValueError, "positive"):
                source.grades(f, {}, {2})
            f.write_text("1 4 x 0\n1 4 x 0\n")
            with self.assertRaisesRegex(ValueError, "malformed"):
                source.grades(f, {"x"}, {2})

    def test_verifier_refuses_truncated_inputs(self):
        with self.assertRaisesRegex(ValueError, "unexpected source"):
            source.verify(source.OUT / "PLAN.md", {"bytes": 22, "sha256": "bad"})

"""Small exhaustive comparisons independent of the large public source replay."""

import csv
import json
import unittest
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from tools import audit, touche, touche_stress


class ToucheTests(unittest.TestCase):
    def test_information_boundary(self):
        row = {
            "_id": "3",
            "text": "Term 1?",
            "metadata": {
                "description": "A technical detail",
                "narrative": "Never add me",
            },
        }
        self.assertEqual(
            touche.query_pairs([row]), {3: ("term 1", "term 1 a technical detail")}
        )
        with self.assertRaisesRegex(ValueError, "invalid topic"):
            touche.query_pairs([row, row])

    def test_compact_oracle_matches_existing_full_index(self):
        source = [
            {"_id": "c", "title": "", "text": "unrelated"},
            {"_id": "a", "title": "Blue", "text": "word word"},
            {"_id": "b", "title": "blue", "text": "word word"},
            {"_id": "d", "title": "", "text": "word blue blue green token"},
        ]
        queries = {1: "blue blue word", 2: "blue", 3: "no", 4: "unrelated"}
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            z = d / "mini.zip"
            with ZipFile(z, "w") as archive:
                archive.writestr(
                    touche.BASE + "corpus.jsonl", "\n".join(map(json.dumps, source))
                )
            with ZipFile(z) as archive:
                names, lengths, lists = touche.reference_inputs(archive, d, queries)
            self.assertEqual(names, ["a", "b", "c", "d"])
            self.assertEqual(list(lengths), [3, 3, 1, 5])
            self.assertNotIn("green", lists)
            by_id = {
                i: (r["title"] + " " + r["text"]).lower().split()
                for i, r in enumerate(sorted(source, key=lambda x: x["_id"]))
            }
            full = audit.ReferenceIndex(by_id)
            self.assertEqual(
                touche.oracle(queries, lengths, lists),
                {k: full.search(v.split()) for k, v in queries.items()},
            )

    def test_sharp_ends_even_with_shared_documents_and_unknown_ideal(self):
        # Brute force all missing labels, including documents outside both lists.
        for left, right in [
            ([0, 1, 2], [1, 2, 3]),
            ([1, 3, 2], [2, 3, 1]),
            ([3, 4, 5], [0, 1, 2]),
            ([0, 2], [0, 2]),
        ]:
            for known in (
                {0: 1},
                {0: 2, 2: 0},
                {0: 1, 1: 1, 4: 0},
                {0: 2, 1: 2, 2: 2, 3: 1, 4: 0, 5: 2},
            ):
                unknown = sorted(set(range(6)) - known.keys())
                values = []
                for grades in product(range(3), repeat=len(unknown)):
                    all_grades = known | dict(zip(unknown, grades, strict=True))
                    values.append(
                        audit.metrics(right, all_grades, 3)[-1]
                        - audit.metrics(left, all_grades, 3)[-1]
                    )
                hist = [list(known.values()).count(i) for i in range(3)]
                low, high = touche.topic_bounds(left, right, known, hist, 6, cutoff=3)
                self.assertAlmostEqual(low, min(values), places=12)
                self.assertAlmostEqual(high, max(values), places=12)

    def test_reversal_budget_against_exhaustive_small_collection(self):
        curves = {}
        scores = {}
        for q, (left, right) in enumerate([([0, 2], [3, 1]), ([1, 0], [1, 2])]):
            grades = {0: 1}
            curves[q] = touche_stress.frontier(
                (left, right), grades, [0, 1, 0], 5, cutoff=2
            )
            scores[q] = []
            for unknown in product(range(3), repeat=4):
                full = grades | dict(enumerate(unknown, 1))
                delta = (
                    audit.metrics(right, full, 2)[-1] - audit.metrics(left, full, 2)[-1]
                )
                scores[q].append((sum(x > 0 for x in unknown), delta))
        combined = touche_stress.allocate(curves)
        for budget in range(9):
            brute = max(
                x + y for (a, x), (b, y) in product(*scores.values()) if a + b <= budget
            )
            self.assertAlmostEqual(
                max(val for used, (val, _) in combined.items() if used <= budget),
                brute,
                places=12,
            )

    def test_bad_digest_rejected_before_zip_or_engine(self):
        with self.assertRaisesRegex(ValueError, "unexpected Touché archive"):
            touche.replay(Path(__file__), Path("unavailable"))

    def test_published_ranks(self):
        folder = touche.ROOT / "results/touche"
        files = {
            n: (folder / n).read_text()
            for n in ("summary.json", "topics.csv", "top.csv")
        }
        touche.offline(files)
        stress = touche_stress.solve(folder)
        self.assertEqual(stress, (folder / "stress.json").read_text())
        report = json.loads(stress)
        pairs = report["one_hypothetical_completion"]
        self.assertEqual(
            len({(x["topic"], x["id"]) for x in pairs}),
            report["minimum_positive_pairs"],
        )
        best = report["best_mean_delta_at_most"]
        self.assertLess(max(best[:-1]), 0)
        self.assertGreater(best[-1], 0)
        independent = 0.0
        rows = list(csv.DictReader(StringIO(files["top.csv"])))
        # Independently check known-pool gains from the legacy metric implementation.
        for r in csv.DictReader(StringIO(files["topics.csv"])):
            q = r["topic"]
            for arm in touche.ARMS:
                top = [t for t in rows if t["topic"] == q and t["arm"] == arm]
                grades = {t["id"]: int(t["grade"]) for t in top if t["grade"] != ""}
                for grade in (1, 2):
                    n = int(r[f"grade{grade}"]) - list(grades.values()).count(grade)
                    grades.update({(grade, i): grade for i in range(n)})
                _, _, recall, ndcg = audit.metrics([t["id"] for t in top], grades, 10)
                self.assertAlmostEqual(recall, float(r[arm + "_recall"]), places=8)
                self.assertAlmostEqual(ndcg, float(r[arm + "_ndcg"]), places=8)
                # Audit the assignment with the original scorer, including
                # labels awarded to a document only the other arm retrieved.
                for change in pairs:
                    if str(change["topic"]) == q:
                        self.assertTrue(
                            any(
                                t["topic"] == q
                                and t["id"] == change["id"]
                                and t["grade"] == ""
                                for t in rows
                            )
                        )
                        self.assertNotIn(change["id"], grades)
                        grades[change["id"]] = change["grade"]
                score = audit.metrics([t["id"] for t in top], grades, 10)[3]
                independent += score if arm == "with_description" else -score
        self.assertAlmostEqual(independent / 49, best[-1], places=8)
        rows[0]["grade"] = "3"
        with self.assertRaisesRegex(ValueError, "contradictory grades"):
            touche.offline({**files, "top.csv": audit.csv_text(rows)})


if __name__ == "__main__":
    unittest.main()

import json
import unittest

from tools import prepare


class PreparationTests(unittest.TestCase):
    def test_term_tables_keep_original_frequency_and_sort_ids_numerically(self):
        raw = b'{"_id":"10","title":"Repeat","text":"Repeat: 7%."}\n{"_id":"2","title":"A/B","text":"B"}\n'
        rows = prepare.load_terms(raw, ("title", "text"))
        table = prepare.term_table(rows)
        self.assertEqual(table, b"2\ta b b\n10\trepeat repeat 7\n")
        self.assertEqual(prepare.parse_terms(table), rows)

    def test_title_lookup_preserves_unicode_and_sanitizes_tsv_separators(self):
        raw = json.dumps(
            {"_id": "2", "title": "Öne\tTitle\nline", "text": "example"}
        ).encode()
        self.assertEqual(prepare.title_table(raw), "2\tÖne Title line\n".encode())
        self.assertEqual(prepare.tokens("Öne TEST"), "ne test")

    def test_malformed_ids_duplicate_keys_and_empty_terms(self):
        for raw in (
            b'{"_id":"2","text":"a"}\n{"_id":"2","text":"b"}',
            b'{"_id":"-2","text":"a"}',
            b'{"_id":"2","text":"--"}',
        ):
            with self.assertRaises(ValueError):
                prepare.load_terms(raw, ("text",))
        for table in (b"2\ta\n1\tb\n", b"1\tb  b\n", b"1\t\n"):
            with self.assertRaises(ValueError):
                prepare.parse_terms(table)

    def test_judgments_are_kept_separate_and_unique(self):
        cols = ("query_id", "doc_id", "relevance")
        raw = b"query_id\tdoc_id\trelevance\n2\t10\t1\n"
        self.assertEqual(prepare.load_judgments(raw, cols), {(2, 10): 1})
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            prepare.load_judgments(raw + b"2\t10\t1\n", cols)


if __name__ == "__main__":
    unittest.main()

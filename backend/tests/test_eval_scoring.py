import unittest

from eval.common import EVAL_DIR, SYNTHETIC_MANIFEST, field_correct, read_jsonl, sha256_text, spec_recall, token_f1
from eval.run_eval import score


class FieldRuleTests(unittest.TestCase):
    def test_absent_label_requires_an_empty_prediction(self):
        self.assertTrue(field_correct("rating", None, None))
        self.assertFalse(field_correct("rating", 5.0, None))

    def test_numeric_tolerance_and_text_normalisation(self):
        self.assertTrue(field_correct("price", "1299.00", 1299))
        self.assertFalse(field_correct("price", 1300, 1299))
        self.assertTrue(field_correct("title", "Men’s  Wool Runner", "mens wool runner"))
        self.assertTrue(field_correct("price_currency", "usd", "USD"))
        self.assertFalse(field_correct("review_count", "many", 10))

    def test_spec_recall_and_token_f1(self):
        self.assertEqual(spec_recall({"capacity": "750 ML bottle"}, {"Capacity": "750 ml", "Lid": "steel"}), (1, 2))
        self.assertEqual(token_f1("a b", "a b"), 1.0)
        self.assertEqual(token_f1("x", "y"), 0.0)


class ScoreTests(unittest.TestCase):
    def test_unlabelled_fields_are_not_scored_and_wrong_values_counted(self):
        rows = [{"id": "r1", "labels": {"price": 10.0, "requirements": {"a": "not_met"}},
                 "det": {"fields": {"price": 12.0, "rating": 4.0}, "specifications": {},
                         "requirements": {"a": "unknown"}, "latency_ms": 5.0}}]
        result = score(rows, "det")
        self.assertEqual(set(result["field_accuracy"]), {"price"})
        self.assertEqual(result["field_accuracy"]["price"]["wrong_value"], 1)
        self.assertEqual(result["requirement_status"]["confusion"], {"not_met": {"unknown": 1}})
        self.assertNotIn("quote_validity", result)  # only AI rows carry quote metrics

    def test_rows_without_predictions_are_skipped(self):
        self.assertEqual(score([{"id": "x", "labels": {"title": "t"}}], "ai")["pages_scored"], 0)


class FixtureIntegrityTests(unittest.TestCase):
    def test_committed_synthetic_fixtures_match_their_manifest(self):
        rows = read_jsonl(SYNTHETIC_MANIFEST)
        self.assertGreaterEqual(len(rows), 25)
        for row in rows:
            html = (EVAL_DIR / row["file"]).read_bytes().decode("utf-8")
            self.assertEqual(sha256_text(html), row["sha256"], row["id"])
            self.assertIn('content="synthetic"', html)


if __name__ == "__main__":
    unittest.main()

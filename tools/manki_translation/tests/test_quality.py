import unittest

from manki_translation.quality import audit_vocabulary, build_review_sample


def src(i, topic="Animals", category="Mammals", pos="noun"):
    return {
        "source_row_id": i,
        "word": "fox",
        "topic": topic,
        "category": category,
        "word_list": "Animals",
        "sublist_id": "animals_1",
        "word_list_url": "https://x.test/list",
        "word_url": "https://x.test/fox",
        "part_of_speech": pos,
        "cefr_level": "B1",
    }


def translated(row, status="translated_unreviewed", meaning="cáo"):
    return {
        **row,
        "meaning_vi": meaning,
        "translation_status": status,
        "translation_source_hash": "a" * 64,
        "translation_reviewed": False,
        "translation_usage": {
            "prompt_tokens": 10,
            "completion_tokens": 3,
            "total_tokens": 13,
            "cached_tokens": 0,
        },
    }


class QualityTests(unittest.TestCase):
    def test_missing_pos_is_warning(self):
        report = audit_vocabulary({"entry_count": 1, "entries": [src("1", pos=None)]})
        self.assertTrue(report["data_completion"])
        self.assertEqual(report["source_missing_pos_count"], 1)

    def test_duplicate_ids_fail(self):
        row = src("1")
        report = audit_vocabulary({"entries": [row, dict(row)]})
        self.assertFalse(report["data_completion"])
        self.assertEqual(report["source_identity_error_count"], 1)

    def test_source_fields_preserved(self):
        source = src("1")
        output = translated(source)
        output["topic"] = "wrong"
        report = audit_vocabulary({"entries": [source]}, {"entries": [output]})
        self.assertFalse(report["data_completion"])
        self.assertEqual(report["translated_source_field_mismatch_count"], 1)

    def test_partial_translation_is_not_corruption(self):
        rows = [src("1"), src("2")]
        report = audit_vocabulary(
            {"entries": rows},
            {"entries": [translated(rows[0])]},
        )
        self.assertTrue(report["data_completion"])
        self.assertEqual(report["translated_missing_source_ids_count"], 1)
        self.assertFalse(report["semantic_completion"])

    def test_missing_meaning_fails(self):
        source = src("1")
        report = audit_vocabulary(
            {"entries": [source]},
            {"entries": [translated(source, meaning="")]},
        )
        self.assertFalse(report["data_completion"])

    def test_review_sample_deterministic_and_stratified(self):
        rows = [
            translated(src("a", "Animals", "Mammals")),
            translated(src("b", "Animals", "Birds")),
            translated(src("c", "Food", "Fruit")),
            translated(src("d", "Food", "Vegetables")),
        ]
        sample = build_review_sample(rows, 3, "fixed")
        self.assertEqual(sample, build_review_sample(rows, 3, "fixed"))
        self.assertGreaterEqual(len({row["topic"] for row in sample}), 2)

    def test_needs_review_prioritized(self):
        rows = [
            translated(src("1"), "needs_review"),
            translated(src("2")),
            translated(src("3")),
        ]
        sample = build_review_sample(rows, 1)
        self.assertEqual(sample[0]["translation_status"], "needs_review")

    def test_untranslated_source_row_is_pending_not_invalid_status(self):
        source = [src("1"), src("2")]
        output = [translated(source[0]), dict(source[1])]
        report = audit_vocabulary({"entries": source}, {"entries": output})
        self.assertTrue(report["data_completion"])
        self.assertEqual(report["translation_pending_count"], 1)
        self.assertEqual(report["invalid_translation_status_count"], 0)
        self.assertFalse(report["semantic_completion"])

    def test_failed_translation_is_counted_and_not_semantically_complete(self):
        source = src("1")
        row = translated(source, status="translation_failed", meaning="")
        report = audit_vocabulary({"entries": [source]}, {"entries": [row]})
        self.assertEqual(report["translation_failed_count"], 1)
        self.assertFalse(report["semantic_completion"])

    def test_translation_completion_allows_needs_review_without_human_gate(self):
        source = [src("1"), src("2")]
        output = [
            translated(source[0], "needs_review"),
            translated(source[1]),
        ]
        report = audit_vocabulary({"entries": source}, {"entries": output})
        self.assertTrue(report["translation_completion"])
        self.assertFalse(report["semantic_completion"])

    def test_translation_completion_false_for_pending_or_failed_rows(self):
        source = [src("1"), src("2")]
        output = [translated(source[0]), dict(source[1])]
        report = audit_vocabulary({"entries": source}, {"entries": output})
        self.assertFalse(report["translation_completion"])

        failed = translated(source[0], status="translation_failed", meaning="")
        report = audit_vocabulary({"entries": [source[0]]}, {"entries": [failed]})
        self.assertFalse(report["translation_completion"])


if __name__ == "__main__":
    unittest.main()

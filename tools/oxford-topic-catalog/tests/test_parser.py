import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_catalog import parse_index, parse_wordlists


class CatalogTests(unittest.TestCase):
    def test_index_only_keeps_category_pages(self):
        html = '<a href="/topic/category/animals_1">Animals</a><a href="/topic/">Topics</a>'
        self.assertEqual([x["topic"] for x in parse_index(html)], ["Animals"])

    def test_exact_wordlist_href_is_preserved(self):
        topic = {"topic":"Animals","topic_url":"https://www.oxfordlearnersdictionaries.com/topic/category/animals_1"}
        html = '<a href="/topic/animals?sublist=animal_behaviour_t">Animal behaviour</a>'
        rows = parse_wordlists(html, topic)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sublist_id"], "animal_behaviour_t")
        self.assertEqual(rows[0]["url"], "https://www.oxfordlearnersdictionaries.com/topic/animals?sublist=animal_behaviour_t")

    def test_duplicate_urls_are_deduplicated(self):
        topic = {"topic":"Animals","topic_url":"https://www.oxfordlearnersdictionaries.com/topic/category/animals_1"}
        link = '<a href="/topic/animals?sublist=animal_behaviour_t">Animal behaviour</a>'
        self.assertEqual(len(parse_wordlists(link + link, topic)), 1)

    def test_links_without_sublist_are_ignored(self):
        topic = {"topic":"Animals","topic_url":"https://www.oxfordlearnersdictionaries.com/topic/category/animals_1"}
        self.assertEqual(parse_wordlists('<a href="/topic/animals">Animals</a>', topic), [])

if __name__ == "__main__":
    unittest.main()

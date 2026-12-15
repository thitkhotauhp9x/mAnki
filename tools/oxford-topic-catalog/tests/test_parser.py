import unittest
from build_catalog import parse_index, parse_wordlists

class CatalogTests(unittest.TestCase):
    def test_index_only_keeps_category_pages(self):
        html = '<a href="/topic/category/animals_1">Animals</a><a href="/topic/">Topics</a>'
        self.assertEqual([x["topic"] for x in parse_index(html)], ["Animals"])

    def test_exact_wordlist_href_is_preserved(self):
        topic={"topic":"Animals","topic_url":"https://www.oxfordlearnersdictionaries.com/topic/category/animals_1"}
        html='<a href="/topic/animals?sublist=animal_behaviour_t">Animal behaviour</a>'
        rows=parse_wordlists(html, topic)
        self.assertEqual(rows[0]["sublist_id"], "animal_behaviour_t")
        self.assertEqual(rows[0]["url"], "https://www.oxfordlearnersdictionaries.com/topic/animals?sublist=animal_behaviour_t")

if __name__ == "__main__":
    unittest.main()

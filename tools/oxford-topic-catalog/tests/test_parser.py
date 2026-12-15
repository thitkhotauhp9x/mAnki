import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_catalog import parse_index, parse_wordlists


TOPIC = {
    "topic": "Animals",
    "topic_url": "https://www.oxfordlearnersdictionaries.com/topic/category/animals_1"
}


class CatalogTests(unittest.TestCase):
    def test_index_only_keeps_category_pages(self):
        html = '<a href="/topic/category/animals_1">Animals</a><a href="/topic/">Topics</a>'
        self.assertEqual([x["topic"] for x in parse_index(html)], ["Animals"])

    def test_category_is_read_from_parent_heading_and_exact_href_preserved(self):
        html = '''
        <div class="topic_list">
          <div class="topic-box topic-box-secondary">
            <a class="topic-box-secondary-heading" href="/topic/animals">Animals<span>(see all)</span></a>
            <div class="l3">
              <a href="/topic/animals?sublist=animal_behaviour_t">Animal behaviour</a>
            </div>
          </div>
        </div>
        '''
        rows = parse_wordlists(html, TOPIC)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], "Animals")
        self.assertEqual(rows[0]["sublist_id"], "animal_behaviour_t")
        self.assertEqual(
            rows[0]["url"],
            "https://www.oxfordlearnersdictionaries.com/topic/animals?sublist=animal_behaviour_t"
        )

    def test_wordlists_in_different_category_boxes_are_mapped_separately(self):
        html = '''
        <div class="topic_list">
          <div class="topic-box topic-box-secondary">
            <a class="topic-box-secondary-heading">Animals<span>(see all)</span></a>
            <div class="l3"><a href="/topic/animals?sublist=dogs_t">Dogs</a></div>
          </div>
          <div class="topic-box topic-box-secondary">
            <a class="topic-box-secondary-heading">Birds<span>(see all)</span></a>
            <div class="l3"><a href="/topic/birds?sublist=birds_t">Birds</a></div>
          </div>
        </div>
        '''
        rows = parse_wordlists(html, TOPIC)
        self.assertEqual([(x["word_list"], x["category"]) for x in rows], [
            ("Dogs", "Animals"), ("Birds", "Birds")
        ])

    def test_duplicate_urls_are_deduplicated(self):
        html = '''
        <div class="topic_list">
          <div class="topic-box topic-box-secondary">
            <a class="topic-box-secondary-heading">Animals</a>
            <div class="l3">
              <a href="/topic/animals?sublist=dogs_t">Dogs</a>
              <a href="/topic/animals?sublist=dogs_t">Dogs duplicate</a>
            </div>
          </div>
        </div>
        '''
        self.assertEqual(len(parse_wordlists(html, TOPIC)), 1)

    def test_links_without_sublist_are_ignored(self):
        html = '''
        <div class="topic_list">
          <div class="topic-box topic-box-secondary">
            <a class="topic-box-secondary-heading">Animals</a>
            <div class="l3"><a href="/topic/animals">Animals</a></div>
          </div>
        </div>
        '''
        self.assertEqual(parse_wordlists(html, TOPIC), [])

    def test_category_box_without_heading_is_ignored(self):
        html = '''
        <div class="topic_list">
          <div class="topic-box topic-box-secondary">
            <div class="l3"><a href="/topic/animals?sublist=dogs_t">Dogs</a></div>
          </div>
        </div>
        '''
        self.assertEqual(parse_wordlists(html, TOPIC), [])


if __name__ == "__main__":
    unittest.main()

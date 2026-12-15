import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wordlist_parser import parse_wordlist_html


class WordListParserTests(unittest.TestCase):
    def setUp(self):
        self.html = """
        <ul>
          <li id="entry-baa-n" data-animal_behaviour_t>
            <a href="/definition/english/baa_1">baa</a><span class="pos">noun</span>
            <span class="belong-to">c2</span>
            <div class="sound pron-uk" data-src-mp3="/uk/baa.mp3" data-src-ogg="/uk/baa.ogg"></div>
            <div class="sound pron-us" data-src-mp3="/us/baa.mp3" data-src-ogg="/us/baa.ogg"></div>
          </li>
          <li id="entry-baa-v" data-animal_behaviour_t>
            <a href="/definition/english/baa_2">baa</a><span class="pos">verb</span>
          </li>
          <li id="entry-partial" data-animal_behaviour_t>
            <a href="/definition/english/partial">partial</a><span class="pos">noun</span>
            <div class="sound pron-uk"></div>
          </li>
          <li id="other-list" data-pet_care_t>
            <a href="/definition/english/dog">dog</a><span class="pos">noun</span>
          </li>
        </ul>
        """

    def test_extracts_only_requested_sublist(self):
        rows = parse_wordlist_html(self.html, "animal_behaviour_t")
        self.assertEqual(len(rows), 3)
        self.assertEqual([x["word"] for x in rows], ["baa", "baa", "partial"])

    def test_preserves_distinct_parts_of_speech(self):
        rows = parse_wordlist_html(self.html, "animal_behaviour_t")
        self.assertEqual([x["part_of_speech"] for x in rows], ["noun", "verb", "noun"])

    def test_extracts_cefr_audio_and_status(self):
        row = parse_wordlist_html(self.html, "animal_behaviour_t")[0]
        self.assertEqual(row["cefr_level"], "C2")
        self.assertEqual(row["audio_uk_mp3"], "https://www.oxfordlearnersdictionaries.com/uk/baa.mp3")
        self.assertEqual(row["audio_uk_ogg"], "https://www.oxfordlearnersdictionaries.com/uk/baa.ogg")
        self.assertEqual(row["audio_us_mp3"], "https://www.oxfordlearnersdictionaries.com/us/baa.mp3")
        self.assertEqual(row["audio_us_ogg"], "https://www.oxfordlearnersdictionaries.com/us/baa.ogg")
        self.assertEqual(row["audio_uk_status"], "available")
        self.assertEqual(row["audio_us_status"], "available")

    def test_missing_audio_is_not_provided(self):
        row = parse_wordlist_html(self.html, "animal_behaviour_t")[1]
        self.assertIsNone(row["cefr_level"])
        self.assertEqual(row["audio_uk_status"], "not_provided")
        self.assertEqual(row["audio_us_status"], "not_provided")
        self.assertIsNone(row["audio_uk_mp3"])

    def test_audio_node_without_sources_is_extraction_failed(self):
        row = parse_wordlist_html(self.html, "animal_behaviour_t")[2]
        self.assertEqual(row["audio_uk_status"], "extraction_failed")
        self.assertEqual(row["audio_us_status"], "not_provided")

    def test_rejects_unsafe_sublist_selector(self):
        with self.assertRaises(ValueError):
            parse_wordlist_html(self.html, "x'] li")

    def test_keeps_same_spelling_as_separate_entries(self):
        rows = parse_wordlist_html(self.html, "animal_behaviour_t")
        self.assertNotEqual(rows[0]["word_url"], rows[1]["word_url"])


if __name__ == "__main__":
    unittest.main()

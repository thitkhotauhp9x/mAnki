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
          <li id="other-list" data-pet_care_t>
            <a href="/definition/english/dog">dog</a><span class="pos">noun</span>
          </li>
        </ul>
        """

    def test_extracts_only_requested_sublist(self):
        rows = parse_wordlist_html(self.html, "animal_behaviour_t")
        self.assertEqual(len(rows), 2)
        self.assertEqual([x["word"] for x in rows], ["baa", "baa"])

    def test_preserves_distinct_parts_of_speech(self):
        rows = parse_wordlist_html(self.html, "animal_behaviour_t")
        self.assertEqual([x["part_of_speech"] for x in rows], ["noun", "verb"])

    def test_extracts_cefr_and_four_audio_urls(self):
        row = parse_wordlist_html(self.html, "animal_behaviour_t")[0]
        self.assertEqual(row["cefr_level"], "C2")
        self.assertEqual(row["audio_uk_mp3"], "https://www.oxfordlearnersdictionaries.com/uk/baa.mp3")
        self.assertEqual(row["audio_uk_ogg"], "https://www.oxfordlearnersdictionaries.com/uk/baa.ogg")
        self.assertEqual(row["audio_us_mp3"], "https://www.oxfordlearnersdictionaries.com/us/baa.mp3")
        self.assertEqual(row["audio_us_ogg"], "https://www.oxfordlearnersdictionaries.com/us/baa.ogg")

    def test_missing_cefr_and_audio_remain_null(self):
        row = parse_wordlist_html(self.html, "animal_behaviour_t")[1]
        self.assertIsNone(row["cefr_level"])
        self.assertIsNone(row["audio_uk_mp3"])
        self.assertIsNone(row["audio_us_ogg"])

    def test_rejects_unsafe_sublist_selector(self):
        with self.assertRaises(ValueError):
            parse_wordlist_html(self.html, "x'] li")

    def test_keeps_same_spelling_as_separate_entries(self):
        rows = parse_wordlist_html(self.html, "animal_behaviour_t")
        self.assertNotEqual(rows[0]["word_url"], rows[1]["word_url"])


if __name__ == "__main__":
    unittest.main()

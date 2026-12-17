import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from enrich_definitions import parse_dictionary_entry


class OxfordDefinitionParserTests(unittest.TestCase):
    def test_extracts_definition_and_examples_from_sense(self):
        html = """
        <ul>
          <li class="sense">
            <span class="def">the sound made by a sheep or lamb</span>
            <span class="x">The lamb gave a loud baa.</span>
          </li>
        </ul>
        """
        self.assertEqual(parse_dictionary_entry(html), {
            "definition_en": "the sound made by a sheep or lamb",
            "example_sentence_en": "The lamb gave a loud baa.",
        })

    def test_multiple_senses_are_kept_in_order(self):
        html = """
        <li class="sense"><span class="def">first meaning</span></li>
        <li class="sense"><span class="def">second meaning</span></li>
        """
        self.assertEqual(
            parse_dictionary_entry(html)["definition_en"],
            "first meaning ; second meaning",
        )

    def test_missing_definition_is_explicitly_null(self):
        self.assertIsNone(parse_dictionary_entry("<html><body>No definition</body></html>")["definition_en"])


if __name__ == "__main__":
    unittest.main()

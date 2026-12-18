"""Unit tests for markers/annotate.py: where it puts reading markers.

    python -m unittest discover tests

The tests that run a tagger are skipped unless spaCy and the models are
installed (markers/README.md). Those of fr-genders with the tags given run
without them, and check what Fontlex French Genders draws in HarfBuzz.
"""

import importlib.util
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "markers"))
import annotate  # noqa: E402

FONT_WORD = {"en": r"[^\W\d_]+(?:['’][^\W\d_]+)*", "fr": r"[^\W\d_]+"}
TEXTS = {
    "en": ["We record a new record.", "The record's age; I record'em.", "Records record records.",
           "They object, but the object stays. A present to present.", "Keep a record︁ of it."],
    "fr": ["Le président préside. Ils président la séance.", "Un homme content, ils content une histoire.",
           "Les très excellents présidents excellent.", "Le sens du bus, je sens que tu bus."],
}


def installed(lang):
    if importlib.util.find_spec("spacy") is None:
        return False
    return importlib.util.find_spec(annotate.LANGS[lang][1]) is not None


class Placement(unittest.TestCase):
    def check(self, lang):
        if not installed(lang):
            self.skipTest(f"spaCy or {annotate.LANGS[lang][1]} is not installed")
        a = annotate.Annotator(lang)
        for text in TEXTS[lang]:
            marked = a.annotate(text)
            self.assertEqual(annotate.strip(marked), annotate.strip(text))
            for m in re.finditer("[︀︁]", marked):
                before = re.search(f"({FONT_WORD[lang]})$", marked[:m.start()])
                after = marked[m.end():]
                self.assertTrue(before and before.group(1).lower() in a.pairs, (marked, m.start()))
                self.assertFalse(re.match(FONT_WORD[lang], after) or re.match(r"['’][^\W\d_]", after)
                                 and lang == "en", (marked, m.start()))

    def test_english(self):
        self.check("en")

    def test_french(self):
        self.check("fr")


# fr-genders with the tags given: a text, its tagged words in order (word/TAG;
# a word left out has no tag), the text marked by default and with --nouns,
# ⁰ for U+FE00, ¹ for U+FE01.
GENDER_CASES = [
    ("personne ne place les chaises", "personne/PRON ne/ADV place/VERB les/DET chaises/NOUN",
     "personne ne place¹ les chaises", "personne ne place¹ les chaises"),   # a listed noun as a verb: plain
    ("une association qui œuvre pour la paix", "association/NOUN œuvre/VERB paix/NOUN",
     "une association qui œuvre¹ pour la paix", "une association qui œuvre¹ pour la paix"),
    ("un état vassal", "état/NOUN vassal/ADJ", "un état vassal¹", "un état vassal¹"),     # as an adjective
    ("les deux ensemble", "deux/NUM ensemble/ADV", "les deux ensemble¹", "les deux ensemble¹"),   # colored by les
    ("en partie", "en/ADP partie/NOUN", "en partie", "en partie⁰"),   # a context noun, no determiner
    ("la date limite", "date/NOUN limite/NOUN", "la date limite", "la date⁰ limite⁰"),   # limite⁰ alone uncolors date
    ("son soixantième anniversaire", "soixantième/ADJ anniversaire/NOUN",
     "son soixantième¹ anniversaire", "son soixantième¹ anniversaire⁰"),
    ("deux milliards de dollars", "milliards/NUM dollars/NOUN",
     "deux milliards de dollars", "deux milliards de dollars"),               # NUM: as the font draws it
    ("les tours de la ville", "tours/NOUN ville/NOUN",
     "les tours de la ville", "les tours de la ville"),                       # two genders: no marker helps
    ("La Porte", "Porte/NOUN", "La Porte", "La Porte"),                       # capitalized: never colored
    ("Le week-end, la porte", "week-end/NOUN porte/NOUN", "Le week-end, la porte", "Le week-end, la porte"),
    ("ce jour-là, le chef-d'œuvre", "jour/VERB chef-d'œuvre/VERB",
     "ce jour¹-là, le chef-d'œuvre¹", "ce jour¹-là, le chef-d'œuvre¹"),       # a compound whole
    ("un rendez-vous, un chef-d'œuvre", "rendez/VERB -vous/PRON chef-d'/NOUN œuvre/VERB",
     "un rendez-vous, un chef-d'œuvre", "un rendez-vous, un chef-d'œuvre"),   # part of a compound says nothing
    ("les portes", "port/VERB", "les portes", "les portes"),                  # not a word's end: no marker
]


def tagged(text, words):
    """(start, end, tag) of each word/TAG, found in order in text."""
    out, at = [], 0
    for item in words.split():
        word, tag = item.rsplit("/", 1)
        i = text.index(word, at)
        out.append((i, i + len(word), tag))
        at = i + len(word)
    return out


class Genders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = annotate.GenderAnnotator()
        model = cls.a.font
        data = (ROOT / "build" / "Fontlex-French-Genders.ttf").read_bytes()
        model.use_font(data)
        cls.view = model.View(data, model.test_fontlex.SHAPERS["harfbuzz"](data))

    def test_placement(self):
        for text, words, *wants in GENDER_CASES:
            for nouns, want in zip((False, True), wants):
                marked = self.a.mark(text, tagged(text, words), nouns)
                self.assertEqual(marked, want.replace("⁰", "︀").replace("¹", "︁"), (text, nouns))
                self.assertEqual(annotate.strip(marked), text)

    def test_the_font_draws_it(self):
        """In HarfBuzz, each marked text in the colors the model gives. With
        --nouns each tagged word is drawn as its tag asks, but those no
        marker can settle; by default, no word the tagger calls something
        else stays colored."""
        cannot = {"tours", "Porte", "port", "rendez", "-vous", "chef-d'", "œuvre"}
        for text, words, *_ in GENDER_CASES:
            for nouns in (False, True):
                marked = self.a.mark(text, tagged(text, words), nouns)
                self.assertEqual(self.view.colors(marked), self.a.font.expected(marked, self.a.lex), marked)
                drawn = self.a.drawn(marked)
                for start, end, tag in tagged(text, words):
                    if tag != "NUM" and text[start:end] not in cannot and (nouns or tag not in annotate.NOUN_TAGS):
                        self.assertEqual(drawn[end - 1] != ".", tag in annotate.NOUN_TAGS, (text, text[start:end]))

    def test_with_a_tagger(self):
        if not installed("fr-genders"):
            self.skipTest(f"spaCy or {annotate.LANGS['fr-genders'][1]} is not installed")
        letters = self.a.font.LETTERSET
        for text in (ROOT / "french" / "genders" / "sample.txt").read_text(encoding="utf-8").splitlines():
            marked = self.a.annotate(text)
            self.assertEqual(annotate.strip(marked), text)
            for m in re.finditer("[︀︁]", marked):
                self.assertIn(marked[m.start() - 1], letters, marked)
                self.assertNotIn(marked[m.end():m.end() + 1], letters, marked)


if __name__ == "__main__":
    unittest.main()

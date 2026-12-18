#!/usr/bin/env python3
"""Mark the words of a text with the reading a tagger picks, for a hint font.

    python markers/annotate.py en < text.txt > marked.txt
    python markers/annotate.py fr --model fr_core_news_lg < texte.txt > marque.txt
    python markers/annotate.py fr-genders [--nouns] < texte.txt > marque.txt
    python markers/annotate.py en --strip < marked.txt
    python markers/annotate.py en --score en_ewt-ud-test.conllu

The English and French hint fonts read an invisible character right after
a word of homographs.tsv: U+FE00 (variation selector 1) picks the noun
reading, U+FE01 (variation selector 2) the verb reading, whatever word comes
before. Other fonts draw nothing for them. This script puts them in with a
spaCy tagger (`pip install spacy`, then `python -m spacy download` the
model). Nouns, proper nouns and, in French, adjectives (*un homme
content*) take the noun reading; verbs and auxiliaries the verb reading.

English marks every pair word, since the tagger is right more often than
the cue words. French leaves a word alone when a cue word just before it
already decides (*le président*, *ils président*), since the cues there are
never wrong in the treebank, and marks the rest.

fr-genders marks a text for Fontlex French Genders, which reads the two
characters its own way: U+FE00 right after a word of its context list with
one gender colors it as a noun, U+FE01 right after any colored word draws it
plain. The script asks the font's reference model (french/genders/verify.py)
what the font draws, and puts a marker in only where the tagger disagrees
and the marker changes that. By default a word stays colored only if the
tagger calls it a noun too: U+FE01 after a colored word it calls something
else. With --nouns, also U+FE00 after a plain word it calls a noun, which
colors more nouns and more words that aren't (markers/README.md).

--score reads a Universal Dependencies treebank and prints how often the
cue rule, the tagger and this script's choice decide a pair word and how
often they're right, against the treebank's parts of speech. For
fr-genders, it prints how many of the treebank's nouns the font colors and
colors right, with no markers, with this script's (without and with
--nouns) and with both markers from the treebank's own parts of speech.
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKS = {"noun": "︀", "verb": "︁"}
# Each font's lexicon, the tagger it uses, and whether a cue word decides alone.
LANGS = {"en": ("english", "en_core_web_sm", False), "fr": ("french", "fr_core_news_lg", True),
         "fr-genders": ("french/genders", "fr_core_news_lg", False)}
# For Fontlex French Genders: the parts of speech of a noun, and those of
# words that aren't nouns. A word with another tag (NUM: un milliard; X:
# foreign words; SYM) is drawn as the font draws it.
NOUN_TAGS = {"NOUN", "PROPN"}
OTHER_TAGS = {"VERB", "AUX", "ADJ", "ADV", "ADP", "DET", "PRON", "CCONJ", "SCONJ", "INTJ", "PART"}


def read_lexicon(lang):
    d = ROOT / LANGS[lang][0] / "lexicon"

    def rows(name):
        for line in open(d / name, encoding="utf-8"):
            if line.strip() and not line.startswith("#"):
                yield line.rstrip("\n").split("\t")
    return {r[0] for r in rows("homographs.tsv")}, {r[0]: r[1] for r in rows("cues.tsv")}


def kind_of(pos, lang):
    """The reading a part of speech (UD or spaCy tag) takes, or None."""
    kinds = {"NOUN": "noun", "PROPN": "noun", "VERB": "verb", "AUX": "verb"}
    if lang == "fr":
        kinds["ADJ"] = "noun"
    return kinds.get(pos)


class Annotator:
    def __init__(self, lang, model=None):
        import spacy
        self.lang = lang
        self.pairs, self.cues = read_lexicon(lang)
        self.keep_cues = LANGS[lang][2]
        # What continues a word in the font: a letter, or in English an
        # apostrophe and a letter (French ends a word at an apostrophe).
        self.joins = r"[^\W\d_]" if lang == "fr" else r"[^\W\d_]|['\u2019][^\W\d_]"
        self.nlp = spacy.load(model or LANGS[lang][1])

    def cue(self, words, spaces, i):
        """The reading the font's cue rule gives word i, or None: the word
        before it is a cue, with one space between."""
        if i and spaces[i - 1]:
            return self.cues.get(words[i - 1].lower().replace("’", "'"))
        return None

    def choose(self, words, spaces, pos, i):
        """The marker word i gets ("noun", "verb"), or None."""
        if words[i].lower() not in self.pairs:
            return None
        if self.keep_cues and self.cue(words, spaces, i):
            return None
        return kind_of(pos[i], self.lang)

    def annotate(self, text):
        text = strip(text)
        doc = self.nlp(text)
        words, spaces, pos = [t.text for t in doc], [t.whitespace_ == " " for t in doc], [t.pos_ for t in doc]
        out, at = [], 0
        for i, t in enumerate(doc):
            kind = self.choose(words, spaces, pos, i)
            end = t.idx + len(t.text)
            # Only where the font's word ends too: not inside "record's".
            if kind and not re.match(self.joins, text[end:end + 2]):
                out += [text[at:end], MARKS[kind]]
                at = end
        return "".join(out) + text[at:]

    def score(self, conllu):
        from spacy.tokens import Doc
        stats = Counter()
        for words, spaces, gold in read_conllu(conllu):
            hits = [i for i, w in enumerate(words) if w.lower() in self.pairs and kind_of(gold[i], self.lang)]
            if not hits:
                continue
            doc = self.nlp(Doc(self.nlp.vocab, words=words, spaces=spaces))
            pos = [t.pos_ for t in doc]
            for i in hits:
                want = kind_of(gold[i], self.lang)
                stats["words"] += 1
                cue = self.cue(words, spaces, i)
                mark = self.choose(words, spaces, pos, i)
                font = mark or cue          # what the font draws: a marker beats a cue
                for name, got in (("cue words", cue), ("tagger", kind_of(pos[i], self.lang)), ("this script", font)):
                    if got:
                        stats[name, "decides"] += 1
                        stats[name, "right"] += got == want
        n = stats["words"]
        print(f"{n} pair words with a noun or verb tag in {Path(conllu).name}")
        for name in ("cue words", "tagger", "this script"):
            d = stats[name, "decides"]
            print(f"  {name:12} decide {d} ({d / max(1, n):.1%}), right {stats[name, 'right']} "
                  f"({stats[name, 'right'] / max(1, d):.1%} of those)")


def genders_model():
    """french/genders/verify.py, the font's reference model, loaded by its
    path under a name of its own: gfont puts english/ and markdown/, each
    with another verify.py, on sys.path."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("genders_verify", ROOT / "french" / "genders" / "verify.py")
    model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model)
    return model


class GenderAnnotator:
    """Markers for Fontlex French Genders: U+FE01 after a word the font
    colors and the tagger calls something other than a noun, and with
    `nouns`, U+FE00 after a word the tagger calls a noun and the font leaves
    plain; each only where the font's model says the marker changes the
    word's color that way."""

    def __init__(self, model=None, nouns=False):
        self.font = genders_model()
        self.lex = self.font.gfont.Lexicon(self.font.HERE / "lexicon")
        self.model = model or LANGS["fr-genders"][1]
        self.nouns = nouns
        self._nlp = None

    @property
    def nlp(self):
        if self._nlp is None:          # loaded when first needed: mark() works without spaCy
            import spacy
            self._nlp = spacy.load(self.model)
        return self._nlp

    def drawn(self, text):
        """The color the font draws each character of `text` in, markers
        left out: m, f, or . for plain."""
        return "".join(c for c, ch in zip(self.font.expected(text, self.lex), text) if ch not in READINGS)

    def mark(self, text, tags, nouns=None):
        """`text`, which has no markers, with markers, from (start, end, part
        of speech) of its words, as a tagger gives them; `nouns` (default
        self.nouns) adds U+FE00. A word's tag counts only if the word covers
        the font's word, or the colored compound, and ends with it: rendez
        and -vous alone say nothing of rendez-vous."""
        nouns = self.nouns if nouns is None else nouns
        letters, drawn = self.font.LETTERSET, self.drawn(text)

        def inside(i):      # text[i] is a hyphen or apostrophe in a colored compound
            return 0 < i < len(text) - 1 and text[i] in "-'’" and drawn[i - 1] != "." and drawn[i + 1] == drawn[i - 1]

        want = {}           # where a font word ends: True if a noun, False if not
        for start, end, pos in tags:
            if not (start < end and text[end - 1] in letters and text[end:end + 1] not in letters) or inside(end):
                continue
            first = end - 1
            while first > 0 and (text[first - 1] in letters or inside(first - 1)):
                first -= 1
            if first < start:
                continue
            if pos in NOUN_TAGS and nouns:
                want[end] = True
            elif pos in OTHER_TAGS:
                want[end] = False
        return insert(text, self.place(text, want))

    def place(self, text, want):
        """{offset: marker}: each round puts a marker after every word still
        drawn against `want`, and takes out any that didn't change that. A
        marker can change the word before too: U+FE00 after limite in la
        date limite makes limite a listed noun, so date, colored by la, goes
        plain, and the next round marks date as well. A word gets a marker
        at most once."""
        markers, tried = {}, set()
        while True:
            drawn = self.drawn(insert(text, markers))
            changed = False
            for end, noun in want.items():
                if (drawn[end - 1] != ".") == noun:
                    continue
                if end in markers:
                    del markers[end]
                    changed = True
                elif end not in tried:
                    tried.add(end)
                    markers[end] = MARKS["noun" if noun else "verb"]
                    changed = True
            if not changed:
                return markers

    def annotate(self, text):
        text = strip(text)
        return self.mark(text, self.tags(text))

    def tags(self, text):
        return [(t.idx, t.idx + len(t.text), t.pos_) for t in self.nlp(text)]

    def score(self, conllu):
        """Nouns colored and right in a treebank: with no markers, with this
        script's (without and with --nouns), and with both markers from the
        treebank's own parts of speech, counted as
        french/genders/evaluate.py counts them."""
        genders = {"Masc": "m", "Fem": "f"}
        names = ("no markers", "this script", "with --nouns", "treebank tags")
        stats = {name: Counter() for name in names}
        for text, toks in read_sentences(conllu):
            spans, at = [], 0
            for form, _, _ in toks:
                i = text.find(form, at)
                if i < 0:
                    break
                spans.append((i, i + len(form)))
                at = i + len(form)
            else:
                tags = self.tags(text)
                marked = {"no markers": text, "this script": self.mark(text, tags, False),
                          "with --nouns": self.mark(text, tags, True),
                          "treebank tags": self.mark(text, [(a, b, upos) for (a, b), (_, upos, _) in zip(spans, toks)],
                                                     True)}
                for name, m in marked.items():
                    drawn, n = self.drawn(m), stats[name]
                    n["markers"] += sum(ch in READINGS for ch in m)
                    for (form, upos, feats), (a, b) in zip(toks, spans):
                        last = max((k for k in range(a, b) if text[k] in self.font.LETTERSET), default=None)
                        got = drawn[last] if last is not None and drawn[last] != "." else None
                        gold = genders.get(feats.get("Gender")) if upos == "NOUN" else None
                        if gold:
                            n["nouns"] += 1
                            n["colored"] += got is not None
                            n["right"] += got == gold
                        elif got and upos != "NOUN":
                            n["others"] += 1
                continue
            stats["no markers"]["skipped"] += 1
        nouns = stats["no markers"]["nouns"]
        print(f"{nouns} nouns with a gender in {Path(conllu).name} ({stats['no markers']['skipped']} sentences "
              f"skipped), tagger {self.model} {self.nlp.meta['version']}")
        for name, n in stats.items():
            print(f"  {name:13} nouns colored {n['colored'] / max(1, nouns):.1%}, colored nouns right "
                  f"{n['right'] / max(1, n['colored']):.2%}, all colored words right "
                  f"{n['right'] / max(1, n['colored'] + n['others']):.2%} ({n['others']} others colored), "
                  f"{n['markers']} markers")


def annotator(lang, model=None, nouns=False):
    return GenderAnnotator(model, nouns) if lang == "fr-genders" else Annotator(lang, model)


def insert(text, markers):
    """`text` with each marker of {offset: marker} put in at its offset."""
    out, at = [], 0
    for i in sorted(markers):
        out += [text[at:i], markers[i]]
        at = i
    return "".join(out) + text[at:]


def read_conllu(path):
    """(words, space after each, UPOS) per sentence; multiword tokens are
    left out, so French "du" is "de" "le"."""
    words, spaces, tags = [], [], []
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if not line:
            if words:
                yield words, spaces, tags
            words, spaces, tags = [], [], []
        elif not line.startswith("#"):
            f = line.split("\t")
            if re.fullmatch(r"\d+", f[0]):
                words.append(f[1])
                spaces.append("SpaceAfter=No" not in f[9])
                tags.append(f[3])
    if words:
        yield words, spaces, tags


def read_sentences(path):
    """(text, [(form, UPOS, features)]) per sentence: the words as written,
    so a contraction like "du" is one word, tagged MWT, without features."""
    text, toks, covered = None, [], set()
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if line.startswith("# text = "):
            text = line[len("# text = "):]
        elif not line:
            if text is not None:
                yield text, toks
            text, toks, covered = None, [], set()
        elif not line.startswith("#"):
            f = line.split("\t")
            if "." in f[0]:
                continue
            if "-" in f[0]:
                a, b = map(int, f[0].split("-"))
                covered.update(range(a, b + 1))
                toks.append((f[1], "MWT", {}))
            elif int(f[0]) not in covered:
                toks.append((f[1], f[3], dict(x.split("=", 1) for x in f[5].split("|")) if f[5] != "_" else {}))
    if text is not None:
        yield text, toks


READINGS = set(MARKS.values())


def strip(text):
    return re.sub("[︀︁]", "", text)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("lang", choices=sorted(LANGS))
    ap.add_argument("--model", help=f"a spaCy model (default {', '.join(f'{k}: {v[1]}' for k, v in LANGS.items())})")
    ap.add_argument("--strip", action="store_true", help="remove the markers instead")
    ap.add_argument("--score", metavar="CONLLU", nargs="+", help="score against UD treebanks instead")
    ap.add_argument("--nouns", action="store_true",
                    help="fr-genders: also U+FE00 after a plain word the tagger calls a noun")
    args = ap.parse_args()
    if args.strip:
        sys.stdout.write(strip(sys.stdin.read()))
        return 0
    if args.nouns and args.lang != "fr-genders":
        ap.error("--nouns is for fr-genders")
    marker = annotator(args.lang, args.model, args.nouns)
    if args.score:
        for path in args.score:
            marker.score(path)
        return 0
    sys.stdout.write(marker.annotate(sys.stdin.read()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

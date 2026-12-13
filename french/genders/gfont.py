#!/usr/bin/env python3
"""Compile Fontlex French Genders: French nouns colored by grammatical gender.

    python french/genders/gfont.py --base fonts/NotoSans-Regular.ttf --out build

Masculine nouns are blue and feminine ones red, as in Fontlex German; any
other word, and a noun the font isn't sure of, is drawn as the base font
draws it. A word is letters, and only one written in lowercase letters is
colored: a capital marks a name (Paris, Pierre) more often than a noun. An
apostrophe ends a word (l'été), and so does a hyphen, but a word next to a
hyphen is colored only as part of a listed compound (week-end, chef-d'œuvre)
or before -là and -ci (ce jour-là). The passes:

0. A letter and a reading marker after it, which cmap 14 makes one glyph
   (enfont.marked_letters), back to the two glyphs.
1. Right to left: each word's last letter becomes its "final" variant.
2. Left to right: each word's first letter becomes an "initial" variant that
   records the second letter (or "initial and final", for a one-letter word).
3. A word's initial right after a hyphen, and its final right before one
   (but not before -là or -ci), become "joined" variants, which no word
   rule matches; compound rules do.
4. Cue words (lexicon/cues.tsv), case ignored: a determiner's last letter
   becomes a masculine, feminine or gender-hiding cue (le, la, les, l'),
   and mon/ton/son's a possessive cue; le, la, les, l' and leur right after
   a subject (il la porte) become a pronoun variant instead, which is no cue.
5. A possessive cue becomes a hiding one before a vowel or h (mon amie, son
   histoire), a masculine one otherwise (mon livre).
6. One rule per listed word and compound, lowercase only, from an initial
   letter to a final one, compounds first. A word of words.tsv, a compound,
   or a word of context.tsv of one gender right before U+FE00 (the reading
   marker for a noun) gets its color on its first letter. A word of
   context.tsv gets a mark of the genders it can have instead.
7. A marked word right after a cue and a space (or after l') gets the cue's
   color if it can have that gender; after a hiding cue, if it has one
   gender: la porte, le tour, la tour, les portes, but not les tours.
8. Left to right, the color spreads from a word's first letter to its last.
9. Right to left, a word colored by a cue is drawn plain again if the next
   word is colored by the lists (la première fois: première is an
   adjective), and any colored word if U+FE01 (the reading marker for a
   verb) follows it.
10. The variants that are left go back to plain letters, and colored ones
    to their color.
"""

import argparse
import collections
import sys
from pathlib import Path

import yaml
from fontTools.ttLib.tables import otTables as ot

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "markdown"))
sys.path.insert(0, str(ROOT / "english"))
import fontbuild as fb  # noqa: E402
from enfont import MARKERS, context_subtables, coverage, marked_letters, read_table, record  # noqa: E402

LETTERS = "abcdefghijklmnopqrstuvwxyzàâæçéèêëîïôœùûüÿ"
APOSTROPHES = "'’"
# Where mon, ton and son hide the gender: before a vowel (mon amie) or h
# (son histoire; son héros is masculine, but an h aspiré isn't marked).
VOWELS = set("aeiouyàâæéèêëîïôœùûüÿh")
JOINERS = ("là", "ci")       # ce jour-là, cette fois-ci: the hyphen doesn't join
# A word right after one of these isn't colored, as part of a compound or of
# a web address, a file name or a code: papa66.com, et/ou, 20ans.
LEFT_JOINERS = "-./@_\\0123456789"
ARTICLES = ("le", "la", "les", "leur", "l'")    # pronouns after a subject: il la porte
CUE_KINDS = ("m", "f", "hide", "poss", "subject", "pronoun")
GENDER_ENTRIES = {"m": "masc", "f": "fem"}
PALETTES = yaml.safe_load((HERE / "palette.yaml").read_text())["themes"]     # Fontlex German's blue and red
FAMILY = "Fontlex French Genders"
MARKER_GLYPHS = {f"uni{ord(ch):04X}" for ch in MARKERS.values()}   # empty glyphs, so no font falls back
GENDER_SETS = ("m", "f", "mf")


def extra_letters(cmap):
    """The base font's other letters (á, ñ, ß, ʼ...): they are part of a word,
    so Cristóbal isn't read as a word bal, though no rule matches them."""
    import unicodedata
    french = set(LETTERS + LETTERS.upper())
    return sorted(chr(u) for u in cmap if unicodedata.category(chr(u)).startswith("L") and chr(u) not in french)
SUBTABLE_BYTES = 40000


class Lexicon:
    """lexicon/: words.tsv (form, m or f; compounds too), context.tsv (form,
    m, f or mf) and cues.tsv (word, a kind of CUE_KINDS)."""

    def __init__(self, directory):
        d = Path(directory)
        self.words = read_table(d / "words.tsv", 2)
        self.context = read_table(d / "context.tsv", 2)
        self.cues = read_table(d / "cues.tsv", 2)
        self.compounds = {w: g for w, g in self.words.items() if "-" in w or "'" in w}
        self.subjects = {w for w, k in self.cues.items() if k == "subject"}
        self.pronouns = {tuple(w.split("'")) for w, k in self.cues.items() if k == "pronoun"}   # (l, un)
        self.determiners = {w: k for w, k in self.cues.items() if k in ("m", "f", "hide", "poss")}
        cue_words = {w.rstrip("'") for w in self.cues if self.cues[w] != "pronoun"}
        assert set(self.cues.values()) <= set(CUE_KINDS)
        assert not set(self.words) & set(self.context), "a form is in both lists"
        assert not cue_words & (set(self.words) | set(self.context)), "a cue word is in a list"
        assert all(len(w) > 1 for w in list(self.words) + list(self.context))
        assert all(g in ("m", "f") for g in self.words.values())
        assert all(g in ("m", "f", "mf") for g in self.context.values())
        assert not any("-" in w or "'" in w for w in self.context), "context words are single words"
        assert all(w in self.cues for w in ARTICLES)
        assert all(len(w) > 1 or w == "l'" for w in self.cues)
        assert all(len(p) == 2 and all(p) and p[1] in self.determiners for p in self.pronouns)
        for c in self.compounds:
            parts = c.replace("'", "-").split("-")
            assert all(parts) and not any(p in JOINERS for p in parts[1:]), c
        self.by_start = {}                    # a compound's first part -> compounds, longest first
        for c in sorted(self.compounds, key=len, reverse=True):
            self.by_start.setdefault(tokens(c)[0], []).append(c)


def tokens(text):
    """A compound's or cue's parts: words, and the hyphens and apostrophes
    between and after them (l')."""
    out, word = [], ""
    for ch in text:
        if ch in "-" + APOSTROPHES:
            out += [word, ch]
            word = ""
        else:
            word += ch
    return [t for t in out + [word] if t]


class GenderFont:
    def __init__(self, base):
        self.b = b = fb.FontBuilder(base)
        b.palettes = PALETTES
        cmap = b.font.getBestCmap()
        self.letter = {}                 # French letter glyph -> lowercase letter
        for c in LETTERS:
            for ch in (c, c.upper()):
                self.letter[cmap[ord(ch)]] = c
        self.name = {c: cmap[ord(c)] for c in LETTERS}
        self.plain = sorted(self.letter, key=b.gid)
        self.lower = [self.name[c] for c in LETTERS]
        self.extra = sorted({cmap[ord(c)] for c in extra_letters(cmap)} - set(self.letter), key=b.gid)
        self.apostrophes = [cmap[ord(c)] for c in APOSTROPHES]
        self.space, self.hyphen = cmap[ord(" ")], cmap[ord("-")]
        self.joiners = [cmap[ord(c)] for c in LEFT_JOINERS]
        self.marker = {}
        for kind, ch in MARKERS.items():
            self.marker[kind] = f"uni{ord(ch):04X}"
            b.add_base_glyph(self.marker[kind], ord(ch), 0)
        self.split = marked_letters(b, LETTERS + LETTERS.upper(), self.marker)
        self.form = {}                   # (glyph, tag) -> variant
        self._base = {}
        for g in self.plain:
            for tag in ["F", "IF", "HI", "HF"] + [f"I:{y}" for y in LETTERS]:
                self.variant(g, tag)
        for g in self.lower:
            for tag in ["K" + s for s in GENDER_SETS] + ["Am", "Af", "Cm", "Cf", "R"]:
                self.variant(g, tag)
        self.colored = {}                # (glyph, m|f) -> the glyph drawn in that gender's color
        for g in self.lower:
            for gender, entry in GENDER_ENTRIES.items():
                name = b.composite(f"{g}.{entry}", [(g, 0, 0)], b.advance(g))
                b.colr[name] = [(g, entry)]
                b.alias.setdefault(g, []).append(name)      # kerned as the letter is
                self.colored[(g, gender)] = name

    def variant(self, g, tag):
        """The variant of glyph g for `tag` (made on first use): the same
        drawing, another glyph id for the lookups to tell apart."""
        if (g, tag) not in self.form:
            t = tag if ":" not in tag else tag[0] + "_" + self.name[tag[2:]]
            self.form[(g, tag)] = self.b.composite(f"{g}.v_{t}", [(g, 0, 0)], self.b.advance(g))
            self.b.alias.setdefault(g, []).append(self.form[(g, tag)])
        return self.form[(g, tag)]

    def forms(self, glyphs, *tags):
        return [self.form[(g, t)] for g in glyphs for t in tags if (g, t) in self.form]

    def of_letters(self, cs):
        return [g for g in self.plain if self.letter[g] in cs]

    def keys(self, text):
        """The class keys of a word's or compound's characters: a part's
        first letter is its initial (keyed by the second letter), or a
        joined initial after a hyphen; its last letter its final, or a joined
        final before a hyphen; a one-letter part is both at once."""
        out, parts = [], tokens(text)
        for k, t in enumerate(parts):
            if t == "-":
                out.append(("hyphen",))
            elif t in APOSTROPHES:
                out.append(("apostrophe",))
            elif len(t) == 1:
                out.append(("IF", t))
            else:
                after_hyphen = k > 0 and parts[k - 1] == "-"
                before_hyphen = k + 1 < len(parts) and parts[k + 1] == "-"
                out.append(("HI", t[0]) if after_hyphen else ("I", t[0], t[1]))
                out += [("mid", c) for c in t[1:-1]]
                out.append(("HF", t[-1]) if before_hyphen else ("F", t[-1]))
        return out

    def build(self, lex):
        b, gid = self.b, self.b.gid
        lookups, top = [], []

        def add(lk, is_top=True):
            lookups.append(lk)
            if is_top:
                top.append(len(lookups) - 1)
            return len(lookups) - 1

        def single(mapping):
            return add(fb.lookup(1, [fb.single(mapping)]), is_top=False)

        def chain3(behind, inputs, ahead, records):
            st = ot.ChainContextSubst()
            st.Format = 3
            st.BacktrackCoverage = [coverage(c, gid) for c in behind]
            st.InputCoverage = [coverage(c, gid) for c in inputs]
            st.LookAheadCoverage = [coverage(c, gid) for c in ahead]
            st.BacktrackGlyphCount, st.InputGlyphCount, st.LookAheadGlyphCount = len(behind), len(inputs), len(ahead)
            st.SubstLookupRecord, st.SubstCount = records, len(records)
            return st

        def reverse(cov, ahead, to):
            st = ot.ReverseChainSingleSubst()
            st.Format = 1
            st.Coverage = coverage(cov, gid)
            st.BacktrackCoverage = []
            st.LookAheadCoverage = [coverage(c, gid) for c in ahead]
            st.Substitute = [to(g) for g in st.Coverage.glyphs]
            return st

        letters, lower = self.plain, self.lower
        F = self.forms(letters, "F")
        IF = self.forms(letters, "IF")
        initials = self.forms(letters, *[f"I:{y}" for y in LETTERS])
        # 0. A letter and a reading marker, one glyph by cmap 14, back to two.
        add(fb.lookup(2, [fb.multiple(self.split)]))
        # 1. Final letters, right to left: a letter followed by a letter stays.
        add(fb.lookup(8, [reverse(letters, [letters + F + self.extra], lambda g: g),
                          reverse(letters, [], lambda g: self.form[(g, "F")])]))
        # 2. Initial letters, left to right, keyed by what follows.
        to_initial = {y: single({g: self.form[(g, f"I:{y}")] for g in letters}) for y in LETTERS}
        to_single = single({self.form[(g, "F")]: self.form[(g, "IF")] for g in letters})
        subtables = [chain3([letters + F + IF + initials + self.extra], [letters + F], [], []),
                     chain3([], [F], [], [record(0, to_single)])]
        for y in LETTERS:
            same = self.of_letters(y)
            subtables.append(chain3([], [letters], [same + self.forms(same, "F")], [record(0, to_initial[y])]))
        add(fb.lookup(6, subtables))
        # 3. Joined words: a final before a hyphen, but not before -là or -ci;
        # then an initial after a hyphen or another left joiner.
        to_hf = single({self.form[(g, "F")]: self.form[(g, "HF")] for g in letters})
        subtables = []
        for first, second in JOINERS:
            subtables.append(chain3([], [F], [[self.hyphen], self.forms(self.of_letters(first), f"I:{second}"),
                                              self.forms(self.of_letters(second), "F")], []))
        subtables.append(chain3([], [F], [[self.hyphen]], [record(0, to_hf)]))
        add(fb.lookup(6, subtables))
        to_hi = single({self.form[(g, f"I:{y}")]: self.form[(g, "HI")] for g in letters for y in LETTERS})
        add(fb.lookup(6, [chain3([self.joiners], [initials], [], [record(0, to_hi)])]))

        def class_def(case_sensitive, kinds):
            """Classes for format 2 rules over the keys keys() gives."""
            klass, classes = {}, {}

            def class_of(key):
                return classes.setdefault(key, len(classes) + 1)
            for g in (lower if case_sensitive else letters):
                c = self.letter[g]
                klass[g] = class_of(("mid", c))
                for (g2, tag), v in self.form.items():
                    if g2 != g:
                        continue
                    if tag.startswith("I:"):
                        klass[v] = class_of(("I", c, tag[2:]))
                    elif tag in kinds:
                        klass[v] = class_of((tag, c))
                    elif tag in ("IFH", "IFP") and "IF" in kinds and case_sensitive:
                        klass[v] = class_of(("IF", c))   # the l of l' in a compound: bernard-l'ermite
            for g in self.apostrophes:
                klass[g] = class_of(("apostrophe",))
            klass[self.hyphen] = class_of(("hyphen",))
            klass[self.space] = class_of(("space",))
            klass[self.marker["noun"]] = class_of(("noun",))
            cd = ot.ClassDef()
            cd.classDefs = klass
            return cd, klass, classes

        def context_rule(classes, keys, records):
            r = ot.SubClassRule()
            r.Class = [classes[k] for k in keys[1:]]
            r.GlyphCount = len(keys)
            r.SubstLookupRecord, r.SubstCount = records, len(records)
            return classes[keys[0]], r

        def last_letter(keys):
            return max(i for i, k in enumerate(keys) if k[0] in ("F", "IF"))
        # 4. Cues, case ignored.
        cue_forms = {"m": "FM", "f": "FF", "hide": "FH", "poss": "FS", "pronoun": "FP"}
        cue_glyph = {}
        for word, kind in list(lex.determiners.items()) + [(a, "pronoun") for a in ARTICLES] + \
                [(p[1], "pronoun") for p in lex.pronouns]:
            w = word.rstrip("'")
            for g in self.of_letters(w[-1]):
                src = self.form[(g, "IF" if len(w) == 1 else "F")]
                cue_glyph[(src, kind)] = self.variant(g, ("I" if len(w) == 1 else "") + cue_forms[kind])
        to_cue = {kind: single({src: v for (src, k), v in cue_glyph.items() if k == kind}) for kind in cue_forms}
        cd, klass, classes = class_def(False, ("F", "IF"))
        rules, count = {}, collections.Counter()

        def cue_rule(keys, at, kind):
            k, r = context_rule(classes, keys, [record(at, to_cue[kind])])
            rules.setdefault(k, []).append(r)
            count["cue rules"] += 1
        for first, second in sorted(lex.pronouns):
            keys = self.keys(first + "'" + second)
            cue_rule(keys, last_letter(keys), "pronoun")
        for subject in sorted(lex.subjects):
            for article in ARTICLES:
                keys = self.keys(subject) + [("space",)] + self.keys(article)
                cue_rule(keys, last_letter(keys), "pronoun")
        for word, kind in sorted(lex.determiners.items()):
            keys = self.keys(word)
            cue_rule(keys, last_letter(keys), kind)
        add(fb.lookup(5, context_subtables(rules, cd, klass, classes, gid)))
        # 5. mon, ton, son: hiding before a vowel or h, masculine before anything else.
        fs = [v for (src, k), v in cue_glyph.items() if k == "poss"]
        fh = {v: cue_glyph.get((src, "hide")) or self.variant(self.base_of(v), "FH") for (src, k), v in cue_glyph.items()
              if k == "poss"}
        fm = {v: cue_glyph.get((src, "m")) or self.variant(self.base_of(v), "FM") for (src, k), v in cue_glyph.items()
              if k == "poss"}
        vowels = self.of_letters(VOWELS)
        add(fb.lookup(6, [chain3([], [fs], [[self.space], self.forms(vowels, "IF", *[f"I:{y}" for y in LETTERS])],
                                 [record(0, single(fh))]),
                          chain3([], [fs], [], [record(0, single(fm))])]))
        # 6. Words and compounds, lowercase: a color on the first letter, or
        # the genders a context word can have.
        to_a = {g: single({src: self.form[(base, "A" + g)] for base in lower
                           for src in self.forms([base], "IF", "IFH", "IFP", "HI", *[f"I:{y}" for y in LETTERS])})
                for g in ("m", "f")}
        to_k = {s: single({src: self.form[(base, "K" + s)] for base in lower
                           for src in self.forms([base], *[f"I:{y}" for y in LETTERS])}) for s in GENDER_SETS}
        cd, klass, classes = class_def(True, ("F", "IF", "HI", "HF"))
        rules = {}

        def word_rule(keys, records):
            k, r = context_rule(classes, keys, records)
            rules.setdefault(k, []).append(r)
            count["word rules"] += 1
        for text, g in sorted(lex.compounds.items(), key=lambda kv: (-len(kv[0]), kv[0])):
            keys = self.keys(text)
            starts = [i for i, k in enumerate(keys) if k[0] in ("I", "HI", "IF")]
            word_rule(keys, [record(i, to_a[g]) for i in starts])
        for w, gs in sorted(lex.context.items()):
            if len(gs) == 1:
                word_rule(self.keys(w) + [("noun",)], [record(0, to_a[gs])])
        for w, g in sorted(lex.words.items()):
            if w not in lex.compounds:
                word_rule(self.keys(w), [record(0, to_a[g])])
        for w, gs in sorted(lex.context.items()):
            word_rule(self.keys(w), [record(0, to_k[gs])])
        add(fb.lookup(5, context_subtables(rules, cd, klass, classes, gid)))
        # 7. A context word after a cue and a space, or after l'.
        K = {s: self.forms(lower, "K" + s) for s in GENDER_SETS}
        cue_of = {kind: [v for (src, k), v in cue_glyph.items() if k == kind] + [fm[v] if kind == "m" else fh[v]
                         for v in fs if kind in ("m", "hide")] for kind in ("m", "f", "hide")}
        elided = [v for (src, k), v in cue_glyph.items() if k == "hide" and src in IF]
        to_c = {"m": single({self.form[(g, k)]: self.form[(g, "Cm")] for g in lower for k in ("Km", "Kmf")}),
                "f": single({self.form[(g, k)]: self.form[(g, "Cf")] for g in lower for k in ("Kf", "Kmf")}),
                "own": single({self.form[(g, "K" + s)]: self.form[(g, "C" + s)] for g in lower for s in "mf"})}
        add(fb.lookup(6, [
            chain3([[self.space], sorted(set(cue_of["m"]))], [K["m"] + K["mf"]], [], [record(0, to_c["m"])]),
            chain3([[self.space], sorted(set(cue_of["f"]))], [K["f"] + K["mf"]], [], [record(0, to_c["f"])]),
            chain3([[self.space], sorted(set(cue_of["hide"]) - set(elided))], [K["m"] + K["f"]], [],
                   [record(0, to_c["own"])]),
            chain3([self.apostrophes, elided], [K["m"] + K["f"]], [], [record(0, to_c["own"])]),
        ]))
        # 8. The color spreads, left to right, from a word's first letter.
        spread = lower + self.forms(lower, "F", "HF")
        subtables = []
        for tag in ("Am", "Af", "Cm", "Cf"):
            to = single({src: self.form[(self.base_of(src), tag)] for src in spread})
            subtables.append(chain3([self.forms(lower, tag)], [spread], [], [record(0, to)]))
        add(fb.lookup(6, subtables))
        # 9. Right to left, back to plain: a word colored by a cue before a
        # space and a word colored by the lists; any colored word before the
        # marker for a verb, and the rest of a word whose end went back.
        colored = self.forms(lower, "Am", "Af", "Cm", "Cf")
        by_cue = self.forms(lower, "Cm", "Cf")
        reverted = self.forms(lower, "R")

        def to_r(g):
            return self.form[(self.base_of(g), "R")]
        add(fb.lookup(8, [reverse(colored, [[self.marker["verb"]]], to_r),
                          reverse(colored, [reverted], to_r),
                          reverse(colored, [[self.hyphen] + self.apostrophes, reverted], to_r),
                          reverse(by_cue, [[self.space], self.forms(lower, "Am", "Af")], to_r)]))
        # 10. Colored glyphs to their color, every other variant back to its letter.
        final = {}
        for (g, tag), v in self.form.items():
            final[v] = self.colored[(g, tag[1])] if tag in ("Am", "Af", "Cm", "Cf") else g
        add(fb.lookup(1, [fb.single(final)]))
        gsub = fb.build_gsub(lookups, top=top, unwrapped=(8,))
        font = b.finish(gsub, family=FAMILY)
        plain, wrapped = fb.reverse_chaining(font)
        assert wrapped == 0, "a reverse chaining lookup went inside an Extension one: DirectWrite would skip it"
        return font, ", ".join(f"{v:,} {k}" for k, v in count.items())

    def base_of(self, v):
        """The letter a variant (or the letter itself) is drawn as."""
        if v in self.letter:
            return v
        if len(self._base) != len(self.form):
            self._base = {w: g for (g, _), w in self.form.items()}
        return self._base[v]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", required=True)
    ap.add_argument("--lexicon", default=str(HERE / "lexicon"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    lex = Lexicon(args.lexicon)
    font, stats = GenderFont(args.base).build(lex)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "Fontlex-French-Genders.ttf"
    font.save(path)
    font.flavor = "woff2"
    font.save(path.with_suffix(".woff2"))
    print(f"wrote {path} and .woff2: {len(lex.words) - len(lex.compounds)} words and {len(lex.compounds)} "
          f"compounds colored anywhere, {len(lex.context)} after a determiner, {stats}, "
          f"{len(font.getGlyphOrder())} glyphs, {path.with_suffix('.woff2').stat().st_size // 1024} KB as WOFF2")
    return 0


if __name__ == "__main__":
    sys.exit(main())

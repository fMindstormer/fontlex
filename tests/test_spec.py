"""Unit tests for spec loading, the reference lexer and compiler errors.

    python -m unittest discover tests
"""

import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fontlex import (UNMATCHED, Model, SpecError, _expand_class, compile_font, load_spec,  # noqa: E402
                     syllable_breaks)
from fontTools.ttLib import TTFont  # noqa: E402

BASE = ROOT / "fonts" / "JetBrainsMono-Regular.ttf"
CMAP = TTFont(BASE).getBestCmap()

MINIMAL = {
    "name": "Fontlex Test",
    "classes": {"letter": "a-z", "dq": '"'},
    "states": {
        "code": {"default": "code", "on": {"letter": "ident", "dq": "str"}},
        "ident": {"on": {"letter": "ident"}, "like": "code"},
        "str": {"token": "string", "on": {"dq": "str_end"}, "default": "str"},
        "str_end": {"token": "string", "like": "code"},
    },
    "words": {"state": "ident", "sets": {"keyword": ["if"]}},
    "themes": {"light": {"string": "#3E7D1A", "keyword": "#8E3FB8"}},
}


# German-like: capitalized words, colored by listed words and endings.
NOUNS = {
    "name": "Fontlex Test Nouns",
    "classes": {"upper": "A-Z", "lower": "a-z"},
    "start": "text",      # (yaml.safe_dump sorts keys, so the first state isn't text)
    "states": {
        "text": {"default": "text", "on": {"upper": "noun", "lower": "word"}},
        "noun": {"on": {"upper": "noun", "lower": "noun"}, "like": "text"},
        "word": {"on": {"upper": "word", "lower": "word"}, "like": "text"},
    },
    "words": {"state": "noun", "sets": {"masc": ["Sprung"], "none": ["Die"]}},
    "suffixes": {"state": "noun", "sets": {"fem": ["ung"], "neut": ["chen", "Ei"]}},
    "themes": {"light": {"masc": "#2E6FBF", "fem": "#C0392B", "neut": "#2E8B57"}},
}


def load(raw):
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        yaml.safe_dump(raw, f)
    try:
        return load_spec(f.name)
    finally:
        Path(f.name).unlink()


def changed(**states):
    """MINIMAL with some states replaced (None deletes one)."""
    raw = yaml.safe_load(yaml.safe_dump(MINIMAL))
    for name, st in states.items():
        if st is None:
            del raw["states"][name]
        else:
            raw["states"][name] = st
    return raw


class SpecErrors(unittest.TestCase):
    def assertSpecError(self, raw, fragment):
        with self.assertRaises(SpecError) as cm:
            load(raw)
        self.assertIn(fragment, str(cm.exception))

    def test_not_a_mapping(self):
        self.assertSpecError(["a"], "must be a mapping")

    def test_no_states(self):
        self.assertSpecError({"states": {}}, "no states")

    def test_other_is_implicit(self):
        self.assertSpecError({**MINIMAL, "classes": {"other": "x"}}, "implicit")

    def test_bad_range(self):
        self.assertSpecError({**MINIMAL, "classes": {"letter": "z-a"}}, "bad range")

    def test_unknown_start(self):
        self.assertSpecError({**MINIMAL, "start": "nope"}, "start state")

    def test_unknown_key(self):
        self.assertSpecError(changed(ident={"on": {"letter": "ident"}, "like": "code", "colour": 1}),
                             "unknown key")

    def test_unknown_class(self):
        self.assertSpecError(changed(ident={"on": {"digit": "ident"}, "like": "code"}), "unknown class")

    def test_unknown_target(self):
        self.assertSpecError(changed(ident={"on": {"letter": "nope"}, "like": "code"}), "unknown target")

    def test_default_not_a_state(self):
        self.assertSpecError(changed(str={"token": "string", "default": "nope"}), "is not a state")

    def test_missing_transition(self):
        self.assertSpecError(changed(ident={"on": {"letter": "ident"}}), "no transition")

    def test_like_cycle(self):
        self.assertSpecError(changed(code={"like": "ident"}, ident={"like": "code"}), "cycle")

    def test_bad_state_name(self):
        raw = changed()
        raw["states"]["bad-name"] = {"default": "code"}
        self.assertSpecError(raw, "must be [A-Za-z0-9_]+")

    def test_word_state_must_exist(self):
        self.assertSpecError({**MINIMAL, "words": {"state": "nope", "sets": {"k": ["if"]}}},
                             "words.state must name a state")

    def test_word_state_not_start(self):
        self.assertSpecError({**MINIMAL, "words": {"state": "code", "sets": {"k": ["if"]}}},
                             "can't be the start state")

    def test_bad_lookahead(self):
        self.assertSpecError(changed(str={"token": "string", "default": "str", "lookahead": {"nope": "str"}}),
                             "must name two states")

    def test_example_length(self):
        self.assertSpecError({**MINIMAL, "examples": {"legend": {".": None}, "cases": [["ab", "."]]}},
                             "1 codes for 2 characters")

    def test_example_legend(self):
        self.assertSpecError({**MINIMAL, "examples": {"legend": {".": None}, "cases": [["ab", ".x"]]}},
                             "not in legend")

    def test_suffix_state_must_exist(self):
        raw = {**NOUNS, "suffixes": {"state": "nope", "sets": {"fem": ["ung"]}}}
        self.assertSpecError(raw, "suffixes.state must name a state")

    def test_suffix_state_not_start(self):
        raw = {**NOUNS, "suffixes": {"state": "text", "sets": {"fem": ["ung"]}}}
        self.assertSpecError(raw, "can't be the start state")

    def test_suffix_state_matches_words(self):
        raw = {**NOUNS, "suffixes": {"state": "word", "sets": {"fem": ["ung"]}}}
        self.assertSpecError(raw, "suffixes.state must be the same as words.state")

    def test_example_unknown_token(self):
        self.assertSpecError({**MINIMAL, "examples": {"legend": {".": None, "z": "zzz"}, "cases": [["a", "z"]]}},
                             "unknown tokens")


class Lexer(unittest.TestCase):
    def test_expand_class(self):
        self.assertEqual(_expand_class("a-c_"), ["a", "b", "c", "_"])
        self.assertEqual(_expand_class("-a"), ["-", "a"])

    def test_tokens_and_words(self):
        m = Model(load(MINIMAL), CMAP)
        self.assertEqual(m.tokens('if "x" iff'),
                         ["keyword", "keyword", None, "string", "string", "string", None, None, None, None])

    def test_unknown_character_resets(self):
        m = Model(load(MINIMAL), CMAP)
        # U+4E2D isn't in the font: the string ends there, as it does where a
        # fallback font draws it.
        self.assertEqual([st for st, _ in m.lex('"a\u4e2db')], ["str", "str", None, "ident"])

    def test_characters_drawn_another_way(self):
        from test_fontlex import CoreText, HarfBuzz
        m = Model(load(MINIMAL), CMAP)

        def lexed(shaper, text, cmap=CMAP):
            d = shaper.drawn(text, cmap)
            model = m if cmap is CMAP else Model(load(MINIMAL), cmap)
            return [(st, ws) for st, ws in model.lex(d.text, d.missing, d.skip)]

        def states(shaper, text, cmap=CMAP):
            return [st for st, _ in lexed(shaper, text, cmap)]
        s, end = "str", "str_end"
        # A space the font lacks (U+3000): HarfBuzz draws the font's space, so a
        # string goes on; Core Text draws it from another font, a new run.
        self.assertEqual(states(HarfBuzz, '"a\u3000b"'), [s] * 4 + [end])
        self.assertEqual(states(CoreText, '"a\u3000b"'), [s, s, None, "ident", s])
        # U+2011, which the font lacks, is drawn as U+2010 by both.
        for shaper in (HarfBuzz, CoreText):
            self.assertEqual(states(shaper, '"a\u2011b"'), [s] * 4 + [end])
        # Lacking U+2010 as well, HarfBuzz draws .notdef, which ends the string,
        # and Core Text a hyphen-minus, which doesn't.
        bare = {c: g for c, g in CMAP.items() if c != 0x2010}
        self.assertEqual(states(HarfBuzz, '"a\u2011b"', bare), [s, s, None, "ident", s])
        self.assertEqual(states(CoreText, '"a\u2011b"', bare), [s] * 4 + [end])
        # A variation selector or a word joiner the font lacks: both pass over
        # it, so an identifier goes on, and a listed word is still found.
        for shaper in (HarfBuzz, CoreText):
            for mark in ("\ufe0f", "\u2060"):
                self.assertEqual(lexed(shaper, f"i{mark}f x"),
                                 [("ident", "keyword"), (None, None), ("ident", "keyword"), ("code", None),
                                  ("ident", None)])
        # An ideographic character still ends the string in both.
        for shaper in (HarfBuzz, CoreText):
            self.assertEqual(states(shaper, '"a\u4e2db'), [s, s, None, "ident"])

    def test_hand_cases_modeled(self):
        # The checks give the hand-written cases to every shaper unfiltered,
        # so each must say how it draws the characters JetBrains Mono lacks.
        from test_fontlex import HAND_CASES, SHAPERS
        cmap = TTFont(ROOT / "fonts" / "JetBrainsMono-Regular.ttf").getBestCmap()
        for name, shaper in SHAPERS.items():
            for text in HAND_CASES:
                self.assertIsNotNone(shaper.drawn(text, cmap), f"{name}: {text!r}")

    def test_lookahead(self):
        raw = changed(code={"default": "code", "on": {"letter": "ident", "dq": "q"}},
                      q={"default": "code", "on": {"dq": "str"}, "lookahead": {"str": "str"}})
        m = Model(load(raw), CMAP)
        # The first quote is in state q; once the next glyph is in str, it is
        # redrawn as str. Followed by anything else, it stays q.
        self.assertEqual([st for st, _ in m.lex('""')], ["str", "str"])
        self.assertEqual([st for st, _ in m.lex('"x')], ["q", "code"])

    def test_bundled_specs_examples(self):
        for name in ("python", "javascript"):
            spec = load_spec(ROOT / "specs" / f"{name}.yaml")
            m = Model(spec, CMAP)
            self.assertTrue(spec.examples, name)
            for text, expected in spec.examples:
                self.assertEqual(m.tokens(text), expected, f"{name}: {text!r}")


class Suffixes(unittest.TestCase):
    def sets(self, text):
        m = Model(load(NOUNS), CMAP)
        return [ws for _, ws in m.lex(text)]

    def test_longest_ending_colors_the_whole_word(self):
        self.assertEqual(self.sets("Zeitung"), ["fem"] * 7)
        self.assertEqual(self.sets("Maedchen"), ["neut"] * 8)

    def test_listed_word_wins(self):
        self.assertEqual(self.sets("Sprung"), ["masc"] * 6)
        self.assertEqual(self.sets("Die Zeitung")[:3], ["none"] * 3)

    def test_word_matches_only_a_whole_word(self):
        # "Sprung" is listed, but "AbSprung" is a different word: its ending decides.
        self.assertEqual(self.sets("AbSprung"), ["fem"] * 8)

    def test_ending_can_be_the_whole_word(self):
        self.assertEqual(self.sets("Ei"), ["neut"] * 2)

    def test_lowercase_words_are_left_alone(self):
        self.assertEqual(self.sets("ungenau"), [None] * 7)


# Syllables from a few Liang patterns, one of each kind the compiler handles:
# inside a word (a1ba), before any letter (1na), after any letter (an1),
# anchored at a word's start (.ki2n) and end (ka1n.).
SYLLABLE_PATTERNS = "a1ba 1na an1 .ki2n ka1n. b1b"


def syllable_spec(d, min_left=2, **extra):
    Path(d, "p.txt").write_text(SYLLABLE_PATTERNS + "\n", encoding="utf-8")
    raw = {"name": "Fontlex Test Syllables", "classes": {"letter": "a-zA-Z"}, "start": "text",
           "states": {"text": {"default": "text"}},
           "syllables": {"letters": ["letter"], "patterns": ["p.txt"], "min_left": min_left,
                         "min_right": 2, "colors": ["s1", "s2"]},
           "themes": {"light": {"s1": "#2E6FBF", "s2": "#C0392B"}}, **extra}
    Path(d, "spec.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    return load_spec(Path(d, "spec.yaml"))


class Syllables(unittest.TestCase):
    def test_liang_highest_level_wins(self):
        pats = {"ab": [0, 1, 0], "abc": [0, 2, 0, 0]}
        self.assertEqual(syllable_breaks("abc", pats, 3), [])      # 2 beats 1: no break
        self.assertEqual(syllable_breaks("abd", pats, 3), [1])

    def test_edge_minimums(self):
        with tempfile.TemporaryDirectory() as d:
            spec = syllable_spec(d)
            m = Model(spec, CMAP)
            # "baba": a1ba breaks b-a|ba; min_left/right forbid b|aba and bab|a.
            self.assertEqual([s for _, s in m.lex("baba")], ["s1", "s1", "s2", "s2"])
            spec1 = syllable_spec(d, min_left=1)
            self.assertEqual(syllable_breaks("ana", spec1.syllables.patterns, spec1.syllables.longest), [1])

    def test_errors(self):
        with tempfile.TemporaryDirectory() as d:
            syllable_spec(d)
            good = yaml.safe_load(Path(d, "spec.yaml").read_text())
            for change, fragment in (({"letters": ["nope"]}, "unknown classes"),
                                     ({"colors": ["one"]}, "at least two colors"),
                                     ({"min_left": 3}, "must be 1 or 2"),
                                     ({"patterns": ["missing.txt"]}, "can't read")):
                spec_raw = yaml.safe_load(yaml.safe_dump(good))
                spec_raw["syllables"].update(change)
                Path(d, "bad.yaml").write_text(yaml.safe_dump(spec_raw), encoding="utf-8")
                with self.assertRaises(SpecError) as cm:
                    load_spec(Path(d, "bad.yaml"))
                self.assertIn(fragment, str(cm.exception))
            spec_raw = yaml.safe_load(yaml.safe_dump(good))
            spec_raw["states"]["other"] = {"default": "text"}
            Path(d, "bad.yaml").write_text(yaml.safe_dump(spec_raw), encoding="utf-8")
            with self.assertRaises(SpecError) as cm:
                load_spec(Path(d, "bad.yaml"))
            self.assertIn("one state", str(cm.exception))

    def test_compile_and_verify(self):
        from test_fontlex import SHAPERS, verify
        import io
        with tempfile.TemporaryDirectory() as d:
            spec = syllable_spec(d)
            res = compile_font(spec, BASE, unicodes=list(range(0x20, 0x7F)))
            self.assertEqual(res.stats["lex_rules"], 0)     # a one-state lexer has no rules
            buf = io.BytesIO()
            res.font.save(buf)
            data = buf.getvalue()
            results = verify(spec, data, BASE, n=500, log=lambda *a: None)
            for label, (passed, total) in results.items():
                self.assertEqual(passed, total, label)
            order = TTFont(io.BytesIO(data)).getGlyphOrder()
            m = Model(spec, CMAP)
            text = "Banane Kinkan ababab Abba"
            glyphs, _ = SHAPERS["harfbuzz"](data).shape(text)
            got = [order[g].split(".lxw_")[1] if ".lxw_" in order[g] else None for g, *_ in glyphs]
            self.assertEqual(got, [s for _, s in m.lex(text)])
            self.assertIn("s2", got)


class ListFiles(unittest.TestCase):
    def test_first_listing_wins(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "over.tsv").write_text("# overrides\nHaus\tnone\nTag\tmasc\n", encoding="utf-8")
            Path(d, "learned.tsv").write_text("Tag\tfem\nHaus\tneut\nBaum\tmasc\n", encoding="utf-8")
            raw = changed()
            raw["words"] = {"state": "ident", "sets": {"keyword": ["if"]},
                            "files": ["over.tsv", "learned.tsv"]}
            spec_path = Path(d, "spec.yaml")
            spec_path.write_text(yaml.safe_dump(raw), encoding="utf-8")
            spec = load_spec(spec_path)
        listed = {w: k for k, ws in spec.word_sets for w in ws}
        self.assertEqual(listed, {"if": "keyword", "Haus": "none", "Tag": "masc", "Baum": "masc"})

    def test_bad_line(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "bad.tsv").write_text("no tab here\n", encoding="utf-8")
            raw = {**MINIMAL, "words": {"state": "ident", "files": ["bad.tsv"]}}
            Path(d, "spec.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
            with self.assertRaises(SpecError) as cm:
                load_spec(Path(d, "spec.yaml"))
        self.assertIn("bad.tsv:1: expected entry<TAB>set", str(cm.exception))


class Compiler(unittest.TestCase):
    def test_glyph_limit(self):
        raw = changed()
        # 60 string-like states that any character can enter: 60 x 1,363 glyphs.
        for i in range(60):
            raw["states"][f"s{i}"] = {"token": "string", "default": f"s{(i + 1) % 60}"}
        raw["states"]["code"]["on"]["dq"] = "s0"
        with self.assertRaises(SpecError) as cm:
            compile_font(load(raw), BASE)
        self.assertIn("65535 limit", str(cm.exception))

    def test_compile_and_verify_suffixes(self):
        from test_fontlex import SHAPERS, verify
        spec = load(NOUNS)
        res = compile_font(spec, BASE, unicodes=list(range(0x20, 0x7F)))
        self.assertEqual((res.stats["words"], res.stats["suffixes"]), (2, 3))
        import io
        buf = io.BytesIO()
        res.font.save(buf)
        results = verify(spec, buf.getvalue(), BASE, n=300, log=lambda *a: None)
        for label, (passed, total) in results.items():
            self.assertEqual(passed, total, label)
        # And the shaped font itself, on the cases above.
        order = TTFont(io.BytesIO(buf.getvalue())).getGlyphOrder()
        glyphs, _ = SHAPERS["harfbuzz"](buf.getvalue()).shape("Die Zeitung AbSprung Sprung Ei")
        sets = "".join({"masc": "m", "fem": "f", "neut": "n", "none": "_"}[order[g].split(".lxw_")[1]]
                       if ".lxw_" in order[g] else "." for g, *_ in glyphs)
        self.assertEqual(sets, "___.fffffff.ffffffff.mmmmmm.nn")

    def test_compile_and_verify_minimal(self):
        from test_fontlex import verify
        spec = load(MINIMAL)
        res = compile_font(spec, BASE, unicodes=list(range(0x20, 0x7F)))
        self.assertEqual(res.stats["words"], 1)
        import io
        buf = io.BytesIO()
        res.font.save(buf)
        results = verify(spec, buf.getvalue(), BASE, n=300, log=lambda *a: None)
        for label, (passed, total) in results.items():
            self.assertEqual(passed, total, label)



BRACKETS = {**MINIMAL, "brackets": {"pairs": ["()", "[]"], "depth": ["b1", "b2"], "unmatched": "bad",
                                    "rounds": 3}}
BRACKETS["themes"] = {"light": {**MINIMAL["themes"]["light"], "b1": "#0431FA", "b2": "#319331", "bad": "#E51400"}}


def stack_brackets(text, pairs, colors):
    """Brackets the slow way, with a stack: a closer pairs with the opener
    on top if it's of its kind; otherwise it's unmatched, and so is every
    opener on the stack, since nothing can pair across it."""
    openers, closers = "".join(p[0] for p in pairs), "".join(p[1] for p in pairs)
    out, stack, paired = [None] * len(text), [], []
    for i, ch in enumerate(text):
        if ch in openers:
            stack.append(i)
        elif ch in closers:
            if stack and openers.index(text[stack[-1]]) == closers.index(ch):
                paired.append((stack.pop(), i))
            else:
                for j in stack + [i]:
                    out[j] = UNMATCHED
                stack = []
    for j in stack:
        out[j] = UNMATCHED
    for o, c in paired:
        depth = sum(1 for a, b in paired if a < o and c < b)
        out[o] = out[c] = depth % colors
    return out


class Brackets(unittest.TestCase):
    def test_errors(self):
        for brackets, fragment in [
            ({"pairs": ["()"], "depth": []}, "brackets.depth"),
            ({"pairs": ["("], "depth": ["b1"]}, "brackets.pairs"),
            ({"pairs": ["()", "(]"], "depth": ["b1"]}, "two pairs"),
            ({"pairs": ["()"], "depth": ["b1"], "rounds": 0}, "brackets.rounds"),
            ({"pairs": ["()"], "depth": ["b1"], "states": ["nowhere"]}, "brackets.states"),
            ({"pairs": ["()"], "depth": ["b1"], "colour": "x"}, "unknown key"),
        ]:
            with self.subTest(fragment), self.assertRaises(SpecError) as cm:
                load({**MINIMAL, "brackets": brackets})
            self.assertIn(fragment, str(cm.exception))

    def test_counted_states(self):
        spec = load(BRACKETS)
        self.assertEqual(sorted(spec.bracket_states), ["code", "ident"])     # the states with no token
        m = Model(spec, CMAP)
        self.assertEqual(m.brackets('(a)"(b)"[c]'), [0, None, 0] + [None] * 5 + [0, None, 0])

    def test_kinds_and_unmatched(self):
        m = Model(load(BRACKETS), CMAP)
        x = UNMATCHED
        for text, want in [("([])", [0, 1, 1, 0]), ("([)]", [x] * 4), (")(", [x, x]), ("(()", [x, 0, 0]),
                           ("())", [0, 0, x]), ("[(])", [x] * 4), ("(a](b)", [x, None, x, 0, None, 0]),
                           ("((([x])))", [x, 0, 1, 0, None, 0, 1, 0, x])]:   # 4 deep: past 3 rounds
            self.assertEqual(m.brackets(text), want, text)

    def test_matches_a_stack_within_the_rounds(self):
        import random
        rng = random.Random(5)
        spec = load(BRACKETS)
        spec.brackets.rounds = 40
        m = Model(spec, CMAP)
        for _ in range(3000):
            text = "".join(rng.choice("()[]a") for _ in range(rng.randint(0, 30)))
            self.assertEqual(m.brackets(text), stack_brackets(text, spec.brackets.pairs, 2), text)

    def test_split_at_fallback(self):
        m = Model(load(BRACKETS), CMAP)
        self.assertEqual(m.brackets("(中)"), [0, None, 0])
        self.assertEqual(m.brackets("(中)", split=True), [UNMATCHED, None, UNMATCHED])
        # A character the shaper passes over doesn't split the line.
        self.assertEqual(m.brackets("(\ufe0f)", split=True, skip=frozenset({1})), [0, None, 0])

    def test_compile_and_verify(self):
        from test_fontlex import verify
        import io
        spec = load(BRACKETS)
        res = compile_font(spec, BASE, unicodes=list(range(0x20, 0x7F)))
        self.assertEqual(res.stats["bracket_lookups"], 1 + 2 + 3 + 4)    # nested; rounds; enter, depth, red, last
        buf = io.BytesIO()
        res.font.save(buf)
        results = verify(spec, buf.getvalue(), BASE, n=300, log=lambda *a: None)
        self.assertIn("harfbuzz: brackets, nested lines", results)
        for label, (passed, total) in results.items():
            self.assertEqual(passed, total, label)


NOTO = ROOT / "fonts" / "NotoSans-Regular.ttf"
# Pairs Noto Sans kerns, and one with a combining mark between its letters.
KERNED = ["AV", "To", "Ta", "LT", "Yo", "r.", "f,", "VA", "P.", "y.", "T\u0301o"]


def shapers_here():
    """HarfBuzz, and Core Text on a Mac."""
    try:
        import CoreText  # noqa: F401
        return ("harfbuzz", "coretext")
    except ImportError:
        return ("harfbuzz",)


class Ruler(unittest.TestCase):
    def kerning_errors(self, base, column=10, pairs=KERNED):
        """Kerned pairs at every column from the start of the line to past
        the ruler's, shaped in the compiled font and in the base font: where
        a glyph (the ruler's own aside) lands elsewhere."""
        import io
        from test_fontlex import SHAPERS, base_name, lexed, reference_font
        spec = load({**MINIMAL, "ruler": column})
        res = compile_font(spec, base, unicodes=list(range(0x20, 0x7F)) + [0x301])
        buf = io.BytesIO()
        res.font.save(buf)
        tt = TTFont(io.BytesIO(buf.getvalue()))
        ref_data, ref = reference_font(base, tt)
        order, ref_order = tt.getGlyphOrder(), ref.getGlyphOrder()
        errors = []
        for name in shapers_here():
            ours, theirs = SHAPERS[name](buf.getvalue()), SHAPERS[name](ref_data)
            for pair in pairs:
                for col in range(column + 4):
                    text = "x" * col + pair + "oo"
                    (got, _), (want, _) = ours.shape(text), theirs.shape(text)
                    got = [(base_name(order[g]), round(x), round(y)) for g, _, x, y in lexed(got, order)]
                    want = [(ref_order[g], round(x), round(y)) for g, _, x, y in want]
                    if got != want:
                        errors.append(f"{name}: {pair!r} at column {col}")
        return errors

    def test_kerning_survives_the_ruler(self):
        # Noto Sans's kerning skips marks: the slots are marks, and so must
        # the bar be, past the column.
        self.assertEqual(self.kerning_errors(NOTO), [])

    def test_kerning_that_sees_marks(self):
        # The same kerning in lookups that don't skip marks: they must skip
        # the ruler's glyphs all the same, and still see real marks.
        font = TTFont(NOTO)
        for fr in font["GPOS"].table.FeatureList.FeatureRecord:
            if fr.FeatureTag == "kern":
                for i in fr.Feature.LookupListIndex:
                    font["GPOS"].table.LookupList.Lookup[i].LookupFlag &= ~0x0008
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "kerned.ttf")
            font.save(path)
            self.assertEqual(self.kerning_errors(path), [])

    def test_kerning_with_spaces(self):
        # Fonts like Arial kern a space with T, A or Y: the underlined space
        # past the column must keep those pairs.
        from fontTools.otlLib import builder
        font = TTFont(NOTO)
        gpos = font["GPOS"].table
        value = builder.buildValue({"XAdvance": -60})
        pairs = {("space", "T"): (value, None), ("T", "space"): (value, None)}
        gpos.LookupList.Lookup.append(builder.buildLookup(builder.buildPairPosGlyphs(pairs, font.getReverseGlyphMap())))
        gpos.LookupList.LookupCount = len(gpos.LookupList.Lookup)
        for fr in gpos.FeatureList.FeatureRecord:
            if fr.FeatureTag == "kern":
                fr.Feature.LookupListIndex.append(gpos.LookupList.LookupCount - 1)
                fr.Feature.LookupCount = len(fr.Feature.LookupListIndex)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "spaced.ttf")
            font.save(path)
            self.assertEqual(self.kerning_errors(path, pairs=[" T", "T ", "T T"]), [])


if __name__ == "__main__":
    unittest.main()

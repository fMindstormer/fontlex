"""The math fonts' rule order (math/ruleorder.py), on small random lookups:
the lookups it runs in Python do what they do in HarfBuzz, and HarfBuzz
gives the same glyphs before and after it."""

import copy
import io
import random
import string
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import uharfbuzz as hb
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import newTable
from fontTools.ttLib.tables import otTables as ot
from fontTools.ttLib.tables._g_l_y_f import Glyph

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "math"), str(ROOT / "markdown")]
import fontbuild as fb
import ruleorder

LETTERS = string.ascii_lowercase            # the glyphs, by their characters
CLASSES = {g: 1 if g < "k" else 3 for g in LETTERS}


def coverage(glyphs):
    cov = ot.Coverage()
    cov.glyphs = sorted(set(glyphs))
    return cov


def lookup(kind, subs, flag=0, marks=None):
    lk = ot.Lookup()
    lk.LookupType, lk.LookupFlag, lk.SubTable, lk.SubTableCount = kind, flag, subs, len(subs)
    if marks is not None:
        lk.LookupFlag |= ruleorder.FILTER
        lk.MarkFilteringSet = marks
    return lk


class Lookups:
    """A random GSUB table's lookups, and the feature's list of them."""

    def __init__(self, rng):
        self.rng = rng
        self.mark_sets = [set(rng.sample(LETTERS[10:], 8)) for _ in range(2)]
        self.chains = []
        # what rules call, anywhere in the list: single substitutions (one in two subtables), and a multiple one
        at = rng.sample(range(n := 6 + rng.randint(1, 4)), n)
        *self.singles, self.double = at[:6]
        self.top = sorted(at[6:])
        self.lookups = [None] * n
        for i in self.singles:
            self.lookups[i] = self.single()
        self.lookups[at[0]].SubTable += self.single().SubTable
        self.lookups[at[0]].SubTableCount = 2
        self.lookups[self.double] = self.multiple()
        for i in self.top:
            self.lookups[i] = rng.choice((self.chain, self.chain, self.chain, self.reverse, self.single))()

    def some(self, least=4, most=20):
        return self.rng.sample(LETTERS, self.rng.randint(least, most))

    def flags(self):
        return self.rng.choice(({}, {"flag": 0x2}, {"flag": 0x8}, {"marks": 0}, {"marks": 1}))

    def single(self):
        st = ot.SingleSubst()
        st.mapping = {g: self.rng.choice(LETTERS) for g in self.some()}
        return lookup(1, [st])

    def multiple(self):
        st = ot.MultipleSubst()
        st.mapping = {g: self.rng.choices(LETTERS, k=self.rng.randint(1, 3)) for g in self.some()}
        return lookup(2, [st])

    def records(self, most=1, inputs=1):
        out = []
        for _ in range(self.rng.randint(0 if self.rng.random() < .3 else 1, most)):
            rec = ot.SubstLookupRecord()
            rec.SequenceIndex = self.rng.randrange(inputs)
            rec.LookupListIndex = self.rng.choice(self.singles + ([self.double] if most == 1 else []))
            out.append(rec)
        return out

    def rules(self, classes):
        """A set of rules at different classes, and mostly a default; or one
        that breaks that in some way."""
        rng = self.rng
        odd = rng.choice(("", "", "", "", "any", "inputs", "same", "defaults"))
        back, ahead = rng.choice(((1, 0), (1, 0), (1, 0), (0, 1), (1, 1), (2, 0)))
        out = []
        for _ in range(rng.randint(2, 9)):
            if odd == "any":
                back, ahead = rng.randint(0, 2), rng.randint(0, 2)
            n = rng.randint(0, 2) if odd in ("any", "inputs") else 0
            r = ruleorder.rule(rng.choices(range(classes), k=back), rng.choices(range(classes), k=ahead),
                               self.records(2 if n else 1, n + 1))
            r.Input, r.InputGlyphCount = rng.choices(range(3), k=n), n + 1
            if odd or all((r.Backtrack, r.LookAhead) != (x.Backtrack, x.LookAhead) for x in out):
                out.append(r)
        defaults = 2 if odd == "defaults" else rng.random() < .7
        return out + [ruleorder.rule((), (), self.records()) for _ in range(defaults)]

    def chain(self):
        rng = self.rng
        if self.chains and rng.random() < .3:
            return lookup(6, list(rng.choice(self.chains)), **self.flags())     # another's rules, under other flags
        subs = []
        for _ in range(rng.randint(1, 2)):
            classes, st = rng.randint(2, 9), ot.ChainContextSubst()
            st.Format = 2
            glyphs = self.some()
            st.Coverage = coverage(glyphs)
            st.InputClassDef = ruleorder.class_def({g: c for g in LETTERS if (c := rng.randrange(3))})
            st.BacktrackClassDef, st.LookAheadClassDef = (
                ruleorder.class_def({g: c for g in LETTERS if (c := rng.randrange(classes))}) for _ in range(2))
            subs.append(ruleorder.with_sets(st, {c: self.rules(classes) for c in range(3) if rng.random() < .9}, 3))
        self.chains.append(subs)
        return lookup(6, subs, **self.flags())

    def reverse(self):
        rng, subs = self.rng, []
        near = self.some(8, 24)
        cuts = sorted(rng.sample(range(1, len(near)), rng.randint(1, 5)))
        contexts = [near[a:b] for a, b in zip([0] + cuts, cuts)] + [None] * (rng.random() < .8)
        if rng.random() < .3:
            contexts[0] = contexts[0] + near[-3:] + near[cuts[0]:cuts[0] + 2]       # not only this one's
        side = rng.randrange(2)
        for context in contexts:
            st = ot.ReverseChainSingleSubst()
            st.Format = 1
            st.Coverage = coverage(self.some())
            st.Substitute = rng.choices(LETTERS, k=len(st.Coverage.glyphs))
            covers = [[coverage(context)] if context else [], []]
            st.BacktrackCoverage, st.LookAheadCoverage = covers if side else covers[::-1]
            st.BacktrackGlyphCount, st.LookAheadGlyphCount = len(st.BacktrackCoverage), len(st.LookAheadCoverage)
            subs.append(st)
        return lookup(8, subs, **self.flags())


def shaper(lookups, top, mark_sets):
    """A function from text to HarfBuzz's glyphs with these lookups."""
    b = FontBuilder(1000, isTTF=True)
    order = [".notdef", *LETTERS]
    b.setupGlyphOrder(order)
    b.setupCharacterMap({ord(g): g for g in LETTERS})
    b.setupGlyf({g: Glyph() for g in order})
    b.setupHorizontalMetrics({g: (500, 0) for g in order})
    b.setupHorizontalHeader()
    b.setupPost()
    gdef = b.font["GDEF"] = newTable("GDEF")
    t = gdef.table = ot.GDEF()
    t.Version = 0x00010002
    t.AttachList = t.LigCaretList = t.MarkAttachClassDef = None
    t.GlyphClassDef = ot.GlyphClassDef()
    t.GlyphClassDef.classDefs = dict(CLASSES)
    t.MarkGlyphSetsDef = ot.MarkGlyphSetsDef()
    t.MarkGlyphSetsDef.MarkSetTableFormat = 1
    t.MarkGlyphSetsDef.Coverage = [coverage(s) for s in mark_sets]
    t.MarkGlyphSetsDef.MarkSetCount = len(mark_sets)
    b.font["GSUB"] = fb.build_gsub(copy.deepcopy(lookups), top, unwrapped=(8,))    # (it wraps them in place)
    f = io.BytesIO()
    b.save(f)
    font = hb.Font(hb.Face(f.getvalue()))

    def shape(text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf)
        return [order[i.codepoint] for i in buf.glyph_infos]
    return shape


class RuleOrder(unittest.TestCase):
    def test_same_glyphs(self):
        added = Counter()
        for seed in range(500):
            rng = random.Random(seed)
            made = Lookups(rng)
            texts = ["".join(rng.choices(LETTERS, k=rng.randint(1, 12))) for _ in range(40)]
            before = [*map(shaper(made.lookups, made.top, made.mark_sets), texts)]
            run = ruleorder.Runner(made.lookups, CLASSES.get, made.mark_sets)
            for text, want in zip(texts, before):
                line = list(text)
                for i in made.top:
                    line = run.apply(i, line)
                self.assertEqual(line, want, f"the lookups in Python, seed {seed}, {text}")
            with patch.object(ruleorder, "LEAST", -10**6):      # (whatever it saves, and from half of the texts)
                lookups, top, lines, n = ruleorder.order(made.lookups, made.top, CLASSES.get, made.mark_sets,
                                                         coverage, texts[::2])
            added.update(n)
            self.assertEqual(lines, before[::2])
            for text, got, want in zip(texts, map(shaper(lookups, top, made.mark_sets), texts), before):
                self.assertEqual(got, want, f"HarfBuzz after ordering, seed {seed}, {text}")
        for what in ("rules", "subtables of few rules", "subtables for the default", "lookups for first glyphs"):
            self.assertGreater(added[what], 20, what)

    def test_ligatures(self):
        rng = random.Random(1)
        bases = LETTERS[:6]
        for _ in range(40):
            st, ligs = ot.LigatureSubst(), {}
            for text in {"".join(rng.choices(bases, k=rng.randint(2, 4))) for _ in range(12)}:
                lig = ot.Ligature()
                lig.Component, lig.CompCount, lig.LigGlyph = list(text[1:]), len(text), rng.choice(LETTERS[:10])
                ligs.setdefault(text[0], []).append(lig)
            st.ligatures = ligs
            lookups = [lookup(4, [st], 0x8)]                # (marks between the letters stay)
            texts = ["".join(rng.choices(bases + "kl", k=rng.randint(1, 12))) for _ in range(40)]
            run = ruleorder.Runner(lookups, CLASSES.get, [])
            for text, want in zip(texts, map(shaper(lookups, [0], []), texts)):
                self.assertEqual(run.apply(0, list(text)), want, text)


if __name__ == "__main__":
    unittest.main()

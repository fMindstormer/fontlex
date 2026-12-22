#!/usr/bin/env python3
"""Fontlex Math: compile program.py's passes into a font.

    python math/mathfont.py OUT.ttf [--base fonts/JetBrainsMono-Regular.ttf] [--relaxed]

--relaxed builds the relaxed notation's font (relaxed.py): front.py's
passes, then program.py's.

Every pass becomes GSUB lookups (transducers through markdown/passes.py's
Pipeline; Derive, Context and Map as reverse chaining and single
substitutions). The compiler keeps, for each kind of token, the set of
values its five glyphs can hold together (the joint domain): a Derive
reading several tracks gets one rule per combination that occurs, not per
combination of the tracks' values. Then GPOS places the final glyphs:
heights in flow, extra advances, and the attachment chains of fractions
(see assemble.py).
"""

import argparse
import io
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "markdown"))
sys.path.insert(1, os.path.join(HERE, ".."))

from fontTools import subset
from fontTools.otlLib import builder as otl
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables as ot

import fontbuild as fb
import passes as mp

import assemble as A
import front
import layout as L
import program as P
import relaxed as R
import ruleorder
import samples

BASE = os.path.join(HERE, "..", "fonts", "JetBrainsMono-Regular.ttf")
FINAL = {"glyph", "acc", "radical", "delim", "space", "hid", "root", "qbase", "fendbase", "adv", "dx", "dy", "dxy",
         "dx@root", "dx@fend", "at@base", "y", "ink", "paren", "_"}
SLOT_INDEX = {t: i for i, t in enumerate(P.ORDER)}
# Each accent's shape: a character of the base font, and its scale.
ACCENT_SHAPES = {"h": (0x2C6, 1), "b": (0xAF, 1), "v": (0x2192, 0.5), "d": (0x2D9, 1), "e": (0xA8, 1),
                 "t": (0x2DC, 1)}
# A \\left or \\right delimiter's glyph: _delim<code><style><kind><b|m>
DELIM_CODES = {"(": "p", ")": "q", "[": "b", "]": "d", "|": "v"}
FILTER = 0x0010
SKELETON = mp.SKELETON
# Fontlex Math doesn't reuse a freed glyph that is in this many pool lookups
# (Font.unused). 700 to 1,000 give 1,344 pool lookups, not 2,000, and leave
# its reverse chaining lookups 11 KB to spare, not 1 KB (fontbuild.build_gsub).
# 400 to 600 give 835 to 894, but its WOFF2 and shaping move by a few percent
# from one cap to the next (which glyph a value gets changes the rules),
# and 700 is the cap of these where neither grows: WOFF2 0.4% smaller,
# shaping 2% faster (500: 1% smaller, 3% slower; 550: 3% larger and slower).
POOL_CAP = 700
# The relaxed notation's: fewer than the 844 that B's blank is in (every
# Derive onto B maps it to that pass's values), so that no reused glyph makes
# the pool larger. At 30 characters, 500 to 600 give 844 pool lookups and 700
# gives 1,344; 300 gives 847, but leaves so many glyphs unused that the font
# needs 1,000 more, and its WOFF2 is 5% larger.
RELAXED_POOL_CAP = 550


class Font:
    def __init__(self, base, relaxed=False):
        chars = {chr(c) for c in range(0x21, 0x7F)} | \
            set(R.CHARS if relaxed else list(L.SYMBOLS.values()) + list(L.DOUBLE_STRUCK.values()))
        self.chars = sorted(chars)
        f = TTFont(base, recalcTimestamp=False)
        opts = subset.Options()
        opts.layout_features, opts.hinting, opts.notdef_outline = ["*"], False, True
        opts.name_IDs = ["*"]
        sub = subset.Subsetter(opts)
        sub.populate(unicodes=[0x20] + [ord(c) for c in chars])
        sub.subset(f)
        data = io.BytesIO()
        f.save(data)
        data.seek(0)
        self.b = fb.FontBuilder(data)
        if "GPOS" in self.b.font:
            del self.b.font["GPOS"]
        self.cmap = self.b.font.getBestCmap()
        self.pl = mp.Pipeline(self.b)
        self.pl.merged = self.merged
        self.gs = self.b.font.getGlyphSet()
        self.names = {}          # (family, value) -> glyph name
        self.value_of = {}       # glyph name -> (family, value)
        self.anchor = {}         # final glyph -> its descriptor, for GPOS
        self.finished = set()    # tracks whose values are final glyphs
        self.temp = []           # transducer outputs, reused by every pass
        self.stats = []
        self.pool = []           # nested lookups: (index, mapping)
        self.pool_of = {}        # glyph -> {pool index: output}
        self.rules = 0
        self.mult = []
        self.inserts = {}        # virtual tokens before a character -> its glyph's number
        self.recycling = False   # reuse the glyphs of values no token holds any more
        self.keyed = False       # right-to-left passes on their values' keys (keyed_rtl)
        self.pool_cap = None     # a freed glyph in this many pool lookups isn't reused (unused)
        self.free = []
        self.freed = 0
        self.shown = {}          # a reused glyph's name -> the name of what it draws (reuse)

    # glyphs ------------------------------------------------------------------

    def glyph(self, family, v, final=False):
        """The glyph that holds value v on a track (family: a track, or "sp"
        for a space's own glyph), or, once the track is finished (or for a
        final pass's output), the final glyph v describes."""
        if family == "G":
            return self.char_glyph(v) if v[0] == "g" else self.final_glyph(v)
        if final or family in self.finished:
            return self.final_glyph(v)
        key = (family, v)
        name = self.names.get(key)
        if name is None:
            name = self.unused()
            if name is not None:
                self.names[key] = name
                self.value_of[name] = key
        if name is None:
            name = f"_{family}{len(self.names) + self.freed}"
            self.b.empty(name, 0, gdef_class=3)
            self.names[key] = name
            self.value_of[name] = key
        return name

    def recycle(self, J, SP):
        """Free the glyphs of track values the domain no longer has: no
        token can hold them, and the lookups that made or read them have
        run, so a later value may take their names."""
        live = {("sp", v) for v in SP}
        for s, sets in J.items():
            live.add(("S", s))
            for tr in OTHERS:
                if tr != "G":
                    live |= {(tr, v) for v in sets[tr]}
        for key in [k for k in self.names if k[0] in ("S", "A", "B", "C", "sp") and k not in live]:
            if key[0] in self.finished:
                continue
            name = self.names.pop(key)
            del self.value_of[name]
            self.free.append(name)
            self.freed += 1

    def unused(self):
        """A glyph to give a new use (recycle): the one freed last, passing
        over any already in pool_cap pool lookups, or None.

        The glyph freed last is the first reused, so one glyph is reused in
        nearly every pass, and each of its lives maps it in pool lookups
        (nested) anew, to other glyphs, where a pool lookup can map it to
        only one. With no cap, it was in every pool lookup, and each new
        mapping of it took a new one: Relaxed Math at 30 characters had
        2,034 pool lookups of 2,601, too many for its reverse chaining
        lookups to stay out of Extension ones (fontbuild.build_gsub), and
        Fontlex Math 2,000 of 2,413, 1 KB from that."""
        k = len(self.free) - 1
        if self.pool_cap is not None:
            while k >= 0 and len(self.pool_of.get(self.free[k], ())) >= self.pool_cap:
                k -= 1
        return self.free.pop(k) if k >= 0 else None

    def temp_glyph(self, i):
        """A transducer's i-th output, which the strip after it turns back
        into a value: every pass reuses the same glyphs."""
        while len(self.temp) <= i:
            self.temp.append(self.b.empty(f"_t{len(self.temp)}", 0, gdef_class=3))
        return self.temp[i]

    def char_glyph(self, v):
        """A character's glyph; ("g", "", "V") is a virtual token's
        (front.py), and a fourth part, the virtual tokens to put before
        it, makes a glyph of its own until they are."""
        ch, tag = v[1], v[2]
        if tag == "V":
            name = "_virtual"
            if name not in self.b.ids:
                self.b.empty(name, 0, gdef_class=1)
            self.value_of[name] = ("G", v)
            return name
        base = self.cmap[ord(ch)]
        if tag is None and len(v) == 3:
            return base
        name = f"{base}.{tag}" if tag is not None else base
        if len(v) > 3:
            name += f".i{self.inserts.setdefault(v[3], len(self.inserts))}"
        if name not in self.b.ids:
            self.b.composite(name, [(base, 0, 0)], self.b.advance(base))
        self.value_of[name] = ("G", v)
        return name

    def final_glyph(self, v):
        key = ("fin", v)
        if key in self.names:
            return self.names[key]
        name = self.reuse(self.make_final(v))
        self.names[key] = name
        self.anchor[name] = v
        return name

    def reuse(self, name):
        """A final glyph just made that is a mark with no advance takes the
        id of a track glyph no token holds any more (recycle): the glyph
        was never shown, and a mark it stays, so the lookups that ran while
        it held a value and the ones after it can't tell its two lives
        apart. It keeps the dead glyph's name, which the lookups made so far
        use, until the font is written (named)."""
        b = self.b
        if not (self.recycling and b.order[-1] == name and b.classes.get(name) == 3
                and b.metrics[name][0] == 0):
            return name
        slot = self.unused()
        if slot is None:
            return name
        assert b.classes[slot] == 3 and b.metrics[slot][0] == 0 and b.glyphs[slot].numberOfContours == 0
        b.order.pop()
        del b.ids[name], b.classes[name]
        b.glyphs[slot], b.metrics[slot] = b.glyphs.pop(name), b.metrics.pop(name)
        self.shown[slot] = name
        return slot

    def top(self, ch):
        return char_top(self.gs, self.cmap[ord(ch)])

    def accent(self, code):
        """An accent's glyph (ACCENT_SHAPES), centered on x = 0 with its
        bottom at y = 0, drawing nothing of its own (a component)."""
        name = f"_accent{code}"
        if name not in self.b.ids:
            full = TTFont(BASE)
            gs = full.getGlyphSet()
            cp, scale = ACCENT_SHAPES[code]
            outline = DecomposingRecordingPen(gs)       # the base font's accents are made of components
            gs[full.getBestCmap()[cp]].draw(outline)
            bp = BoundsPen(None)
            outline.replay(bp)
            x0, y0, x1, _ = bp.bounds
            pen = TTGlyphPen(None)
            outline.replay(TransformPen(pen, (scale, 0, 0, scale, -scale * (x0 + x1) / 2, -scale * y0)))
            g = pen.glyph()
            g.recalcBounds(None)
            self.b.add(name, g, 0, g.xMin, 3)
        return name

    def make_final(self, v):
        b = self.b
        k = v[0]
        if k == "_":
            return b.empty("_blank", 0, gdef_class=3)
        if k == "space":
            return self.cmap[0x20]
        if k == "hid":
            return b.empty("_hid", 0, gdef_class=3)
        if k == "glyph":
            _, ch, st, mode = v
            if ch == " ":           # \\, : a blank of its own, not the space glyph
                return b.empty(f"_thin{st}{mode}", L.WIDTH[st] if mode == "b" else 0,
                               gdef_class=1 if mode == "b" else 3)
            base = self.cmap[ord(ch)]
            if st == 0 and mode == "b":
                return base
            sc = L.SCALE[st]
            scale = (((sc, 0), (0, sc)),) if sc != 1 else ()
            return b.composite(f"{base}.s{st}{mode}", [(base, 0, 0) + scale], L.WIDTH[st] if mode == "b" else 0,
                               1 if mode == "b" else 3)
        if k == "acc":
            # An accent over a character (assemble.accent), its center and
            # bottom at x = 0, y = 0 in a chain, where it is attached to the
            # character; in flow, where the pen is past the character, as
            # far left as the character's center.
            _, code, st, mode = v
            sc = L.SCALE[st]
            scale = (((sc, 0), (0, sc)),) if sc != 1 else ()
            dx = L.accent_offset(0, st)[0] - L.WIDTH[st] if mode == "b" else 0
            return b.composite(f"_acc{code}{st}{mode}", [(self.accent(code), dx, 0) + scale], 0, 3)
        if k == "radical":
            _, st, kind, mode = v
            return self.radical(f"_radical{st}{kind}{mode}", st, kind, mode)
        if k == "delim":
            _, ch, st, kind, mode = v
            return self.delim(f"_delim{DELIM_CODES[ch]}{st}{kind}{mode}", ch, st, kind, mode)
        if k in ("root", "qbase"):
            return b.empty(f"_{k}", 0, gdef_class=1)
        if k == "fendbase":
            return b.empty(f"_fendbase{v[1]}", 0, gdef_class=1)
        if k == "adv":
            return b.empty(f"_adv{v[1]}".replace("-", "m"), 0, gdef_class=1)
        if k == "paren":
            _, side, st, kind, dx = v
            return self.paren(f"_paren{side}{st}{kind}o{dx}".replace("-", "m"), side, st, kind, dx)
        if k == "ink":
            _, band, direction, start, length, digit, *head = v
            x0 = start * L.UNIT
            x1 = x0 + length * L.UNIT * (1 if direction == "R" else -1)
            if head:                 # the piece and a wide arrow's head (verify.Reader: its last contour)
                name = f"_inka{len(self.names)}"
                pen = TTGlyphPen(None)
                contours = [[(min(x0, x1), band[0]), (min(x0, x1), band[1]), (max(x0, x1), band[1]),
                             (max(x0, x1), band[0])]] if length else []
                contours.append(L.arrow_points(head[0], x0, (band[0] + band[1]) // 2))
                for pts in contours:
                    pen.moveTo(pts[0])
                    for pt in pts[1:]:
                        pen.lineTo(pt)
                    pen.closePath()
                g = pen.glyph()
                g.recalcBounds(None)
                b.add(name, g, 0, g.xMin)
                return self.mark(name)
            name = f"_ink{len(self.names)}"
            if length:
                return b.rect(name, min(x0, x1), band[0], max(x0, x1), band[1]) and self.mark(name)
            return b.empty(name, 0, gdef_class=3)
        name = "_" + "_".join(str(x) for x in v).replace("-", "m").replace("@", "at")
        return b.empty(name, 0, gdef_class=3)

    def size_of(self, first):
        """Subtables and rules in the lookups from index `first` on."""
        n = 0
        for lk in self.pl.lookups[first:]:
            for st in lk.SubTable:
                sets = getattr(st, "ChainSubClassSet", None)
                n += sum(len(cs.ChainSubClassRule) for cs in sets if cs) if sets else 1
        return n

    # nested lookups ---------------------------------------------------------

    def nested(self, mapping):
        """A single substitution for contextual rules to call: one of a pool
        shared by every pass, as the lookup list has room for few lookups.
        A pool lookup takes the mapping if it sends none of its glyphs
        elsewhere."""
        mapping = changed(mapping)
        bad = set()
        for g, o in mapping.items():
            for i, o2 in self.pool_of.get(g, {}).items():
                if o2 != o:
                    bad.add(i)
        i = next((i for i in range(len(self.pool)) if i not in bad), None)
        if i is None:
            i = self.new_pool()
        for g, o in mapping.items():
            self.put(i, g, o)
        return self.pool[i][0]

    def new_pool(self):
        st = fb.single({})
        self.pool.append((self.pl.add(fb.lookup(1, [st]), top=False), st.mapping))
        return len(self.pool) - 1

    def put(self, i, g, o):
        self.pool[i][1][g] = o
        self.pool_of.setdefault(g, {})[i] = o

    def assign(self, mapping):
        """Pool lookups for a rule's mapping, {glyph: lookup index}: one
        lookup if one takes it all, else each glyph in the first that can
        take it (the rule's glyphs then fall into more classes)."""
        bad = set()
        for g, o in mapping.items():
            for i, o2 in self.pool_of.get(g, {}).items():
                if o2 != o:
                    bad.add(i)
        i = next((i for i in range(len(self.pool)) if i not in bad), None)
        if i is not None:
            for g, o in mapping.items():
                self.put(i, g, o)
            return {g: self.pool[i][0] for g in mapping}
        out = {}
        for g, o in mapping.items():
            have = self.pool_of.get(g, {})
            i = next((i for i, o2 in have.items() if o2 == o), None)
            if i is None:
                i = next((i for i in range(len(self.pool)) if i not in have), None)
                if i is None:
                    i = self.new_pool()
                self.put(i, g, o)
            out[g] = self.pool[i][0]
        return out

    def merged(self, mappings, multiple=False):
        if multiple:        # (passes.py's ltr(): a multiple substitution each)
            return {name: self.pl.add(fb.lookup(2, [fb.multiple(m)]), top=False) for name, m in mappings.items()}
        return {name: self.nested(m) for name, m in sorted(mappings.items(), key=lambda kv: -len(kv[1]))}

    def temp_mark(self):
        name = f"_x{len(self.b.order)}"
        return self.b.empty(name, 0, gdef_class=3)

    def chain(self, back_cd, ahead_cd, rules, flag, sees):
        """A chaining context lookup (format 2) of rules (backtrack classes
        in text order, lookahead classes, mapping): each rule substitutes
        the glyphs of its mapping where its context matches. Rules for one
        glyph are tried in order."""
        assigned = []
        for back, ahead, m in rules:
            ch = changed(m)
            idx = self.assign(ch) if ch else {}
            # (a glyph the rule keeps as it is stops the rules after it)
            assigned.append({g: idx.get(g) for g in m})
        sig = defaultdict(list)
        for ri, a in enumerate(assigned):
            for g, idx in a.items():
                sig[g].append((ri, idx))
        if not sig:
            return
        by_sig = defaultdict(list)
        for g, s in sig.items():
            by_sig[tuple(s)].append(g)
        input_class = {}
        sets = [None]
        for c, (s, gs) in enumerate(sorted(by_sig.items(), key=lambda kv: min(map(self.b.gid, kv[1])))):
            for g in gs:
                input_class[g] = c + 1
            cs = ot.ChainSubClassSet()
            cs.ChainSubClassRule = []
            for ri, idx in s:
                back, ahead, _ = rules[ri]
                r = ot.ChainSubClassRule()
                r.Backtrack, r.BacktrackGlyphCount = list(reversed(back)), len(back)
                r.Input, r.InputGlyphCount = [], 1
                r.LookAhead, r.LookAheadGlyphCount = list(ahead), len(ahead)
                r.SubstLookupRecord = []
                if idx is not None:
                    rec = ot.SubstLookupRecord()
                    rec.SequenceIndex, rec.LookupListIndex = 0, idx
                    r.SubstLookupRecord = [rec]
                r.SubstCount = len(r.SubstLookupRecord)
                cs.ChainSubClassRule.append(r)
            cs.ChainSubClassRuleCount = len(cs.ChainSubClassRule)
            sets.append(cs)
        st = ot.ChainContextSubst()
        st.Format = 2
        st.Coverage = self.pl.coverage(input_class)
        st.BacktrackClassDef = self.pl._classdef(back_cd)
        st.InputClassDef = self.pl._classdef(input_class, fill=True)
        st.LookAheadClassDef = self.pl._classdef(ahead_cd)
        st.ChainSubClassSet, st.ChainSubClassSetCount = sets, len(sets)
        ms = self.pl.mark_set(sees)
        self.pl.add(fb.lookup(6, split_subtable(self, st, input_class), flag, ms))
        self.rules += sum(len(cs.ChainSubClassRule) for cs in sets[1:])

    def mark(self, name):
        self.b.classes[name] = 3
        return name

    def radical(self, name, st, kind, mode):
        """A radical sign one character wide: a short tick down to the
        vertex, and a long stroke up to the overbar."""
        w = L.WIDTH[st]
        sc = L.SCALE[st]
        bar = L.root_top(st, kind)
        low = -int(L.DEPTH[st] * 0.85)
        mid = int(L.AXIS[st] * 0.9)
        vertex = (0.42 * w, low)
        pen = TTGlyphPen(None)
        for (x0, y0), (x1, y1), th in (((0.06 * w, mid), vertex, 62 * sc),
                                        (vertex, (w, bar + L.RULE[st] / 2), 72 * sc)):
            dx, dy = x1 - x0, y1 - y0
            n = (dx * dx + dy * dy) ** 0.5
            ox, oy = -dy / n * th / 2, dx / n * th / 2
            pts = [(x0 + ox, y0 + oy), (x1 + ox, y1 + oy), (x1 - ox, y1 - oy), (x0 - ox, y0 - oy)]
            area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
            if area > 0:            # clockwise, as TrueType draws outer contours
                pts.reverse()
            pen.moveTo(tuple(map(round, pts[0])))
            for p in pts[1:]:
                pen.lineTo(tuple(map(round, p)))
            pen.closePath()
        return self.b.add(name, pen.glyph(), w if mode == "b" else 0, 0, 1 if mode == "b" else 3)

    def delim(self, name, ch, st, kind, mode):
        """A \\left or \\right delimiter one character wide, reaching
        layout.delim_reach above and below the axis: a parenthesis as
        paren()'s crescent, a bracket, or a bar."""
        w, sc = L.WIDTH[st], L.SCALE[st]
        a, h = L.AXIS[st], L.delim_reach(st, kind)
        lo, hi = a - h, a + h
        mirror = ch in ")]"
        tt = TTGlyphPen(None)
        if ch in "()":
            end, belly, th, tip = 0.76 * w, 0.3 * w, 74 * sc, 26 * sc

            def control(e, b):
                return (8 * b - 2 * e) / 6
            outer = [(end, hi), (control(end, belly), a + 0.55 * h), (control(end, belly), a - 0.55 * h), (end, lo)]
            inner = [(end + tip, lo), (control(end + tip, belly + th), a - 0.5 * h),
                     (control(end + tip, belly + th), a + 0.5 * h), (end + tip, hi)]
            if mirror:
                outer, inner = ([(w - x, y) for x, y in c] for c in (outer, inner))
            pts = outer + inner
            if sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1])) > 0:
                outer, inner = inner[::-1], outer[::-1]
            outer, inner = ([(round(x), round(y)) for x, y in c] for c in (outer, inner))
            pen = Cu2QuPen(tt, max_err=1)
            pen.moveTo(outer[0])
            pen.curveTo(*outer[1:])
            pen.lineTo(inner[0])
            pen.curveTo(*inner[1:])
            pen.closePath()
        else:
            if ch == "|":
                x0, x1 = 0.5 * w - 45 * sc, 0.5 * w + 45 * sc
                pts = [(x0, lo), (x0, hi), (x1, hi), (x1, lo)]
            else:
                x0, x1, stem, arm = 0.36 * w, 0.74 * w, 76 * sc, 64 * sc
                pts = [(x0, lo), (x0, hi), (x1, hi), (x1, hi - arm), (x0 + stem, hi - arm),
                       (x0 + stem, lo + arm), (x1, lo + arm), (x1, lo)]
            if mirror:
                pts = [(w - x, y) for x, y in pts][::-1]
            if sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1])) > 0:
                pts.reverse()           # clockwise, as TrueType draws outer contours
            tt.moveTo(tuple(map(round, pts[0])))
            for p in pts[1:]:
                tt.lineTo(tuple(map(round, p)))
            tt.closePath()
        return self.b.add(name, tt.glyph(), w if mode == "b" else 0, 0, 1 if mode == "b" else 3)

    def paren(self, name, side, st, kind, dx):
        """A binomial's parenthesis: a crescent in a box L.PAREN[st] wide,
        reaching a little past the binomial's parts above and below its
        axis, thick in the middle and thin at the ends; a mark, dx 30s from
        the glyph it hangs off."""
        w, sc = L.PAREN[st], L.SCALE[st]
        a, h = L.AXIS[st], L.paren_reach(st, kind) + L.GAP[st] // 2
        end, belly, th, tip = 0.74 * w, 0.2 * w, 66 * sc, 22 * sc

        def control(e, b):              # a cubic's control x for its middle at b
            return (8 * b - 2 * e) / 6
        outer = [(end, a + h), (control(end, belly), a + 0.55 * h), (control(end, belly), a - 0.55 * h), (end, a - h)]
        inner = [(end + tip, a - h), (control(end + tip, belly + th), a - 0.5 * h),
                 (control(end + tip, belly + th), a + 0.5 * h), (end + tip, a + h)]
        if side == "R":
            outer, inner = ([(w - x, y) for x, y in c] for c in (outer, inner))
        # clockwise, as TrueType draws outer contours: reversed when the
        # outline goes round the other way
        pts = outer + inner
        if sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1])) > 0:
            outer, inner = inner[::-1], outer[::-1]
        off = dx * L.UNIT
        outer, inner = ([(round(x + off), round(y)) for x, y in c] for c in (outer, inner))
        tt = TTGlyphPen(None)
        pen = Cu2QuPen(tt, max_err=1)
        pen.moveTo(outer[0])
        pen.curveTo(*outer[1:])
        pen.lineTo(inner[0])
        pen.curveTo(*inner[1:])
        pen.closePath()
        return self.b.add(name, tt.glyph(), 0, 0, 3)

    # lookups -----------------------------------------------------------------

    def reverse(self, rules, sees, flag=SKELETON):
        """A reverse chaining lookup: rules (mapping, backtrack, lookahead)."""
        subs = [self.pl.reverse_rule(*r) for r in rules]
        ms = self.pl.mark_set(sees)
        assert len(subs) < 65536
        return self.pl.add(fb.lookup(8, subs, flag, ms))


# The domain: what each kind of token's glyphs can hold. Tokens are grouped
# by their S value, and a group keeps a set of values per other track (any
# combination of them may occur: an over-approximation, which only costs
# rules). Spaces have a set of their own glyph's values.

OTHERS = ("G", "A", "B", "C")


def group():
    return {tr: set() for tr in OTHERS}


def merge_into(J, s, sets):
    g = J.setdefault(s, group())
    for tr in OTHERS:
        g[tr] |= sets[tr]


def values(J, track):
    """(group, value) for every value of the track."""
    for s, sets in J.items():
        if track == "S":
            yield s, s
        else:
            for v in sets[track]:
                yield s, v


def size(J):
    return sum(sum(len(x) for x in sets.values()) for sets in J.values())


def compile_program(font, prog, J, SP, verbose=False):
    """Returns the domain as the program leaves it."""
    import time
    i = 0
    while i < len(prog):
        p = prog[i]
        final = getattr(p, "final", False)
        t0, n0 = time.time(), len(font.pl.lookups)
        if isinstance(p, P.Map):
            J, SP = compile_map(font, p, J, SP, final)
        elif isinstance(p, P.Derive):
            J, SP = compile_derive(font, p, J, SP, final)
        elif isinstance(p, P.Context):
            J, SP = compile_context(font, p, J, SP)
        elif isinstance(p, P.Insert):
            J, SP = compile_insert(font, p, J, SP)
        elif isinstance(p, P.RTL) and font.keyed and (keyed := keyed_rtl(font, p, J, SP)) is not None:
            assert prog[i + 1].fn is P.unwrap, "a transducer is followed by strip"
            J, SP = compile_program(font, keyed, J, SP, verbose)
            i += 1
        else:
            assert prog[i + 1].fn is P.unwrap, "a transducer is followed by strip"
            J, SP = compile_transducer(font, p, J, SP)
            i += 1
        if final:
            font.finished.add(getattr(p, "target", None) or getattr(p, "track", None))
        if font.recycling:
            font.recycle(J, SP)
        if verbose:
            print(f"{i:4} {type(p).__name__:10} {getattr(p, 'target', None) or getattr(p, 'track', '-')}  groups {len(J):6} "
                  f"values {size(J):7}  SP {len(SP):3}  glyphs {len(font.b.order):6}  "
                  f"{font.size_of(n0):8} rules  {time.time() - t0:5.1f}s", flush=True)
        i += 1
    return J, SP


KEY, OUT = "rk", "ro"      # keyed_rtl's values on its scratch track


def keyed_rtl(font, p, J, SP):
    """A right-to-left pass as smaller passes, for a small reverse chaining
    lookup: one small enough to keep out of an Extension lookup, inside
    which DirectWrite skips it (fontbuild.build_gsub).

    States that no input from the left tells apart become one (the
    automaton minimized). Then, where the step tells few of the values
    apart, the pass runs on keys: each value's key on a blank track, the
    pass on the keys, and each value's output from its key's (a Derive,
    which applies left to right), so the lookup covers keys, not values.
    Two values share a key where, in every state, they lead to the same
    state, and the same states give each of them the same output. Spaces,
    a glyph each, are their own keys. None where neither pays."""
    view = safe(p.view)
    vals = list(dict.fromkeys(v for _, v in values(J, p.track) if view(v)))
    spaces = [v for v in SP if view(v)] if p.spaces else []
    table = {v: {} for v in vals + spaces}
    states, todo = {p.init}, [p.init]
    while todo:
        s = todo.pop()
        for v in table:
            try:
                out, ns = p.step(s, v)
            except (TypeError, IndexError, KeyError, P.Impossible):
                continue
            table[v][s] = (out, ns)
            if ns not in states:
                states.add(ns)
                todo.append(ns)
    order = sorted(states, key=repr)
    # each value's output classes: which states give it the same output
    part = {}
    for v, row in table.items():
        seen = {}
        part[v] = {s: seen.setdefault(row[s][0], len(seen)) for s in order if s in row}
    sig = {v: tuple((part[v].get(s), table[v][s][1] if s in table[v] else None) for s in order) for v in vals}
    keys = {}
    for v in vals:
        keys.setdefault(sig[v], len(keys))
    key_of = {v: keys[sig[v]] for v in vals}
    inputs = [next(v for v in vals if key_of[v] == k) for k in range(len(keys))] + spaces
    # minimize: states alike in output class and next block for every input
    block = {s: 0 for s in order}
    while True:
        nsig = {s: (block[s],) + tuple((part[v].get(s), block[table[v][s][1]] if s in table[v] else None)
                                       for v in inputs) for s in order}
        ids = {}
        nblock = {s: ids.setdefault(nsig[s], len(ids)) for s in order}
        if len(ids) == len(set(block.values())):
            break
        block = nblock
    canon = {}
    for s in order:
        canon.setdefault(block[s], s)
    canon = {s: canon[block[s]] for s in order}
    n_states = len(set(canon.values()))
    use_keys = 3 * len(keys) <= 2 * len(vals)
    if not use_keys and n_states == len(order):
        return None
    font.stats.append(("keyed" if use_keys else "minimized", p.track, len(vals), len(order), n_states, len(keys)))

    def minimal(state, v):
        out, ns = p.step(state, v)
        return out, canon[ns]
    if not use_keys:
        return [P.RTL(p.track, minimal, canon[p.init], view=p.view, spaces=p.spaces), P.strip(p.track, spaces=p.spaces)]
    scratch = next((tr for tr in ("C", "B", "A") if tr != p.track
                    and all(sets[tr] == {P.BLANK} for sets in J.values())), None)
    if scratch is None:
        return None
    rep = {}                         # (key, output class) -> a state that gives it
    for v in inputs[:len(keys)]:
        for s, c in part[v].items():
            rep.setdefault((key_of[v], c), s)

    def key(x, v):
        return (KEY, key_of[v]) if v in key_of else x

    def step(state, x):
        if x[:1] != (KEY,):
            return minimal(state, x)     # a space
        v = inputs[x[1]]
        if state not in table[v]:
            raise P.Impossible
        return (OUT, x[1], part[v][state]), canon[table[v][state][1]]

    def kview(x):
        return x[:1] == (KEY,) or (x != P.BLANK and view(x))

    def output(v, x):
        if x[:1] != (OUT,):
            return v
        if key_of.get(v) != x[1]:
            raise P.Impossible
        return p.step(rep[(x[1], x[2])], v)[0]
    return [P.Derive(scratch, [p.track], key),
            P.RTL(scratch, step, canon[p.init], view=kview, spaces=p.spaces), P.strip(scratch, spaces=p.spaces),
            P.Derive(p.track, [scratch], output),
            P.Map(scratch, lambda x: P.BLANK)]


def safe(pred):
    """A predicate that is false where it can't be evaluated: on values of
    the domain no line gives."""
    def fn(v):
        try:
            return pred(v)
        except (TypeError, IndexError, KeyError, P.Impossible):
            return False
    return fn


def changed(mapping):
    return {a: b for a, b in mapping.items() if a != b}


def map_values(J, track, results):
    """The domain once each value of the track has become one of
    results[value] (values not in results stay)."""
    out = {}
    for s, sets in J.items():
        if track == "S":
            for ns in results.get(s, {s}):
                merge_into(out, ns, sets)
        else:
            new = dict(sets)
            new[track] = set()
            for v in sets[track]:
                new[track] |= results.get(v, {v})
            merge_into(out, s, new)
    return out


def compile_map(font, p, J, SP, final=False):
    mapping, results = {}, {}
    for _, v in values(J, p.track):
        if v not in results:
            nv = p.fn(v)
            results[v] = {nv}
            mapping[font.glyph(p.track, v)] = font.glyph(p.track, nv, final)
    newSP = set()
    for v in SP:
        nv = p.fn(v) if p.spaces else v
        if p.spaces:
            mapping[font.glyph("sp", v)] = font.glyph("sp", nv, final and nv[0] in FINAL)
        newSP.add(nv)
    mapping = changed(mapping)
    if mapping:
        font.pl.single(mapping)
    return map_values(J, p.track, results), newSP


def compile_derive(font, p, J, SP, final=False):
    """target = fn(target, *keys): a reverse chaining subtable for each
    combination of keys, its contexts every source glyph with that key."""
    import itertools
    ti = SLOT_INDEX[p.target]
    sis = [SLOT_INDEX[s] for s in p.sources]
    combos = defaultdict(dict)          # keys -> {target glyph: new glyph}
    members = [defaultdict(set) for _ in p.sources]   # per source: key -> glyphs
    out = {}
    for s, sets in J.items():
        by_key = []
        for k, src in enumerate(p.sources):
            d = defaultdict(set)
            for v in ([s] if src == "S" else sets[src]):
                try:
                    d[p.key(k, v)].add(v)
                except (TypeError, IndexError, KeyError, P.Impossible):
                    pass
            by_key.append(d)
        targets = [s] if p.target == "S" else sets[p.target]
        new_targets = set()
        for keys in itertools.product(*[list(d) for d in by_key]):
            hit = set()
            for v in targets:
                try:
                    nv = p.fn(v, *keys)
                    ng = font.glyph(p.target, nv, final)
                except (TypeError, IndexError, KeyError, P.Impossible):   # a token that can't occur
                    continue
                g = font.glyph(p.target, v)
                assert combos[keys].setdefault(g, ng) == ng, (p.target, v, keys)
                hit.add(nv)
            if not hit:
                continue
            for k, (key, src) in enumerate(zip(keys, p.sources)):
                members[k][key] |= {font.glyph(src, v) for v in by_key[k][key]}
            if p.target == "S":
                # the new group: its sources' values are those with these keys
                new = {tr: set(sets[tr]) for tr in OTHERS}
                for k, src in enumerate(p.sources):
                    if src != "S":
                        new[src] = set(by_key[k][keys[k]])
                for ns in hit:
                    merge_into(out, ns, new)
            new_targets |= hit
        if p.target != "S":
            new = dict(sets)
            new[p.target] = new_targets
            merge_into(out, s, new)
    combos, members = merge_classes(combos, members)
    # a context class for each key of each source
    before = sorted((k for k, si in enumerate(sis) if si < ti), key=lambda k: sis[k])
    after = sorted((k for k, si in enumerate(sis) if si > ti), key=lambda k: sis[k])
    back_cd, ahead_cd, cls = {}, {}, {}
    sees = set()
    for k in range(len(p.sources)):
        cd = back_cd if sis[k] < ti else ahead_cd
        n = max(cd.values(), default=0)
        for key, glyphs in members[k].items():
            n += 1
            cls[(k, key)] = n
            for g in glyphs:
                cd[g] = n
            sees |= glyphs
    rules = []
    for keys, mapping in combos.items():
        sees |= set(mapping)
        mapping = changed(mapping)
        if mapping:
            rules.append(([cls[(k, keys[k])] for k in before], [cls[(k, keys[k])] for k in after], mapping))
    newSP = set(SP)
    space_rule = None
    if p.spaces:
        mapping = {}
        newSP = set()
        for v in SP:
            nv = p.fn(v, *[p.key(k, v) for k in range(len(sis))])
            mapping[font.glyph("sp", v)] = font.glyph("sp", nv)
            newSP.add(nv)
        mapping = changed(mapping)
        if mapping:
            space_rule = ([], [], mapping)
            sees |= set(mapping)
    # A character's own glyph is a base, so a pass that changes or reads it
    # can't skip bases (no other base comes between a token's glyphs).
    flag = 0 if p.target == "G" or "G" in p.sources else SKELETON
    split(font, back_cd, ahead_cd, rules, space_rule, flag, sees)
    return out, newSP


def merge_classes(combos, members):
    """Keys of a source that no rule tells apart, one class: two keys
    merge where every combination with the same other keys maps the
    targets both cover alike (a combination only one has never occurs
    with the other, so it may apply to both)."""
    n = len(next(iter(combos), ()))
    for p in range(n):
        by_key = defaultdict(dict)
        for keys, m in combos.items():
            by_key[keys[p]][keys[:p] + keys[p + 1:]] = m
        classes, rep = [], {}
        for key in sorted(by_key, key=lambda k: -len(by_key[k])):
            sig = by_key[key]
            for cl in classes:
                if all(cl[1][o].get(g, x) == x for o, m in sig.items() if o in cl[1] for g, x in m.items()):
                    for o, m in sig.items():
                        cl[1].setdefault(o, {}).update(m)
                    rep[key] = cl[0]
                    break
            else:
                classes.append([key, {o: dict(m) for o, m in sig.items()}])
                rep[key] = key
        merged = defaultdict(dict)
        for keys, m in combos.items():
            merged[keys[:p] + (rep[keys[p]],) + keys[p + 1:]].update(m)
        combos = merged
        glyphs = defaultdict(set)
        for key, gs in members[p].items():
            glyphs[rep[key]] |= gs
        members[p] = glyphs
    return combos, members


def split_subtable(font, st, input_class):
    """Pipeline._split, but with each rule's own size (its lookahead too),
    and room for the class definitions, which the parts share."""
    fixed = 6 * (len(st.BacktrackClassDef.classDefs) + len(st.LookAheadClassDef.classDefs) + 2 * len(input_class))
    limit = max(4000, 56000 - fixed)
    sizes = {}
    for c in range(1, len(st.ChainSubClassSet)):
        cs = st.ChainSubClassSet[c]
        sizes[c] = 2 + sum(2 + 8 + 2 * len(r.Backtrack) + 2 * len(r.LookAhead) + 4 * r.SubstCount
                           for r in cs.ChainSubClassRule)
    chunks, cur, size = [], [], 0
    for c in range(1, len(st.ChainSubClassSet)):
        if cur and size + sizes[c] > limit:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(c)
        size += sizes[c]
    chunks.append(cur)
    if len(chunks) == 1:
        return [st]
    out = []
    for chunk in chunks:
        part = ot.ChainContextSubst()
        part.Format = 2
        renumber = {c: i + 1 for i, c in enumerate(chunk)}
        classes = {g: renumber[c] for g, c in input_class.items() if c in renumber}
        part.Coverage = font.pl.coverage(classes)
        part.BacktrackClassDef = st.BacktrackClassDef
        part.InputClassDef = font.pl._classdef(classes, fill=True)
        part.LookAheadClassDef = st.LookAheadClassDef
        part.ChainSubClassSet = [None] + [st.ChainSubClassSet[c] for c in chunk]
        part.ChainSubClassSetCount = len(part.ChainSubClassSet)
        out.append(part)
    return out


MANY = 32       # outputs of one glyph that one pass may give: more take two steps


def split(font, back_cd, ahead_cd, rules, extra, flag, sees):
    """The rules as one lookup, or, where a glyph has more than MANY
    outputs, as two: the first sends it to one of its outputs' groups (a
    glyph of this pass's own), the second to the output."""
    outs = defaultdict(set)
    for _, _, m in rules:
        for g, o in m.items():
            outs[g].add(o)
    many = {g: sorted(os) for g, os in outs.items() if len(os) > MANY}
    if not many:
        font.chain(back_cd, ahead_cd, rules + ([extra] if extra else []), flag, sees)
        return
    temp = {}
    for g, os in many.items():
        for h in range((len(os) + MANY - 1) // MANY):
            # dead track glyphs, where the font recycles them: the second
            # step leaves none of these in the text
            temp[(g, h)] = (font.recycling and font.unused()) or font.temp_mark()
    group = {(g, o): temp[(g, i // MANY)] for g, os in many.items() for i, o in enumerate(os)}
    first = [(b, a, {g: group.get((g, o), o) for g, o in m.items()}) for b, a, m in rules]
    second = [(b, a, {group[(g, o)]: o for g, o in m.items() if g in many}) for b, a, m in rules]
    font.chain(back_cd, ahead_cd, first + ([extra] if extra else []), flag, sees)
    ctx = set(back_cd) | set(ahead_cd)
    font.chain(back_cd, ahead_cd, [r for r in second if r[2]], flag, ctx | set(temp.values()))
    if font.recycling:
        font.free.extend(temp.values())


def compile_context(font, p, J, SP):
    """v = fn(previous, v): a reverse chaining rule for each kind of
    previous value (the glyph before the target among those the pass
    sees), and one for none."""
    is_target, in_view = safe(p.targets), safe(p.ctx_view)
    targets = {(p.track, v) for _, v in values(J, p.track) if is_target(v)}
    ctx = {(p.ctx_track, v) for _, v in values(J, p.ctx_track) if in_view(v)}
    if p.spaces:
        targets |= {("sp", v) for v in SP if is_target(v)}
        ctx |= {("sp", v) for v in SP if in_view(v)}
    ctx |= targets                       # a target counts as the previous value too
    by_mapping = defaultdict(set)
    results = defaultdict(set)
    for cf, cv in ctx | {(None, None)}:
        m = {}
        for tf, tv in targets:
            try:
                nv = p.fn(cv, tv)
            except (TypeError, IndexError, KeyError, P.Impossible):     # a previous value that can't come before this target
                continue
            m[font.glyph(tf, tv)] = font.glyph(tf, nv)
            results[(tf, tv)].add(nv)
        m = tuple(sorted(changed(m).items()))
        by_mapping[m].add(None if cf is None else font.glyph(cf, cv))
    default = next((dict(m) for m, glyphs in by_mapping.items() if None in glyphs), {})
    rules = []
    for m, glyphs in by_mapping.items():
        glyphs = glyphs - {None}
        m = dict(m)
        if glyphs and m != default:
            # what the default would change, kept as it is
            rules.append(({g: m.get(g, g) for g in set(m) | set(default)}, [glyphs], []))
    if default:
        rules.append((default, [], []))
    sees = {font.glyph(f, v) for f, v in ctx}
    if any(r[0] for r in rules):
        others = {font.glyph(p.track, v) for _, v in values(J, p.track)} - {font.glyph(f, v) for f, v in targets}
        if not (p.ctx_track != p.track and forward_context(font, p, by_mapping, default, targets, results, sees, others)):
            font.reverse(rules, sees)
    track_results = {v: results[(f, v)] for f, v in targets if f != "sp"}
    newSP = set()
    for v in SP:
        newSP |= results[("sp", v)] if p.spaces and is_target(v) else {v}
    return map_values(J, p.track, track_results), newSP


def forward_context(font, p, by_mapping, default, targets, results, sees, others):
    """A Context on another track as a format 2 lookup, applied left to
    right, so the previous target may already have its new value: allowed
    where fn gives the same for it as for its old value, and where no new
    value is also a value the track holds that isn't a target (`others`),
    which the lookup would then take for one. Returns whether it could be
    done."""
    if any(font.glyph(tf, nv) in others for tf, tv in targets for nv in results[(tf, tv)]
           if nv != tv):
        return False
    group_of = {}
    for i, (m, glyphs) in enumerate(by_mapping.items()):
        for g in glyphs - {None}:
            group_of[g] = i
    back_cd = {g: i + 1 for g, i in group_of.items()}
    for tf, tv in targets:
        g = font.glyph(tf, tv)
        for nv in results[(tf, tv)]:
            o = font.glyph(tf, nv)
            if o == g:
                continue
            if o in back_cd and back_cd[o] != back_cd.get(g):
                return False
            for xf, xv in targets:
                try:
                    if p.fn(nv, xv) != p.fn(tv, xv):
                        return False
                except (TypeError, IndexError, KeyError, P.Impossible):
                    return False
            if g in back_cd:
                back_cd[o] = back_cd[g]
    rules = []
    for i, (m, glyphs) in enumerate(by_mapping.items()):
        m = dict(m)
        if glyphs - {None} and m != default:
            rules.append(([i + 1], [], {g: m.get(g, g) for g in set(m) | set(default)}))
    if default:
        rules.append(([], [], default))
    outputs = {o for _, _, m in rules for o in m.values()}
    font.chain(back_cd, {}, rules, SKELETON, sees | outputs)
    return True


def compile_transducer(font, p, J, SP):
    """A transducer and the strip after it."""
    inputs = {}
    view = safe(p.view)
    for _, v in values(J, p.track):
        if view(v):
            inputs[font.glyph(p.track, v)] = (p.track, v)
    if p.spaces:
        for v in SP:
            if view(v):
                inputs[font.glyph("sp", v)] = ("sp", v)
    temp = {}                            # (family, value, state) -> temporary glyph

    def step(state, sym):
        family, v = sym
        try:
            out, ns = p.step(state, v)
        except (TypeError, IndexError, KeyError, P.Impossible):   # an input that can't come in this state
            return mp.IMPOSSIBLE
        key = (family, out, ns)
        if key not in temp:
            temp[key] = font.temp_glyph(len(temp))
        return temp[key], ns
    run = font.pl.rtl if isinstance(p, P.RTL) else font.pl.ltr
    outputs, states = run(inputs, step, p.init)
    meaning = {g: key for key, g in temp.items()}
    font.pl.single({g: font.glyph(family, out) for (family, out, ns), g in temp.items()})
    outs = defaultdict(set)              # what each input can become
    for (g, s), o in outputs.items():
        outs[inputs[g]].add(meaning[o][1])
    newSP = set()
    for v in SP:
        newSP |= outs[("sp", v)] if ("sp", v) in outs else {v}
    font.stats.append((type(p).__name__, p.track, len(inputs), len(states), len(temp)))
    return map_values(J, p.track, {v: o for (f, v), o in outs.items() if f != "sp"}), newSP


def compile_insert(font, p, J, SP):
    """Virtual tokens: a Derive gives each character's glyph (for those
    before it) and its C track (for those after) a glyph of its own, which
    a multiple substitution then replaces with the token's glyph or track
    and the virtual tokens' five glyphs each."""
    def safe2(fn):
        def k(s, b):
            try:
                return tuple(fn(s, b))
            except (TypeError, IndexError, KeyError, P.Impossible):
                return ()
        return k
    before, after = safe2(p.before), safe2(p.after)
    J0 = J
    J, SP = compile_derive(font, P.Derive("G", ["S", "B"], lambda g, s, b: g + (before(s, b),) if before(s, b) else g),
                           J, SP)
    J, SP = compile_derive(font, P.Derive("C", ["S", "B"], lambda c, s, b: ("ins", after(s, b)) if after(s, b) else c),
                           J, SP)
    vg = font.glyph("G", ("g", "", "V"))

    def token(v):
        return [vg, font.glyph("S", v)] + [font.glyph(tr, P.BLANK) for tr in "ABC"]
    mapping = {}
    for s, sets in J.items():
        for g in sets["G"]:
            if len(g) > 3:
                mapping[font.glyph("G", g)] = [x for v in g[3] for x in token(v)] + [font.glyph("G", g[:3])]
        for c in sets["C"]:
            if c[0] == "ins":
                mapping[font.glyph("C", c)] = [font.glyph("C", P.BLANK)] + [x for v in c[1] for x in token(v)]
    font.pl.add(fb.lookup(2, [fb.multiple(mapping)]))
    out = {s: {tr: set(x) for tr, x in sets.items()} for s, sets in J0.items()}
    for s, sets in J0.items():
        for b in sets["B"]:
            for v in before(s, b) + after(s, b):
                merge_into(out, v, {"G": {("g", "", "V")}, "A": {P.BLANK}, "B": {P.BLANK}, "C": {P.BLANK}})
    return out, SP


# the first lookups: commands, then the tracks ----------------------------------

def commands(font):
    """\\frac, \\sqrt and \\overline get their own backslash and letters; a symbol's
    backslash becomes the symbol's own glyph (until the final passes) and
    its letters hide. The substitutions it calls are the passes' pool's
    (Font.nested), not a lookup each: one for each symbol's backslash took
    180."""
    b, cmap = font.b, font.cmap
    letters = {cmap[ord(c)] for c in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"}
    hid = font.glyph("G", ("hid",))
    to_hid = font.nested({g: hid for g in letters})
    letter_of = {name: font.nested({cmap[ord(c)]: font.char_glyph(("g", c, P.LETTERS[name])) for c in name})
                 for name in L.COMMANDS}
    # \\vec{AB}: over two or more letters and nothing else, a wide arrow's
    # letters (layout.wide_vecs)
    alpha = {cmap[ord(c)] for c in font.chars if L.is_letter(c)}
    wide = font.nested({cmap[ord(c)]: font.char_glyph(("g", c, P.WIDE)) for c in "vec"})
    lb, rb = {cmap[ord("{")]}, {cmap[ord("}")]}
    names = list(L.COMMANDS) + list(L.SYMBOLS) + list(L.OPERATORS)
    rules = []
    bs = cmap[ord("\\")]
    bs_hid = font.nested({bs: hid})
    # \\left( and \\right) first: a shorter name's rule (\\le followed by a
    # letter) would stop them
    left = [font.nested({cmap[ord(c)]: font.char_glyph(("g", c, "Ll"))}) for c in "left"]
    for d in L.LEFT:
        seq = [{bs}] + [{cmap[ord(c)]} for c in "left" + d]
        rules.append(([], seq, [], [(0, font.nested({bs: font.char_glyph(("g", "\\", "E"))}))] +
                      [(k + 1, left[k]) for k in range(4)] +
                      [(5, font.nested({cmap[ord(d)]: font.char_glyph(("g", d, "Eo"))}))]))
    right = font.nested({cmap[ord(c)]: font.char_glyph(("g", c, P.RIGHT)) for c in "right" + L.RIGHT})
    for d in L.RIGHT:
        seq = [{bs}] + [{cmap[ord(c)]} for c in "right" + d]
        rules.append(([], seq, [], [(0, font.nested({bs: font.char_glyph(("g", "\\", "E" + d))}))] +
                      [(k, right) for k in range(1, 7)]))
    for name in sorted(names, key=lambda n: -len(n)):
        seq = [{bs}] + [{cmap[ord(c)]} for c in name]
        rules.append(([], seq, [letters], []))                  # a longer name: not this command
        if name in L.OPERATORS:
            # the backslash hides, and the first letter is a symbol two characters long
            first = font.nested({cmap[ord(name[0])]: font.char_glyph(("g", name[0], "Y2"))})
            rules.append(([], seq, [], [(0, bs_hid), (1, first)]))
            continue
        if name in L.COMMANDS:
            head, letter = font.char_glyph(("g", "\\", P.HEADS[name])), letter_of[name]
        else:
            tag = f"Y{1 + len(name)}"
            head = font.char_glyph(("g", L.SYMBOLS[name], tag))
            letter = to_hid
        first = font.nested({bs: head})
        if name == "vec":
            for n in range(L.MAX_CHARS, 1, -1):
                rules.append(([], seq, [lb] + [alpha] * n + [rb], [(0, first)] + [(k, wide) for k in range(1, 4)]))
        rules.append(([], seq, [], [(0, first)] + [(k, letter) for k in range(1, len(seq))]))
    for alias, name in L.ALIASES.items():                       # \\dfrac: \\frac's head and letters
        seq = [{bs}] + [{cmap[ord(c)]} for c in alias]
        letter = font.nested({cmap[ord(c)]: font.char_glyph(("g", c, P.LETTERS[name])) for c in alias})
        rules[:0] = [([], seq, [letters], []),
                     ([], seq, [], [(0, font.nested({bs: font.char_glyph(("g", "\\", P.HEADS[name]))}))] +
                      [(k, letter) for k in range(1, len(seq))])]
    hid_all = font.nested({g: hid for g in letters | lb | rb})
    for c, sym in L.DOUBLE_STRUCK.items():                      # \\mathbb{R}: a symbol, the rest hides
        seq = [{bs}] + [{cmap[ord(x)]} for x in "mathbb{" + c + "}"]
        rules.insert(0, ([], seq, [], [(0, font.nested({bs: font.char_glyph(("g", sym, "Y10"))}))] +
                         [(k, hid_all) for k in range(1, 10)]))
    for c, sym in L.ESCAPES.items():                            # \\{: a symbol, and the brace hides
        g = cmap[ord(c)]
        rules.append(([], [{bs}, {g}], [], [(0, font.nested({bs: font.char_glyph(("g", sym, "Y2"))})),
                                            (1, font.nested({g: hid}))]))
    font.pl.add(fb.lookup(6, [font.pl.chain_rule(*r) for r in rules]))


def initial(font):
    """The joint domain before the passes, and the lookup that gives every
    character its tracks."""
    J = {}
    cmap = font.cmap
    blank = P.BLANK

    def add(g, s):
        merge_into(J, s, {"G": {g}, "A": {blank}, "B": {blank}, "C": {blank}})
    kinds = {"{": ("O",), "}": ("C",), "^": ("P",), "_": ("B",)}
    for ch in font.chars:
        add(("g", ch, None), kinds.get(ch, ("c",)))
    for name, head in P.HEADS.items():
        add(("g", "\\", head), (head,))
        for c in name:
            add(("g", c, P.LETTERS[name]), (P.LETTERS[name],))
    for c in "vec":                     # \\vec{AB}'s (commands)
        add(("g", c, P.WIDE), (P.WIDE,))
    for name, ch in L.SYMBOLS.items():
        add(("g", ch, f"Y{1 + len(name)}"), ("Y", 1 + len(name)))
    for ch in sorted({n[0] for n in L.OPERATORS} | set(L.ESCAPES.values())):
        add(("g", ch, "Y2"), ("Y", 2))
    for ch in L.DOUBLE_STRUCK.values():
        add(("g", ch, "Y10"), ("Y", 10))
    for alias, name in L.ALIASES.items():
        for c in alias:
            add(("g", c, P.LETTERS[name]), (P.LETTERS[name],))
    for d in L.LEFT:                    # \\left('s ( opens a group, and \\right's backslash closes one
        add(("g", d, "Eo"), ("O",))
    for d in L.RIGHT:
        add(("g", "\\", "E" + d), ("C",))
    for c in sorted(set("right" + L.RIGHT)):
        add(("g", c, P.RIGHT), (P.RIGHT,))
    mapping = {}
    for s, sets in J.items():
        for gv in sets["G"]:
            g = font.glyph("G", gv)
            mapping[g] = [g, font.glyph("S", s)] + [font.glyph(tr, blank) for tr in "ABC"]
    SP = {(" ",)}
    mapping[cmap[0x20]] = [font.glyph("sp", (" ",))]
    font.pl.add(fb.lookup(2, [fb.multiple(mapping)]))
    return J, SP


def relaxed_commands(font):
    """The relaxed notation's (relaxed.lex): a two-character symbol's first
    character becomes the symbol and the second hides; "sqrt(" after no
    letter, digit, point or "_" gets a root's glyphs, as \\sqrt has, and
    an accent's name before "(" its glyphs (front.accent_tag): whether its
    parentheses hold only letters is the passes' to say."""
    cmap = font.cmap
    hid = font.glyph("G", ("hid",))
    rules = []
    for two, sym in R.SYMBOLS.items():
        a, b = cmap[ord(two[0])], cmap[ord(two[1])]
        head = font.char_glyph(("g", sym, "Y2"))
        rules.append(([], [{a}, {b}], [], [(0, font.pl.nested({a: head})), (1, font.pl.nested({b: hid}))]))
    font.pl.add(fb.lookup(6, [font.pl.chain_rule(*r) for r in rules]))
    word = {cmap[ord(c)] for c in font.chars if c.isalnum() or c in "._"}
    paren = {cmap[ord("(")]}
    rules = []
    for name in R.COMMANDS:          # (ddot before dot doesn't matter: dot's needs no letter before it)
        seq = [{cmap[ord(c)]} for c in name]
        if name == "sqrt":
            tags = ["R", "Ls", "Ls", "Ls"]
        else:
            tags = [front.accent_tag(k, name) for k in range(len(name))]
        subs = [(k, font.pl.nested({cmap[ord(c)]: font.char_glyph(("g", c, tag))}))
                for k, (c, tag) in enumerate(zip(name, tags))]
        rules += [([word], seq, [paren], []), ([], seq, [paren], subs)]
    font.pl.add(fb.lookup(6, [font.pl.chain_rule(*r) for r in rules]))


def relaxed_initial(font):
    """As initial(), with each character's class (front.char_class) for S."""
    J = {}
    cmap = font.cmap
    blank = P.BLANK

    def add(g, s):
        merge_into(J, s, {"G": {g}, "A": {blank}, "B": {blank}, "C": {blank}})
    for ch in font.chars:
        add(("g", ch, None), front.char_class(ch))
    add(("g", "s", "R"), ("R",))
    for c in "qrt":
        add(("g", c, "Ls"), ("Ls", c))
    for name in R.ACCENTS:
        for k, c in enumerate(name):
            add(("g", c, front.accent_tag(k, name)), front.accent_class(k, c))
    for sym in R.SYMBOLS.values():
        add(("g", sym, "Y2"), ("Y",))
    mapping = {}
    for s, sets in J.items():
        for gv in sets["G"]:
            g = font.glyph("G", gv)
            mapping[g] = [g, font.glyph("S", s)] + [font.glyph(tr, blank) for tr in "ABC"]
    SP = {(" ",)}
    mapping[cmap[0x20]] = [font.glyph("sp", (" ",))]
    font.pl.add(fb.lookup(2, [fb.multiple(mapping)]))
    return J, SP


# GPOS --------------------------------------------------------------------------

def char_top(gs, name):
    """How high a glyph's outline reaches: its accent goes above
    (layout.accent_offset)."""
    bp = BoundsPen(gs)
    gs[name].draw(bp)
    return bp.bounds[3] if bp.bounds else L.HEIGHT[0]


def anchor(x, y):
    return otl.buildAnchor(round(x), round(y))


def gpos(font):
    b = font.b
    finals = dict(font.anchor)            # glyph -> descriptor
    gid = b.gid
    lookups = []
    sets = []

    top = []

    def lookup(kind, subtables, flag=0, glyphs=None, nested=False):
        lk = otl.buildLookup(subtables, flag | (FILTER if glyphs is not None else 0),
                             None if glyphs is None else font.pl.first_set + len(font.pl.mark_sets) + len(sets))
        if glyphs is not None:
            sets.append(set(glyphs))
        lookups.append(lk)
        if not nested:
            top.append(len(lookups) - 1)
        return len(lookups) - 1

    by_kind = defaultdict(dict)
    for g, v in finals.items():
        by_kind[v[0]][g] = v

    # heights in flow
    flow_bases = [g for g, v in finals.items()
                  if (v[0] in ("glyph", "radical", "delim") and v[-1] == "b") or v[0] in ("root", "qbase", "fendbase")]
    ys = by_kind["y"]
    accents = by_kind["acc"]
    flow_accents = {g for g, v in accents.items() if v[3] == "b"}
    followers = set(by_kind["dx@fend"]) | flow_accents    # placed, not attached: below
    rules = []
    for g, v in sorted(ys.items()):
        single = lookup(1, [otl.buildSinglePosSubtable({x: otl.buildValue({"YPlacement": v[1]})
                                                        for x in flow_bases + sorted(followers)}, b.ids)],
                        nested=True)
        rules.append(chain_pos([set(flow_bases)], [{g}], [(0, single)], font))
        if followers:           # a fraction's end's mark, or an accent, follows its base's height
            rules.append(chain_pos([followers], [], [(0, single)], font, behind=[{g}]))
    if rules:
        lookup(8, rules, 0, set(ys) | set(flow_bases) | followers)
    # An accent in flow, unattached, as a fraction's end's mark is (below):
    # raised by as much as its character reaches (layout.accent_offset), a
    # rule for each height that characters reach. Its glyph is drawn from
    # where the pen is once past the character (Font.make_final).
    by_top = defaultdict(set)
    for g, v in finals.items():
        if v[0] == "glyph" and v[3] == "b":
            by_top[font.top(v[1])].add(g)
    rules = []
    for height, chars in sorted(by_top.items()) if flow_accents else ():
        single = lookup(1, [otl.buildSinglePosSubtable(
            {a: otl.buildValue({"YPlacement": L.accent_offset(height, accents[a][2])[1]}) for a in flow_accents},
            b.ids)], nested=True)
        rules.append(chain_pos([flow_accents], [], [(0, single)], font, behind=[chars]))
    if rules:
        lookup(8, rules, 0, flow_accents)
    # advances
    adv = {g: otl.buildValue({"XAdvance": v[1] * L.UNIT}) for g, v in by_kind["adv"].items()}
    adv.update({g: otl.buildValue({"XAdvance": 2 * v[1] * L.UNIT}) for g, v in by_kind["fendbase"].items()})
    if adv:
        lookup(1, [otl.buildSinglePosSubtable(adv, b.ids)])
    rules = []
    fendbases = set(by_kind["fendbase"])
    by_advance = {}             # one rule per advance: a binomial's often equals a fraction's
    for g, v in sorted(by_kind["dx@fend"].items()):
        p = v[2] if len(v) > 2 else 0               # a binomial's parenthesis
        by_advance.setdefault(2 * v[1] + 4 + 2 * p, set()).add(g)
    for advance, gs in by_advance.items():
        single = lookup(1, [otl.buildSinglePosSubtable({x: otl.buildValue({"XAdvance": advance * L.UNIT}) for x in fendbases}, b.ids)],
                        nested=True)
        rules.append(chain_pos([fendbases], [gs], [(0, single)], font))
    if rules:
        lookup(8, rules, 0, set(by_kind["dx@fend"]) | fendbases)
    # A fraction's end's mark, unattached: DirectWrite attaches a mark only to
    # a base that starts its cluster, and an inserted closer's base doesn't.
    # The pen is past the base, 2*wN + 2*pad + 4 + 2*p 30s on from it, and the
    # mark goes 2 + 2*wN + (p + 2*pad + 1 if p else pad) 30s on from it.
    place = {}
    for g, v in by_kind["dx@fend"].items():
        p = v[2] if len(v) > 2 else 0
        place[g] = otl.buildValue({"XPlacement": -(1 + p if p else 2 + v[1]) * L.UNIT})
    if place:
        lookup(1, [otl.buildSinglePosSubtable(place, b.ids)])
    # marks on bases
    marks, bases = {}, {}
    for g, v in by_kind["dx@root"].items():
        marks[g] = (0, anchor(-v[1] * L.UNIT, 0))
    for g, v in by_kind["at@base"].items():
        marks[g] = (1, anchor(0, 0))
    for g in by_kind["root"]:
        bases[g] = {0: anchor(0, 0)}
    for g in by_kind["qbase"]:
        bases[g] = {1: anchor(0, 0)}
    if marks and bases:
        lookup(4, [otl.buildMarkBasePosSubtable(marks, bases, b.ids)])
    # chains
    members = {}
    for g, v in finals.items():
        if v[0] in ("glyph", "radical", "delim") and v[-1] == "m":
            members[g] = anchor(0, 0)
        elif v[0] == "dx":
            members[g] = anchor(-v[1] * L.UNIT, 0)
        elif v[0] == "dy":
            members[g] = anchor(0, -v[1])
        elif v[0] == "dxy":
            members[g] = anchor(-v[1] * L.UNIT, -v[2])
    links = dict.fromkeys(list(members) + list(by_kind["dx@root"]))
    lookup(6, [mark_mark({g: (0, a) for g, a in members.items()}, {g: {0: anchor(0, 0)} for g in links}, gid)],
           0, set(members) | set(links))
    # ink
    inks = by_kind["ink"]
    movers = [g for g, v in finals.items() if v[0] in ("dx", "dy", "dxy", "dx@root", "dx@fend", "at@base")]
    ink_parents = {g: {0: anchor(0, 0)} for g in movers}
    for g, v in inks.items():
        _, band, direction, start, length, digit, *_ = v
        end = (start + (length if direction == "R" else -length)) * L.UNIT
        ink_parents[g] = {0: anchor(end, 0)}
    parens = by_kind["paren"]          # hang off movers as ink does, and nothing hangs off them
    if inks or parens:
        lookup(6, [mark_mark({g: (0, anchor(0, 0)) for g in list(inks) + list(parens)}, ink_parents, gid)], 0,
               set(inks) | set(parens) | set(movers))
    # an accent in a chain, on its character, which comes first of the token's glyphs
    chain_accents = {g for g, v in accents.items() if v[3] == "m"}
    chain_chars = {g: {0: anchor(*L.accent_offset(font.top(v[1]), v[2]))} for g, v in finals.items()
                   if v[0] == "glyph" and v[3] == "m"}
    if chain_accents:
        lookup(6, [mark_mark({g: (0, anchor(0, 0)) for g in chain_accents}, chain_chars, gid)], 0,
               chain_accents | set(chain_chars))
    t = newTable("GPOS")
    t.table = ot.GPOS()
    t.table.Version = 0x00010000
    t.table.LookupList = ot.LookupList()
    t.table.LookupList.Lookup = lookups
    t.table.LookupList.LookupCount = len(lookups)
    features_and_scripts(t.table, "mark", top)
    return t, sets


def chain_pos(back, inputs, records, font, ahead=None, behind=()):
    """A format 3 chaining positioning rule. With back given as the input
    and inputs as the lookahead, as gpos() calls it; behind, the backtrack
    (nearest first)."""
    st = ot.ChainContextPos()
    st.Format = 3
    st.BacktrackCoverage = [font.pl.coverage(x) for x in behind]
    st.InputCoverage = [font.pl.coverage(back[0])]
    st.LookAheadCoverage = [font.pl.coverage(x) for x in inputs]
    st.BacktrackGlyphCount, st.InputGlyphCount, st.LookAheadGlyphCount = \
        len(st.BacktrackCoverage), 1, len(st.LookAheadCoverage)
    st.PosLookupRecord = []
    for pos, idx in records:
        r = ot.PosLookupRecord()
        r.SequenceIndex, r.LookupListIndex = pos, idx
        st.PosLookupRecord.append(r)
    st.PosCount = len(st.PosLookupRecord)
    return st


def mark_mark(marks, bases, gid):
    """MarkMarkPos format 1: marks {glyph: (class, anchor)} attach to
    the mark before them, bases {glyph: {class: anchor}}."""
    st = ot.MarkMarkPos()
    st.Format = 1
    m1 = sorted(marks, key=gid)
    m2 = sorted(bases, key=gid)
    st.Mark1Coverage = otl.buildCoverage(m1, {g: gid(g) for g in m1})
    st.Mark2Coverage = otl.buildCoverage(m2, {g: gid(g) for g in m2})
    classes = sorted({c for c, _ in marks.values()})
    st.ClassCount = len(classes)
    st.Mark1Array = otl.buildMarkArray({g: marks[g] for g in m1}, {g: gid(g) for g in m1})
    st.Mark2Array = ot.Mark2Array()
    st.Mark2Array.Mark2Record = []
    for g in m2:
        rec = ot.Mark2Record()
        rec.Mark2Anchor = [bases[g].get(c) for c in classes]
        st.Mark2Array.Mark2Record.append(rec)
    st.Mark2Array.Mark2Count = len(m2)
    return st


def features_and_scripts(table, tag, indices):
    table.FeatureList = ot.FeatureList()
    fr = ot.FeatureRecord()
    fr.FeatureTag = tag
    fr.Feature = ot.Feature()
    fr.Feature.FeatureParams = None
    fr.Feature.LookupListIndex = indices
    fr.Feature.LookupCount = len(indices)
    table.FeatureList.FeatureRecord = [fr]
    table.FeatureList.FeatureCount = 1
    table.ScriptList = ot.ScriptList()
    table.ScriptList.ScriptRecord = []
    for s in ("DFLT", "grek", "latn"):
        sr = ot.ScriptRecord()
        sr.ScriptTag = s
        sr.Script = ot.Script()
        ls = sr.Script.DefaultLangSys = ot.LangSys()
        ls.ReqFeatureIndex, ls.FeatureIndex, ls.FeatureCount = 0xFFFF, [0], 1
        sr.Script.LangSysRecord, sr.Script.LangSysCount = [], 0
        table.ScriptList.ScriptRecord.append(sr)
    table.ScriptList.ScriptCount = len(table.ScriptList.ScriptRecord)


# assembling ---------------------------------------------------------------------

def build(base=BASE, verbose=False, relaxed=False):
    return build_font(Font(base, relaxed), verbose, relaxed)


def build_font(font, verbose=False, relaxed=False):
    """relaxed: the relaxed notation's font (relaxed.py, front.py)."""
    font.recycling = True
    if relaxed:
        font.keyed = True
        font.pool_cap = RELAXED_POOL_CAP
        relaxed_commands(font)
        J, SP = relaxed_initial(font)
        prog = front.front() + P.program(relaxed=True)
    else:
        font.pool_cap = POOL_CAP
        commands(font)
        J, SP = initial(font)
        prog = P.program()
    J, SP = compile_program(font, prog, J, SP, verbose)
    if verbose:
        for m in font.mult:
            print("derive", *m)
        for s in font.stats:
            print("transducer", *s)
        subtables = sum(len(lk.SubTable) for lk in font.pl.lookups)
        print(f"{len(J)} kinds of token at the end, {len(font.b.order)} glyphs, {len(font.pl.lookups)} GSUB lookups "
              f"({len(font.pool)} pooled), {subtables} subtables, {font.rules} format 2 rules")
    # (the lookups' filtering sets are numbered after the base font's)
    font.pl.lookups, font.pl.top, _, added = ruleorder.order(
        font.pl.lookups, font.pl.top, font.b.gdef_class, [()] * font.pl.first_set + font.pl.mark_sets,
        font.pl.coverage, [[font.cmap[ord(c)] for c in x if ord(c) in font.cmap] for x in samples.typical(relaxed)])
    if verbose:
        print("ordered the rules, adding", ", ".join(f"{n} {what}" for what, n in added.items()))
    # DirectWrite skips reverse chaining lookups inside Extension ones; the
    # relaxed notation's fit outside them once keyed (keyed_rtl).
    gsub = fb.build_gsub(font.pl.lookups, font.pl.top, feature="calt", scripts=("DFLT", "grek", "latn"),
                         unwrapped=(8,))
    gp, gp_sets = gpos(font)
    return finish(font, gsub, gp, gp_sets, "Fontlex Relaxed Math" if relaxed else "Fontlex Math")


def finish(font, gsub, gp, gp_sets, family="Fontlex Math"):
    b = font.b
    f = b.font
    b._clear_bad_window(gsub)
    f.setGlyphOrder(b.order)
    b.glyf.glyphOrder = b.order
    for name, g in b.glyphs.items():
        b.glyf[name] = g
        b.hmtx[name] = b.metrics[name]
    for name, g in b.glyphs.items():
        # A scaled glyph's (or a drawn one's) left side bearing is its left
        # edge: Chrome on macOS clips the glyph there.
        if g.isComposite() or g.numberOfContours > 0:
            g.recalcBounds(b.glyf)
            b.hmtx[name] = (b.metrics[name][0], g.xMin)
    gdef = f["GDEF"].table
    cd = gdef.GlyphClassDef.classDefs
    for name in b.order:
        cd[name] = b.classes.get(name, cd.get(name) or 1)
    if gdef.Version < 0x00010002 or gdef.MarkGlyphSetsDef is None:
        gdef.Version = 0x00010002
        gdef.MarkGlyphSetsDef = ot.MarkGlyphSetsDef()
        gdef.MarkGlyphSetsDef.MarkSetTableFormat = 1
        gdef.MarkGlyphSetsDef.Coverage = []
    assert len(gdef.MarkGlyphSetsDef.Coverage) == font.pl.first_set
    for glyphs in font.pl.mark_sets + gp_sets:
        cov = ot.Coverage()
        cov.glyphs = sorted(glyphs, key=b.gid)
        gdef.MarkGlyphSetsDef.Coverage.append(cov)
    gdef.MarkGlyphSetsDef.MarkSetCount = len(gdef.MarkGlyphSetsDef.Coverage)
    if hasattr(gdef, "MarkAttachClassDef"):
        gdef.MarkAttachClassDef = None
    f["GSUB"] = gsub
    f["GPOS"] = gp
    post = f["post"]
    post.formatType = 2.0
    post.extraNames, post.mapping = [], {}
    import fontlex
    fontlex.set_family_name(f, family)
    fb.spread_aliases(f)       # before named(): the order is by the working names
    return named(f, font.shown)


def named(f, shown):
    """The font with each reused glyph (Font.reuse) named for what it
    draws, as verify.py reads it. Tables refer to glyphs by id, so only the
    names change: the font is written and read back with the new glyph
    order, and only `post` is compiled again."""
    if not shown:
        return f
    data = io.BytesIO()
    f.save(data)
    data.seek(0)
    g = TTFont(data, recalcTimestamp=False)      # tables are read when used: the rest are copied
    g.setGlyphOrder([shown.get(n, n) for n in g.getGlyphOrder()])
    return g


def tuples(x):
    return tuple(tuples(y) for y in x) if isinstance(x, list) else x


class Placed:
    """What gpos() needs of a Font, read back from a built font and its
    sidecar (OUT.json), to rebuild only GPOS."""
    def __init__(self, font, side):
        order = font.getGlyphOrder()
        self.anchor = {name: tuples(d) for name, d in side["finals"]}
        self.b = type("B", (), {})()
        self.b.ids = {name: i for i, name in enumerate(order)}
        self.b.gid = self.b.ids.__getitem__
        self.pl = type("PL", (), {})()
        self.pl.first_set, self.pl.mark_sets = side["gsub_sets"], []
        self.pl.coverage = lambda glyphs: mp.Pipeline.coverage(self.pl, glyphs)
        self.pl.gid = self.b.gid
        self.gs, self.cmap = font.getGlyphSet(), font.getBestCmap()

    def top(self, ch):
        return char_top(self.gs, self.cmap[ord(ch)])


def rebuild_gpos(path):
    import json
    f = TTFont(path)
    side = json.load(open(path + ".json"))
    placed = Placed(f, side)
    gp, sets = gpos(placed)
    gdef = f["GDEF"].table
    cov = gdef.MarkGlyphSetsDef.Coverage[:side["gsub_sets"]]
    for glyphs in sets:
        c = ot.Coverage()
        c.glyphs = sorted(glyphs, key=placed.b.gid)
        cov.append(c)
    gdef.MarkGlyphSetsDef.Coverage, gdef.MarkGlyphSetsDef.MarkSetCount = cov, len(cov)
    f["GPOS"] = gp
    return f


def main():
    import json
    if os.environ.get("PYTHONHASHSEED") != "0":
        # the same font every time: set order follows string hashes
        os.environ["PYTHONHASHSEED"] = "0"
        os.execv(sys.executable, [sys.executable] + sys.argv)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out")
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--sidecar", action="store_true", help="also write OUT.json, for --gpos-only")
    ap.add_argument("--gpos-only", action="store_true", help="rebuild only OUT's GPOS (from OUT.json)")
    ap.add_argument("--relaxed", action="store_true", help="the relaxed notation's font (relaxed.py)")
    args = ap.parse_args()
    if args.gpos_only:
        f = rebuild_gpos(args.out)
    else:
        font = Font(args.base, args.relaxed)
        f = build_font(font, verbose=True, relaxed=args.relaxed)
        if args.sidecar:
            json.dump({"gsub_sets": font.pl.first_set + len(font.pl.mark_sets),
                       "finals": sorted([font.shown.get(name, name), d] for name, d in font.anchor.items())},
                      open(args.out + ".json", "w"))
    f.save(args.out)
    # (counted in the saved file: named() has saved the font once already, so f may hold wrapped ones too)
    if fb.reverse_chaining(TTFont(args.out, lazy=True))[1]:
        sys.exit(f"{args.out}: saving put reverse chaining lookups inside Extension ones, which DirectWrite skips")
    f.flavor = "woff2"
    f.save(os.path.splitext(args.out)[0] + ".woff2")
    print(f"wrote {args.out} and .woff2: {len(f.getGlyphOrder())} glyphs, {os.path.getsize(args.out)} bytes")


if __name__ == "__main__":
    main()

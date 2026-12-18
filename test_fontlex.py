#!/usr/bin/env python3
"""Check a compiled Fontlex font against the reference lexer.

Shapes text and compares, character by character, the state/word set encoded
in each output glyph with what the spec's DFA says it should be. Two shapers
are supported: HarfBuzz (Chrome, Firefox, Android) and, on macOS, Core Text
(Safari and native Mac apps; needs pyobjc-framework-CoreText).

With --base, it also checks positioning: the compiled font must place every
glyph exactly where the base font (minus the tables fontlex drops) places the
same base glyph, so kerning and mark anchors survive the lexer's substitutions.
One exception, Core Text only: where the base font has no anchor for a mark,
Core Text improvises a position for the original mark glyph but not for a
lexed variant, so those marks are skipped and counted.

    python test_fontlex.py specs/python.yaml build/Fontlex-Python.ttf \
        [--base fonts/JetBrainsMono-Regular.ttf] [--shaper harfbuzz] \
        [--shaper coretext] [--n 20000]
"""

import argparse
import atexit
import copy
import io
import os
import queue
import random
import subprocess
import sys
import tempfile
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables

from fontlex import (BRACKET_SETS, BRACKET_SUFFIX, DROPPED_TABLES, RULER_PREFIX, RULER_SUFFIX, START_SUFFIX,
                     SUFFIX, SYLLABLE_INFIX, UNMATCHED, WORD_SUFFIX, Model, _unify_gpos_scripts, load_spec,
                     subset_font)

HAND_CASES = [
    'def f(x): return x + 1',
    'define = 3; undef = 4; deff = 5',
    'if x is not None and isinstance(y, int): pass',
    'island is is_ok isinstance',
    'x1 = 12 + 0x1F + 3.14 + 1_000',
    's = "a # not a comment" # a comment with "quotes"',
    "t = 'it\\'s' + \"say \\\"hi\\\"\" + 'end'",
    'u = "back\\\\" + x',
    '@app.route("/")',
    'print(len(range(10)))',
    'π = 3.14159  # unicode ident-ish: π is "other"',
    'класс = "строка"  # кириллица',
    '"unterminated string here',
    '# whole line comment',
    'lambda: yield from self.items',
    'True False None',
    '',
    'a',
    '"',
    '\\',
    'q́ = "x̣" + j̈',   # marks with no precomposed glyph
    'a中1 + "😀s" # 中',                # chars the font lacks reset the lexer
    'x = a / b // comment */ "not a string"',
    'f(/* block * with ** stars */ 1, `tpl ${x} \\` end`)',
    '/* unterminated block',
    '**/ */ /*/ x',
]

# Combining marks, and letters that have no precomposed form with them.
MARKS = ["́", "̣", "̈", "̱"]


def unruled(name: str) -> str:
    """The glyph a space past the ruler, or a bracket drawn in a bracket
    color, stands for."""
    name = name.split(BRACKET_SUFFIX)[0]
    return name[:-len(RULER_SUFFIX)] if name.endswith(RULER_SUFFIX) else name


def bracket_of(name: str) -> str | None:
    """How the bracket passes drew a glyph: a depth color ("1", "2", ...),
    UNMATCHED, or None (as the lexer did)."""
    return name.split(BRACKET_SUFFIX)[1] if BRACKET_SUFFIX in name else None


def lexed(glyphs, order):
    """The shaped glyphs without the ruler's own (its slots and bars)."""
    return [g for g in glyphs if g[0] is None or not order[g[0]].startswith(RULER_PREFIX)]


def glyph_info(name: str, start: str):
    name = unruled(name)
    if WORD_SUFFIX in name:
        base, wset = name.split(WORD_SUFFIX)
        return "WORD", wset
    for infix in (SUFFIX, START_SUFFIX):
        if infix in name:
            return name.split(infix)[1], None
    return start, None


def base_name(name: str) -> str:
    name = unruled(name)
    for infix in (WORD_SUFFIX, START_SUFFIX, SYLLABLE_INFIX, SUFFIX):
        name = name.split(infix)[0]
    return name


def anchored_pairs(tt: TTFont) -> set[tuple[str, str]]:
    """(glyph, mark) pairs the font's GPOS attaches with an anchor."""
    pairs: set[tuple[str, str]] = set()
    if "GPOS" not in tt:
        return pairs
    for lookup in tt["GPOS"].table.LookupList.Lookup:
        for st in lookup.SubTable:
            kind = lookup.LookupType
            if kind == 9:
                kind, st = st.ExtensionLookupType, st.ExtSubTable
            if kind == 4:
                marks, bases = st.MarkCoverage.glyphs, st.BaseCoverage.glyphs
                anchors = [r.BaseAnchor for r in st.BaseArray.BaseRecord]
                classes = [r.Class for r in st.MarkArray.MarkRecord]
            elif kind == 6:
                marks, bases = st.Mark1Coverage.glyphs, st.Mark2Coverage.glyphs
                anchors = [r.Mark2Anchor for r in st.Mark2Array.Mark2Record]
                classes = [r.Class for r in st.Mark1Array.MarkRecord]
            else:
                continue
            for b, row in zip(bases, anchors):
                for m, c in zip(marks, classes):
                    if row[c] is not None:
                        pairs.add((b, m))
    return pairs


# Default-ignorable code points (Unicode's DerivedCoreProperties.txt):
# invisible characters that shapers don't draw as such.
IGNORABLE = ((0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
             (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164),
             (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3),
             (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))


def within(c: int, ranges) -> bool:
    return any(a <= c <= b for a, b in ranges)


def recomposed(text: str, cmap) -> bool:
    """Would shapers draw a character the font lacks decomposed, as `≠` as
    `=` and U+0338 (or the KELVIN SIGN as `K`), or a letter and the marks
    after it composed, as `e` and U+0301 as `é`, because the font has the
    parts or the whole? Neither gives one glyph per character, so the model
    doesn't cover them."""
    def parts(ch):
        # Decomposed a step at a time, as HarfBuzz does, into what the font has.
        if ord(ch) in cmap:
            return True
        d = unicodedata.decomposition(ch)
        return bool(d) and not d.startswith("<") and all(parts(chr(int(p, 16))) for p in d.split())
    for i, ch in enumerate(text):
        if ord(ch) not in cmap:
            if parts(ch):
                return True
        elif i and unicodedata.category(ch)[0] == "M":
            j = i - 1
            while j and unicodedata.category(text[j])[0] == "M":
                j -= 1
            whole = unicodedata.normalize("NFC", text[j:i + 1])
            if len(whole) < i + 1 - j and ord(whole[0]) in cmap:
                return True
    return False


@dataclass
class Drawn:
    """How a shaper draws a line whose characters the font doesn't all
    have, as the model reads it: `text` has each character the shaper draws
    with another one's glyph replaced by that one; the lexer passes over the
    characters in `skip`, which get no state; those in `drop` get no glyph
    at all; those in `missing` the font has, but the shaper draws them from
    another font; and a new shaping run starts after each one in `runs`."""
    text: str
    skip: frozenset = frozenset()
    drop: frozenset = frozenset()
    missing: frozenset = frozenset()
    runs: frozenset = frozenset()


# Each shaper's shape(text) returns (glyphs, width). glyphs is a list of
# (glyph id, character index, x, y) with absolute pen positions in font units;
# the glyph id is None where the shaper fell back to another font. Its
# drawn(text, cmap) says how it draws characters the font lacks (a Drawn),
# or returns None where that isn't known for some character in the text.

class HarfBuzz:
    name = "harfbuzz"
    improvises_marks = False
    falls_back_clusters = False
    # Characters the font lacks are drawn as .notdef in the same run.
    splits_at_fallback = False
    # Default-ignorables HarfBuzz treats as ordinary characters, and ones
    # it keeps in view in GSUB contexts (Mongolian variation selectors, tags).
    NOT_IGNORED = ((0x115F, 0x1160), (0x3164, 0x3164), (0xFFA0, 0xFFA0), (0x1BCA0, 0x1BCA3),
                   (0x180B, 0x180D), (0x180F, 0x180F), (0xE0020, 0xE007F))

    @classmethod
    def drawn(cls, text, cmap, features=()):
        """A space the font lacks (U+3000, U+2009, ... but U+1680) is drawn
        as the font's U+0020, and U+2011 as U+2010; a default-ignorable is
        drawn as .notdef, which context rules pass over, so the lexer goes on
        across it; anything else is .notdef, in the same run. A
        default-ignorable the font has is lexed, and yet passed over by
        some later rules, depending on their order: not modeled."""
        out, skip = list(text), set()
        for i, ch in enumerate(text):
            c = ord(ch)
            if c in cmap:
                if within(c, IGNORABLE):
                    return None
            elif unicodedata.category(ch) == "Zs" and c != 0x1680 and 0x20 in cmap:
                out[i] = " "
            elif c == 0x2011 and 0x2010 in cmap:
                out[i] = "\u2010"
            elif within(c, IGNORABLE) and not within(c, cls.NOT_IGNORED):
                skip.add(i)
        return Drawn("".join(out), skip=frozenset(skip))

    def __init__(self, data: bytes, variations: dict[str, float] | None = None, features=()):
        self.requested = tuple(features)
        self.font = hb.Font(hb.Face(hb.Blob(data)))
        if variations:
            self.font.set_variations(variations)
        self.features = {"calt": True, **{tag: True for tag in features}}

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        # One cluster per character, so a combining mark keeps its own index.
        buf.cluster_level = hb.BufferClusterLevel.MONOTONE_CHARACTERS
        hb.shape(self.font, buf, self.features)
        glyphs, x, y = [], 0, 0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions or []):
            glyphs.append((info.codepoint, info.cluster, x + pos.x_offset, y + pos.y_offset))
            x += pos.x_advance
            y += pos.y_advance
        return glyphs, x


class CoreText:
    name = "coretext"
    improvises_marks = True
    # A character followed by a mark the font lacks is drawn, with the mark,
    # from a fallback font.
    falls_back_clusters = True
    # A character drawn from a fallback font is a run of its own.
    splits_at_fallback = True
    # Default-ignorables that start a run of their own, as observed on
    # macOS 27: right-to-left marks and embeddings (a bidi run), joiners,
    # Mongolian separators and variation selectors, CANCEL TAG.
    NEW_RUN = ((0x061C, 0x061C), (0x180B, 0x180F), (0x200C, 0x200D), (0x200F, 0x200F), (0x202B, 0x202B),
               (0x202E, 0x202E), (0x2067, 0x2067), (0xE007F, 0xE007F))
    # Characters the font lacks drawn with its glyph for another, the first
    # of these it has, as observed on macOS 27.
    STAND_INS = {0x09: (0x20,), 0x85: (0x20,), 0x2028: (0x20,), 0x2029: (0x20,), 0x2010: (0x2D,),
                 0x2011: (0x2010, 0x2D), 0x202F: (0x2009,), 0xA789: (0x3A,)}

    @classmethod
    def drawn(cls, text, cmap, features=()):
        """A tab or line separator the font lacks is drawn as its space,
        U+2011 as U+2010 or a hyphen-minus, and a few more as a like
        character (STAND_INS); default-ignorables are left out, whether the font
        has them or not, but for some that start a run of their own;
        anything else the font lacks comes from another font, a run of its
        own, with the combining marks after it, and so does a character
        followed by a mark the font lacks. Not modeled: a variation selector
        after a character an emoji font draws (Core Text then draws both
        from it), and U+FE0F with a stylistic set on (Core Text then puts
        the character before it in a run of its own)."""
        out, drop, runs = list(text), set(), set()
        for i, ch in enumerate(text):
            c = ord(ch)
            if within(c, IGNORABLE):
                before = [ord(b) for b in text[:i] if not within(ord(b), IGNORABLE)][-1:]
                if within(c, ((0xFE00, 0xFE0F), (0xE0100, 0xE01EF))) and before and before[0] > 0x2000:
                    return None
                if c == 0xFE0F and features:
                    return None
                (runs if within(c, cls.NEW_RUN) else drop).add(i)
            elif c in cmap:
                continue
            elif any(s in cmap for s in cls.STAND_INS.get(c, ())):
                out[i] = chr(next(s for s in cls.STAND_INS[c] if s in cmap))
            else:
                runs.add(i)
        # A cluster with a character from another font, or with a mark the
        # font lacks, all comes from another font.
        i = 0
        while i < len(text):
            j = i + 1
            while j < len(text) and unicodedata.category(text[j])[0] == "M" and not within(ord(text[j]), IGNORABLE):
                j += 1
            if i in runs and i not in drop or any(ord(text[k]) not in cmap for k in range(i + 1, j)):
                runs.update(k for k in range(i, j) if k not in drop)
            i = j
        missing = frozenset(i for i in runs if ord(text[i]) in cmap and i not in drop)
        return Drawn("".join(out), skip=frozenset(drop), drop=frozenset(drop), missing=missing,
                     runs=frozenset(runs))

    def __init__(self, data: bytes, variations: dict[str, float] | None = None, features=()):
        self.requested = tuple(features)
        try:
            import CoreText as CT
            from Foundation import NSAttributedString, NSData
        except ImportError:
            sys.exit("--shaper coretext needs macOS and pyobjc-framework-CoreText")
        self.CT, self.NSAttributedString = CT, NSAttributedString
        desc = CT.CTFontManagerCreateFontDescriptorFromData(NSData.dataWithBytes_length_(data, len(data)))
        if desc is None:
            sys.exit("Core Text could not load the font")
        # Size the font at one unit per em so positions come out in font units.
        upem = TTFont(io.BytesIO(data))["head"].unitsPerEm
        if variations:
            # Core Text keys variation axes by the tag read as a 32-bit integer.
            axes = {int.from_bytes(tag.encode(), "big"): value for tag, value in variations.items()}
            desc = CT.CTFontDescriptorCreateCopyWithAttributes(desc, {CT.kCTFontVariationAttribute: axes})
        if features:
            settings = [{CT.kCTFontOpenTypeFeatureTag: tag, CT.kCTFontOpenTypeFeatureValue: 1} for tag in features]
            desc = CT.CTFontDescriptorCreateCopyWithAttributes(desc, {CT.kCTFontFeatureSettingsAttribute: settings})
        self.font = CT.CTFontCreateWithFontDescriptor(desc, upem, None)
        self.ps_name = CT.CTFontCopyPostScriptName(self.font)

    def shape(self, text):
        CT = self.CT
        # Core Text reports UTF-16 offsets; map them to character indices.
        char_at, u = {}, 0
        for i, ch in enumerate(text):
            char_at[u] = i
            u += 2 if ord(ch) > 0xFFFF else 1
        s = self.NSAttributedString.alloc().initWithString_attributes_(
            text, {CT.kCTFontAttributeName: self.font})
        line = CT.CTLineCreateWithAttributedString(s)
        glyphs = []
        for run in CT.CTLineGetGlyphRuns(line):
            run_font = CT.CTRunGetAttributes(run)[CT.kCTFontAttributeName]
            ours = CT.CTFontCopyPostScriptName(run_font) == self.ps_name
            r = (0, CT.CTRunGetGlyphCount(run))  # PyObjC can't size buffers for (0, 0)
            for g, u16, p in zip(CT.CTRunGetGlyphs(run, r, None),
                                 CT.CTRunGetStringIndices(run, r, None),
                                 CT.CTRunGetPositions(run, r, None)):
                if g == 0xFFFF:        # a character left out, as a variation selector may be
                    continue
                glyphs.append((g if ours else None, char_at[u16], p.x, p.y))
        return glyphs, CT.CTLineGetTypographicBounds(line, None, None, None)[0]


class DirectWrite:
    """DirectWrite, the shaper of Windows' own text APIs, through the helper
    engines/dwshape.cpp (built to build/dwshape.exe, or set DWSHAPE). Like an
    app, it shapes each script run on its own, and passes the default
    features along with any it is asked for (`only` passes just those);
    `layout` lays the text out with IDWriteTextLayout instead."""
    name = "directwrite"
    improvises_marks = False
    falls_back_clusters = False
    splits_at_fallback = False
    TIMEOUT = 60             # seconds for one text

    @staticmethod
    def drawn(text, cmap, features=()):
        """Characters the font lacks as .notdef, in the same run; not
        modeled: default-ignorables, and spaces or U+2011 the font lacks.
        A letter of another script (an ideograph, say) starts a script run
        of its own, as a Greek or Cyrillic letter the font has does: the
        checks don't model script runs, and count those lines wrong."""
        for ch in text:
            c = ord(ch)
            if within(c, IGNORABLE) or c not in cmap and (unicodedata.category(ch) == "Zs" or c == 0x2011):
                return None
        return Drawn(text)

    def __init__(self, data: bytes, variations: dict[str, float] | None = None, features=(), only=False,
                 layout=False):
        self.requested = tuple(features)
        if variations:
            sys.exit("--shaper directwrite doesn't set font variations")
        exe = Path(os.environ.get("DWSHAPE") or Path(__file__).parent / "build" / "dwshape.exe")
        if not exe.exists():
            sys.exit(f"--shaper directwrite needs Windows and {exe} (see engines/dwshape.cpp)")
        # DirectWrite loads fonts from files.
        fd, self.path = tempfile.mkstemp(suffix=".ttf")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        options = (["--layout"] if layout else []) + (["--only"] if only else [])
        self.proc = subprocess.Popen([str(exe), self.path, *options, *features],
                                     stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True, encoding="ascii")
        # answers come through a thread, so a text DirectWrite takes too long on times out
        self.answers = queue.Queue()
        threading.Thread(target=lambda: [self.answers.put(line) for line in self.proc.stdout],
                         daemon=True).start()
        atexit.register(self.close)

    def close(self):
        self.proc.kill()
        self.proc.wait()
        if os.path.exists(self.path):
            os.unlink(self.path)

    def shape(self, text):
        self.proc.stdin.write(text.encode().hex() + "\n")
        self.proc.stdin.flush()
        try:
            out = self.answers.get(timeout=self.TIMEOUT).split()
        except queue.Empty:
            self.proc.kill()
            raise TimeoutError(f"DirectWrite took over {self.TIMEOUT} s on {text!r}") from None
        if not out or out[0] == "ERR":
            raise RuntimeError(f"dwshape: {' '.join(out) or 'no answer'} for {text!r}")
        # DirectWrite reports UTF-16 offsets; map them to character indices.
        char_at, u = {}, 0
        for i, ch in enumerate(text):
            char_at[u] = i
            u += 2 if ord(ch) > 0xFFFF else 1
        v = out[1:]
        glyphs = [(int(v[k]), char_at[int(v[k + 1])], float(v[k + 2]), float(v[k + 3]))
                  for k in range(0, len(v), 4)]
        return glyphs, float(out[0])


SHAPERS = {s.name: s for s in (HarfBuzz, CoreText, DirectWrite)}


def _empty_gsub(like):
    """A GSUB table with the scripts and features of `like`, and no lookups."""
    table = newTable("GSUB")
    table.table = otTables.GSUB()
    table.table.Version = 0x00010000
    table.table.ScriptList = copy.deepcopy(like.ScriptList)
    table.table.FeatureList = copy.deepcopy(like.FeatureList)
    for record in table.table.FeatureList.FeatureRecord:
        record.Feature.LookupListIndex = []
        record.Feature.LookupCount = 0
    table.table.LookupList = otTables.LookupList()
    table.table.LookupList.Lookup = []
    table.table.LookupList.LookupCount = 0
    return table


def reference_font(base, tt: TTFont, unify_scripts=False) -> tuple[bytes, TTFont]:
    """The base font as the compiled font `tt` should position like: less
    the tables fontlex drops, subset to the same characters, with the same
    GPOS changes; returns its bytes and the font."""
    ref = TTFont(base)
    for tag in DROPPED_TABLES:
        if tag in ref:
            del ref[tag]
    kept = sorted(tt.getBestCmap())
    if kept != sorted(ref.getBestCmap()):
        subset_font(ref, kept)
    if unify_scripts:
        _unify_gpos_scripts(ref)
    if "GSUB" not in ref and "GSUB" in tt:
        # Core Text shapes a font that has a GSUB table in script runs, and
        # kerning doesn't cross from one run to the next (π,T): compare
        # with the base font given an empty GSUB, which shapes alike.
        ref["GSUB"] = _empty_gsub(tt["GSUB"].table)
    data = io.BytesIO()
    ref.save(data)
    return data.getvalue(), ref


def verify(spec, font_data: bytes, base=None, shapers=("harfbuzz",), n=20000, seed=1,
           log=print, unify_scripts=False, corpus=()) -> dict[str, tuple[int, int]]:
    """Run every check on a compiled font. Returns {label: (passed, total)}.

    `base` is the path of the base font; without it, positioning isn't checked.
    Pass `unify_scripts` if the font was compiled with it, so the base font
    gets the same GPOS changes before positions are compared. A font compiled
    with --unicodes is detected from its cmap, and the base font is subset to
    match. `corpus` lists lines of real code; if the spec has brackets, they
    are checked with its stylistic sets on.
    """
    tt = TTFont(io.BytesIO(font_data))
    order = tt.getGlyphOrder()
    model = Model(spec, tt.getBestCmap())
    if base:
        ref_data, ref = reference_font(base, tt, unify_scripts)
        ref_order = ref.getGlyphOrder()
        anchored = anchored_pairs(ref)
        ref_gdef = ref["GDEF"].table if "GDEF" in ref else None
        ref_classes = ref_gdef.GlyphClassDef.classDefs if ref_gdef and ref_gdef.GlyphClassDef else None
    skipped_marks = 0
    skipped_fallback = 0

    def is_mark(text, glyphs, names, i):
        # Like the shapers: GDEF glyph classes if the font has them, else the
        # character's Unicode category.
        if ref_classes is not None:
            return ref_classes.get(names[i]) == 3
        return unicodedata.category(text[glyphs[i][1]]).startswith("M")

    def unanchored(text, glyphs, names, i):
        """Is glyph i a mark with no anchor on the glyph it attaches to?"""
        if names[i] is None or not is_mark(text, glyphs, names, i):
            return False
        j = i - 1
        while j >= 0 and names[j] is not None and is_mark(text, glyphs, names, j):
            j -= 1
        attach = {names[i - 1]} if i else set()
        if j >= 0:
            attach.add(names[j])
        return not any((g, names[i]) in anchored for g in attach)

    def name_in(names, gid):
        return None if gid is None else names[gid]

    def cluster_fallback(text):
        """Indices of characters whose cluster has a mark the font lacks."""
        out = set()
        for i, ch in enumerate(text):
            j = i + 1
            while j < len(text) and unicodedata.category(text[j]).startswith("M"):
                if ord(text[j]) not in model.cmap:
                    out.add(i)
                j += 1
        return frozenset(out)

    def drawn(shaper, text):
        """The shaper's Drawn for a text it was meant to model."""
        d = shaper.drawn(text, model.cmap, shaper.requested)
        if d is None:
            raise ValueError(f"{shaper.name} isn't modeled for {text!r}")
        return d

    def glyphs_of(shaper, text, d, clusters=True):
        """The shaped glyphs, less the ruler's own, against the characters
        they stand for, each in its own cluster if `clusters`; or an error."""
        glyphs = lexed(shaper.shape(text)[0], order)
        kept = [i for i in range(len(text)) if i not in d.drop]
        if len(glyphs) != len(kept):
            return f"glyph count {len(glyphs)} != {len(kept)}"
        for (_, cluster, _, _), i in zip(glyphs, kept):
            if clusters and cluster != i:
                return f"cluster mismatch at {i}"
        return list(zip(kept, glyphs))

    def check(shaper, text):
        d = drawn(shaper, text)
        expect = model.lex(d.text, d.missing, d.skip)
        glyphs = glyphs_of(shaper, text, d)
        if isinstance(glyphs, str):
            return glyphs
        for i, (gid, cluster, _, _) in glyphs:
            exp_state, exp_set = expect[i]
            if exp_state is None:          # char not in font
                continue
            if gid is None:
                return f"char {i} {text[i]!r} is in the font but was drawn from a fallback font"
            st, ws = glyph_info(order[gid], spec.start)
            if st == "WORD":
                got = (spec.word_state or spec.suffix_state or spec.start, ws)
            else:
                got = (st, None)
            if got != (exp_state, exp_set):
                return f"char {i} {text[i]!r}: font says {got}, spec says {(exp_state, exp_set)}"
        return None

    def check_positions(shaper, ref_shaper, text):
        nonlocal skipped_marks, skipped_fallback
        (got, got_w), (want, want_w) = shaper.shape(text), ref_shaper.shape(text)
        got = lexed(got, order)
        got_g = [name_in(order, g) for g, *_ in got]
        got_g = [None if g is None else base_name(g) for g in got_g]
        want_g = [name_in(ref_order, g) for g, *_ in want]
        if got_g != want_g:
            if shaper.falls_back_clusters:
                # Core Text may fall back differently for a cluster with a
                # mark the font lacks; then later positions shift by the
                # fallback font's widths and can't be compared.
                affected = set()
                for i in cluster_fallback(text):
                    affected.add(i)
                    j = i + 1
                    while j < len(text) and unicodedata.category(text[j]).startswith("M"):
                        affected.add(j)
                        j += 1
                rest = lambda gl, names: [(names[k], g[1]) for k, g in enumerate(gl) if g[1] not in affected]  # noqa: E731
                if rest(got, got_g) == rest(want, want_g):
                    skipped_fallback += 1
                    return None
            return f"glyphs {got_g} != base font's {want_g}"
        skipped_last = False
        for i, (a, b) in enumerate(zip(got, want)):
            pa, pb = (round(a[2], 3), round(a[3], 3)), (round(b[2], 3), round(b[3], 3))
            if pa != pb and shaper.improvises_marks and unanchored(text, want, want_g, i):
                skipped_marks += 1
                skipped_last = i == len(want) - 1
                continue
            if pa != pb:
                return f"glyph {i} {got_g[i]!r}: position {pa} != base font's {pb}"
        # An improvised trailing mark can also change the line's width.
        if round(got_w, 3) != round(want_w, 3) and not skipped_last:
            return f"line width {got_w} != base font's {want_w}"
        return None

    results: dict[str, tuple[int, int]] = {}

    def run(label, texts, fn):
        fails = 0
        for t in texts:
            err = fn(t)
            if err:
                fails += 1
                if fails <= 10:
                    log(f"FAIL {(t[0] if isinstance(t, tuple) else t)!r}: {err}")
        log(f"{label}: {len(texts) - fails}/{len(texts)} pass")
        results[label] = (len(texts) - fails, len(texts))

    # Random programs over an alphabet that hits every class, plus words.
    rng = random.Random(seed)
    alphabet = list("abdefinstx_XZ0129.\"'\\#@ ()=+:,") + ["é", "π", "ж", "→"]
    for _, chars in spec.classes:      # hit every class of whatever spec this is
        if chars and not any(c in alphabet for c in chars):
            alphabet.append(chars[0])
    if spec.brackets:
        alphabet += [c for c in spec.brackets.openers + spec.brackets.closers if c not in alphabet]
    words = [w for _, ws in spec.word_sets for w in ws]
    if spec.syllables:
        # Pseudo-words glued from the patterns' own letters, in either case,
        # so the patterns' contexts actually occur.
        frags = [p.strip(".") for p in sorted(spec.syllables.patterns) if p.strip(".")]
        words += ["".join(rng.choice(frags) for _ in range(rng.randint(1, 3))).capitalize()
                  if rng.random() < 0.5 else "".join(rng.choice(frags) for _ in range(rng.randint(1, 3)))
                  for _ in range(400)]
    if spec.suffix_sets:
        # Runs that end in listed suffixes: a start letter, a few letters, a suffix.
        starts = [c for _, cs in spec.classes for c in cs[:3]]
        suffixes = [x for _, xs in spec.suffix_sets for x in xs]
        words += [rng.choice(starts) + "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 3)))
                  + rng.choice(suffixes) for _ in range(max(len(words), 200))]

    def random_text(alpha):
        parts = []
        for _ in range(rng.randint(1, 12)):
            if rng.random() < 0.3:
                parts.append(rng.choice(words))
            else:
                parts.append("".join(rng.choice(alpha) for _ in range(rng.randint(1, 4))))
        return "".join(parts)

    # The spec's own examples: does the lexer color the language as intended?
    def check_example(case):
        text, expected = case
        got = model.tokens(text)
        if got != expected:
            i = next(k for k, (a, b) in enumerate(zip(got, expected)) if a != b)
            return f"char {i} {text[i]!r}: lexes as {got[i]}, example expects {expected[i]}"
        return None

    if spec.examples:
        run("spec examples", spec.examples, check_example)

    # Every glyph the font draws as a colored token needs a color record, or
    # renderers draw it in the text color (shaping alone can't tell).
    colored = {t for _, theme in spec.themes for t in theme}
    layers = tt["COLR"].ColorLayers if "COLR" in tt else {}

    def token_of(name):
        bk = bracket_of(name)
        if bk is not None:
            return spec.brackets.unmatched if bk == UNMATCHED else spec.brackets.depth[int(bk) - 1]
        if WORD_SUFFIX in name:
            return name.split(WORD_SUFFIX)[1]
        if SUFFIX in name:
            return spec.token(name.split(SUFFIX)[1]) if name.split(SUFFIX)[1] in spec.states else None
        return None
    needed = [g for g in order if token_of(g) in colored]
    run("color records", needed, lambda g: None if g in layers else "no COLR record")
    hand = HAND_CASES + [text for text, _ in spec.examples]

    fuzz = [random_text(alphabet) for _ in range(n)]
    marked = [random_text(alphabet + list("qjxy") + MARKS) for _ in range(n)]

    # Every transition of the DFA, which random text rarely reaches when it
    # takes several characters (`*/`): the shortest text that reaches each
    # state, then a character of each class, then a random tail.
    reps: dict[str, list[str]] = {k: [] for k in spec.class_names}
    for ch in [c for _, cs in spec.classes for c in cs[:5]] + alphabet:
        g = model.cmap.get(ord(ch))
        k = model.glyph_class.get(g) if g else None
        if k and ch not in reps[k]:
            reps[k].append(ch)
    delta = spec.table()
    path = {spec.start: ""}
    queue = [spec.start]
    for s in queue:
        for k in spec.class_names:
            if reps[k] and delta[s][k] not in path:
                path[delta[s][k]] = path[s] + reps[k][0]
                queue.append(delta[s][k])
    transitions = [path[s] + rng.choice(reps[k]) + random_text(alphabet)[:rng.randint(0, 8)]
                   for s in path for k in spec.class_names if reps[k] for _ in range(20)]
    # The ruler: a bar under every character from column spec.ruler on,
    # counting every character but combining marks and default-ignorables,
    # from the start of the line; as each shaper draws characters the font
    # lacks, from the start of the run, and HarfBuzz gives each .notdef a
    # column (it can't tell a missing mark from a missing letter).
    gdef = tt["GDEF"].table.GlyphClassDef.classDefs if "GDEF" in tt else {}
    ruler_differs = {}       # shaper -> lines it counts otherwise than one count over the line

    def columns(d, ideal=False):
        """The characters past the ruler's column, as a shaper counts them;
        `ideal` counts characters the font lacks as what they are, over the
        whole line."""
        col, want = 0, set()
        for i, ch in enumerate(d.text):
            g = model.cmap.get(ord(ch))
            if ideal:
                if within(ord(ch), IGNORABLE) or (gdef.get(g) == 3 if g else unicodedata.category(ch)[0] == "M"):
                    continue
            elif i in d.runs:
                col = 0
                continue
            elif i in d.drop or g is not None and gdef.get(g) == 3:
                continue
            if col >= spec.ruler:
                want.add(i)
            col += 1
        return want

    def check_ruler(shaper, text):
        d = drawn(shaper, text)
        barred, owner = set(), None
        for gid, cluster, _, _ in shaper.shape(text)[0]:
            name = order[gid] if gid is not None else ""
            if name.endswith(RULER_SUFFIX):
                barred.add(cluster)          # an underlined space
            elif name == RULER_PREFIX + "_bar":
                barred.add(owner)            # under the glyph before it
            elif not name.startswith(RULER_PREFIX):
                owner = cluster
        want = columns(d)
        if want != columns(Drawn(text), ideal=True):
            ruler_differs[shaper.name] = ruler_differs.get(shaper.name, 0) + 1
        if barred != want:
            first = min(barred ^ want)
            return f"char {first} {text[first]!r}: bar {'missing' if first in want else 'not wanted'}"
        return None
    if spec.ruler:
        ruled_alphabet = alphabet + [" "] * 8 + ["\u00a0", "q" + MARKS[0], "x" + MARKS[1] + MARKS[2]]
        ruled = ["".join(rng.choice(ruled_alphabet) for _ in range(rng.randint(0, 2 * spec.ruler + 20)))
                 for _ in range(max(n // 10, 200))]
        ruled += ["x" * k for k in range(spec.ruler - 2, spec.ruler + 3)]
        ruled += [" " * spec.ruler + "x", "\u00a0" * (spec.ruler + 1)]


    # Brackets: lines of nested pairs, with names, strings and comments
    # between them, nested up to a few levels past the font's rounds; some
    # with a bracket dropped, added or swapped for another kind. At most
    # 2,000 characters: Core Text applies no GSUB to a line past 10,240.
    bk = spec.brackets
    if bk:
        sets = {"depth": BRACKET_SETS["depth"][0], "unmatched": BRACKET_SETS["unmatched"][0]}
        filler = [w for w in words if len(w) < 8] + ['"(]"', "'{'", "x", "1", ", ", " ", "a.b", "->", "é"]
        # Whatever starts a comment in this spec, to put brackets in one.
        comments = [c for c in ("#", "//", "/*") if spec.token(model.lex(c + "(")[-1][0] or spec.start) == "comment"]
        brackets = bk.openers + bk.closers

        def nested(depth):
            if depth == 0 or rng.random() < 0.25:
                return "".join(rng.choice(filler) for _ in range(rng.randint(0, 2)))
            o = rng.randrange(len(bk.pairs))
            inner = [nested(depth - 1) for _ in range(rng.choice([1, 1, 2, 3]))]
            return bk.openers[o] + rng.choice([", ", " "]).join(inner) + bk.closers[o]

        def bracket_line():
            text = None
            while text is None or len(text) > 2000:
                text = "".join(rng.choice(filler) + nested(rng.randint(1, bk.rounds + 3))
                               for _ in range(rng.randint(1, 3)))
            for _ in range(rng.choice([0, 0, 1, 2])):
                i = rng.randrange(len(text) + 1)
                op = rng.choice(["drop", "add", "swap"])
                if op == "add" or not any(c in brackets for c in text):
                    text = text[:i] + rng.choice(brackets) + text[i:]
                    continue
                spots = [j for j, c in enumerate(text) if c in brackets]
                j = rng.choice(spots)
                text = text[:j] + ("" if op == "drop" else rng.choice(brackets)) + text[j + 1:]
            if comments and rng.random() < 0.1:
                text += " " + rng.choice(comments) + nested(2)
            return text
        bracketed = [bracket_line() for _ in range(max(n // 4, 200))]
        # And by hand: around the rounds' limit, and pairs that cross or don't close.
        special = ["(" * d + "x" + ")" * d for d in range(bk.rounds - 1, bk.rounds + 2)]
        special += ["([)]", ")(", "(]", "{[()()]}", "f(a]b)", "(" * 3, ")" * 3, "x = [", "])", "a(b)c[d]e{f}g"]

    # Characters JetBrains Mono lacks, drawn in different ways (see each
    # shaper's drawn): a space, U+2011, a variation selector and a word
    # joiner, an ideograph, an emoji, a combining mark.
    lacking = ["\u3000", "\u2011", "c\ufe0f", "c\u2060", "\u4e2d", "\U0001f600", "q\u0331"]
    unknown = [random_text(alphabet + lacking) for _ in range(max(n // 10, 200))]
    if bk:
        unknown += [bracket_line().replace(" ", rng.choice(lacking), 1) for _ in range(max(n // 40, 50))]
    if spec.ruler:
        ruled_unknown = ["".join(rng.choice(ruled_alphabet + lacking) for _ in range(rng.randint(0, 2 * spec.ruler)))
                         for _ in range(max(n // 10, 200))]

    def check_brackets(shaper, text, on):
        """Each bracket in its depth color or marked unmatched, as the sets in
        `on` say, or as the lexer drew it."""
        d = drawn(shaper, text)
        glyphs = glyphs_of(shaper, text, d, clusters=False)    # DirectWrite gives a mark its base's
        if isinstance(glyphs, str):
            return glyphs
        expect = model.brackets(d.text, d.missing, split=shaper.splits_at_fallback, skip=d.skip)
        for i, (gid, cluster, _, _) in glyphs:
            got = bracket_of(order[gid]) if gid is not None else None
            e = expect[i]
            want = (UNMATCHED if e == UNMATCHED and "unmatched" in on
                    else str(e + 1) if isinstance(e, int) and "depth" in on else None)
            if got != want:
                return f"char {i} {text[i]!r}: drawn as {got}, model says {want} (bracket {e})"
        return None

    for sname in shapers:
        shaper = SHAPERS[sname](font_data)

        def modeled(texts, what, sh=shaper):
            """The texts whose characters the font lacks this shaper is known
            to draw in some way, one glyph each at most."""
            out = [t for t in texts if sh.drawn(t, model.cmap, sh.requested) is not None
                   and not recomposed(t, model.cmap)]
            if len(out) < len(texts):
                log(f"{sname}: skipped {len(texts) - len(out)} of {len(texts)} {what} with characters "
                    f"it isn't known to draw in some way, or draws composed or decomposed"
                    f"{' (sets on)' if sh.requested else ''}")
            return out
        if spec.ruler:
            ruler_differs.clear()
            run(f"{sname}: ruler at column {spec.ruler}", ruled, lambda t: check_ruler(shaper, t))
            run(f"{sname}: ruler at column {spec.ruler}, characters the font lacks",
                modeled(ruled_unknown, "lines"), lambda t: check_ruler(shaper, t))
            if ruler_differs.get(sname):
                log(f"{sname}: on {ruler_differs[sname]} of these lines the ruler counts otherwise than "
                    "one count over the line would, as the shaper draws the characters the font lacks")
        if bk:
            both = SHAPERS[sname](font_data, features=tuple(sets.values()))
            on = tuple(sets)

            def check_both(t):
                return check_brackets(both, t, on) or check(both, t)
            run(f"{sname}: brackets, hand-written cases", hand + special, check_both)
            run(f"{sname}: brackets, nested lines", bracketed, check_both)
            run(f"{sname}: brackets, random cases", fuzz + transitions, check_both)
            # Real code, lines with characters the font lacks too, where known.
            code = modeled(corpus, "lines of real code", both)
            if code:
                run(f"{sname}: brackets, real code", code, check_both)
            sample = hand + special + bracketed[:max(n // 20, 50)] + fuzz[:max(n // 20, 50)]
            for which in ((), ("depth",), ("unmatched",)):
                sh = SHAPERS[sname](font_data, features=tuple(sets[w] for w in which)) if which else shaper
                run(f"{sname}: brackets, sets on: {', '.join(sets[w] for w in which) or 'none'}", sample,
                    lambda t, sh=sh, which=which: check_brackets(sh, t, which))
            if spec.ruler:
                run(f"{sname}: ruler at column {spec.ruler}, bracket sets on", ruled,
                    lambda t: check_ruler(both, t))
        run(f"{sname}: hand-written cases", hand, lambda t: check(shaper, t))
        run(f"{sname}: random cases", fuzz, lambda t: check(shaper, t))
        run(f"{sname}: transition cases", transitions, lambda t: check(shaper, t))
        unknown_here = modeled(unknown, "random lines")
        run(f"{sname}: characters the font lacks", unknown_here, lambda t: check(shaper, t))
        if bk:
            run(f"{sname}: brackets, characters the font lacks", modeled(unknown, "random lines", both), check_both)
        if base:
            ref_shaper = SHAPERS[sname](ref_data)
            pos = lambda t: check_positions(shaper, ref_shaper, t)  # noqa: E731
            run(f"{sname}: positioning, hand-written", hand, pos)
            skipped_marks = skipped_fallback = 0
            run(f"{sname}: positioning, random", fuzz + marked + transitions, pos)
            if spec.ruler:
                # Long lines: past the ruler's column, its bar sits between glyphs.
                run(f"{sname}: positioning, ruled lines", ruled, pos)
            if skipped_marks:
                log(f"{sname}: skipped {skipped_marks} improvised positions of marks "
                    "the base font has no anchor for")
            if skipped_fallback:
                log(f"{sname}: skipped {skipped_fallback} strings that fall back differently "
                    "around marks the font lacks")
            if bk:
                pos = lambda t: check_positions(both, ref_shaper, t)  # noqa: E731
                run(f"{sname}: positioning, bracket sets on", hand + special + bracketed + marked[:n // 4], pos)
            # Variable fonts: variants must vary like their base glyphs too.
            if "fvar" in tt:
                sample = (fuzz + marked)[::8]
                for axis in tt["fvar"].axes:
                    for value in (axis.minValue, axis.maxValue):
                        loc = {axis.axisTag: value}
                        a, b = SHAPERS[sname](font_data, loc), SHAPERS[sname](ref_data, loc)
                        run(f"{sname}: positioning at {axis.axisTag}={value:g}", sample,
                            lambda t, a=a, b=b: check_positions(a, b, t))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("font")
    ap.add_argument("--base", help="base font the spec was compiled from")
    ap.add_argument("--shaper", action="append", choices=SHAPERS,
                    help="shaper to test with; repeat for several (default: harfbuzz)")
    ap.add_argument("--unify-scripts", action="store_true",
                    help="the font was compiled with --unify-scripts")
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--corpus", nargs="+", default=[], metavar="FILE",
                    help="files of real code, checked line by line with the bracket sets on")
    args = ap.parse_args()

    corpus = [line for f in args.corpus for line in Path(f).read_text(encoding="utf-8").splitlines() if line.strip()]
    results = verify(load_spec(args.spec), open(args.font, "rb").read(), args.base,
                     args.shaper or ["harfbuzz"], args.n, args.seed,
                     unify_scripts=args.unify_scripts, corpus=corpus)
    return 0 if all(passed == total for passed, total in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())

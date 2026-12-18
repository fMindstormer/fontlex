#!/usr/bin/env python3
"""Fontlex: compile a lexer spec into a syntax-highlighting font.

The font does the lexing itself, inside the text shaper, so highlighting works
in any app that renders OpenType color fonts: a plain <textarea>, a code block
in a doc, a design tool. No editor support or JavaScript required.

How the compilation works
-------------------------
A lexer spec is a deterministic finite automaton (DFA) over character classes,
where each state has a token type, plus optional word lists.

1. Glyph variants. For every (state, character) pair the DFA can produce, the
   compiler adds a variant glyph `<base>.lx_<state>`: a composite that reuses
   the base outline, so the font stays small. The start state uses the base
   glyphs themselves.

2. The lexer lookup (one GSUB chaining-contextual lookup). The shaper walks the
   text left to right, and the backtrack context of each rule sees glyphs that
   were already substituted earlier in the same pass. So the previous glyph's
   variant *is* the DFA state, and one rule per (state, class) pair
       sub @STATE_s @CLASS_k' lookup TO_<delta(s,k)>;
   runs the automaton. Rules whose result equals the start-state transition
   are dropped, because the final no-context rules already produce it.

3. The lookahead lookup (optional). A state can ask to be drawn as another
   state when the next glyph lands in a given state, e.g. the first '/' of
   '//' is drawn as a comment once the second '/' shows it opened one. Each
   lookup runs over the whole line before the next starts, so this can't
   disturb the lexer's state chain.

4. Words and suffixes (optional). One lookup marks the first glyph of every
   run of the word state; one rule per listed word or ending, longest first,
   recolors the run's last glyph (a word's rule starts at the marked first
   glyph, so it only matches a whole run); a reverse chaining lookup spreads
   the color back over the run.

   Syllables (optional, instead). Liang hyphenation patterns, as rules filed
   under (letter, letter before), then a color that switches at each break.

5. Color. Each colored variant gets a COLR v0 record that paints the base
   outline with a CPAL palette entry, one palette per theme.

6. The ruler (optional). After the lexer and words, every glyph that isn't
   a mark gets an empty mark after it, a slot, and two passes that see only
   the slots count columns on them. A bar goes under every character past
   the spec's column.

7. Brackets (optional), in two stylistic sets. Rounds of pairing up an
   opener with the next closer of its kind, among brackets not yet paired,
   then a pass that counts depth over the paired ones; ss01 colors them by
   depth, ss02 marks the brackets left unpaired.

Usage:
    python fontlex.py specs/python.yaml --base Font.ttf --out build/
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from fontTools import subset
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables as ot
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent

OTHER = "other"
SUFFIX = ".lx_"
WORD_SUFFIX = ".lxw_"
START_SUFFIX = ".lxs_"     # the first glyph of a run of the word state
SYLLABLE_INFIX = ".lxp_"   # a letter's place in its word, and its syllable break, while shaping
# Liang levels for `min_left`/`min_right`: above TeX's patterns (at most 7 in
# practice), below 9, which a pattern can still use to override them.
MIN_LEVEL = 8
# The base font's substitution tables. Its ligatures and alternates would
# break the lexer, and Core Text prefers AAT `morx` over GSUB, so a kept
# `morx` would bypass the lexer entirely. `feat` only describes `morx`.
DROPPED_TABLES = ("GSUB", "morx", "mort", "feat")
# Word and suffix rules per GSUB subtable, small enough for its 16-bit offsets.
SUFFIX_CHUNK = 1000
RULER_PREFIX = "_ruler"    # the ruler's slots and its bar
RULER_SUFFIX = ".ruler"    # a space past the ruler's column, underlined
RULER_TOKEN = "ruler"      # the bar's color in the spec's themes
RULER_COLOR = "#E0533D"
RULER_RADIX = 10           # the ruler's first counter; the second counts its carries
BRACKET_SUFFIX = ".bk_"    # a bracket drawn in a depth color (.bk_1, .bk_2, ...) or unmatched (.bk_x)
BRACKET_PREFIX = "_bk"     # the bracket passes' temporary marks
UNMATCHED = "x"
# The stylistic sets that turn the bracket passes on, and the names apps show.
BRACKET_SETS = {"depth": ("ss01", "Bracket pair colors"), "unmatched": ("ss02", "Unmatched brackets")}


# --------------------------------------------------------------------------
# Spec
# --------------------------------------------------------------------------

class SpecError(Exception):
    pass


def _expand_class(pattern: str) -> list[str]:
    """Expand 'a-zA-Z_' style patterns into a list of characters."""
    chars: list[str] = []
    i = 0
    while i < len(pattern):
        if i + 2 < len(pattern) and pattern[i + 1] == "-":
            lo, hi = ord(pattern[i]), ord(pattern[i + 2])
            if lo > hi:
                raise SpecError(f"bad range {pattern[i:i + 3]!r}")
            chars.extend(chr(c) for c in range(lo, hi + 1))
            i += 3
        else:
            chars.append(pattern[i])
            i += 1
    return chars


@dataclass
class Brackets:
    """Brackets matched within a line, colored by depth and marked when
    unmatched (see _add_brackets)."""
    pairs: list[tuple[str, str]]             # (opener, closer)
    depth: list[str]                         # tokens, cycled by nesting depth
    unmatched: str | None                    # token of a bracket with no partner
    rounds: int                              # pairs nested deeper than this read as unmatched
    states: list[str] | None = None          # where brackets count (default: states without a token)

    @property
    def openers(self) -> str:
        return "".join(o for o, _ in self.pairs)

    @property
    def closers(self) -> str:
        return "".join(c for _, c in self.pairs)


@dataclass
class Syllables:
    """Words split into syllables by Liang's hyphenation patterns, colored
    in turn with `colors`."""
    letters: list[str]                       # classes whose characters make up words
    patterns: dict[str, list[int]]           # letters, "." at word edges -> levels
    colors: list[str]
    alphabet: set[str] = field(default_factory=set)   # letters the pattern files use

    @property
    def longest(self) -> int:
        return max(map(len, self.patterns), default=0)


def syllable_breaks(word: str, patterns: dict[str, list[int]], longest: int) -> list[int]:
    """Liang's algorithm: indices k (0 < k < len(word)) where `word`, in
    lowercase, has a syllable break before word[k]."""
    w = "." + word + "."
    values = [0] * (len(w) + 1)
    for i in range(len(w)):
        for j in range(i + 1, min(len(w), i + longest) + 1):
            levels = patterns.get(w[i:j])
            if levels:
                for k, v in enumerate(levels):
                    if v > values[i + k]:
                        values[i + k] = v
    return [k for k in range(1, len(word)) if values[k + 1] % 2]


def _parse_pattern(p: str) -> tuple[str, list[int]]:
    letters = re.sub(r"\d", "", p)
    levels = [0] * (len(letters) + 1)
    i = 0
    for ch in p:
        if ch.isdigit():
            levels[i] = int(ch)
        else:
            i += 1
    return letters, levels


@dataclass
class Spec:
    name: str
    classes: list[tuple[str, list[str]]]       # ordered; `other` is implicit
    start: str
    states: dict[str, dict]
    word_state: str | None = None
    word_sets: list[tuple[str, list[str]]] = field(default_factory=list)
    # Endings that recolor a whole run of the same state, longest first.
    suffix_state: str | None = None
    suffix_sets: list[tuple[str, list[str]]] = field(default_factory=list)
    themes: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    # Expected tokens per character for sample lines, checked by the tests.
    examples: list[tuple[str, list[str | None]]] = field(default_factory=list)
    syllables: "Syllables | None" = None
    # Mark every character past this column (0-based: the first one marked).
    ruler: int | None = None
    brackets: Brackets | None = None

    # -- derived ---------------------------------------------------------
    @property
    def class_names(self) -> list[str]:
        return [n for n, _ in self.classes] + [OTHER]

    @property
    def bracket_states(self) -> list[str]:
        """The states a bracket counts in: not strings or comments."""
        b = self.brackets
        if not b:
            return []
        return list(b.states) if b.states is not None else [s for s in self.states if not self.token(s)]

    def token(self, state: str) -> str | None:
        return self.states[state].get("token")

    def delta(self, state: str, cls: str, _seen=None) -> str:
        """Transition function, resolving `on`, `default` and `like`."""
        st = self.states[state]
        on = st.get("on") or {}
        if cls in on:
            return on[cls]
        if "default" in st:
            return st["default"]
        if "like" in st:
            seen = _seen or set()
            if state in seen:
                raise SpecError(f"`like` cycle through state {state!r}")
            return self.delta(st["like"], cls, seen | {state})
        raise SpecError(f"state {state!r} has no transition for class {cls!r}")

    def table(self) -> dict[str, dict[str, str]]:
        return {s: {k: self.delta(s, k) for k in self.class_names} for s in self.states}


def load_spec(path: str | Path) -> Spec:
    raw = yaml.safe_load(Path(path).read_text())
    if not isinstance(raw, dict):
        raise SpecError("spec must be a mapping")

    classes = []
    for name, pattern in (raw.get("classes") or {}).items():
        if name == OTHER:
            raise SpecError("`other` is implicit; don't define it")
        classes.append((str(name), _expand_class(str(pattern))))

    states = raw.get("states") or {}
    if not states:
        raise SpecError("spec has no states")
    # YAML 1.1 reads a bare `on:` key as boolean True.
    states = {str(k): {("on" if kk is True else str(kk)): vv for kk, vv in (v or {}).items()}
              for k, v in states.items()}
    start = str(raw.get("start") or next(iter(states)))

    base_dir = Path(path).parent
    words = raw.get("words") or {}
    word_sets = _load_sets(words, base_dir)
    suffixes = raw.get("suffixes") or {}
    suffix_sets = _load_sets(suffixes, base_dir)

    themes = [(str(k), {str(t): str(c) for t, c in (v or {}).items()})
              for k, v in (raw.get("themes") or {}).items()]

    spec = Spec(
        name=str(raw.get("name") or "Fontlex"),
        classes=classes,
        start=start,
        states=states,
        word_state=words.get("state"),
        word_sets=word_sets,
        suffix_state=suffixes.get("state"),
        suffix_sets=suffix_sets,
        themes=themes,
        examples=_load_examples(raw.get("examples")),
        ruler=raw.get("ruler"),
    )
    if raw.get("syllables"):
        spec.syllables = _load_syllables(raw["syllables"], base_dir, classes)
    if raw.get("brackets"):
        spec.brackets = _load_brackets(raw["brackets"])
    _validate(spec)
    return spec


def _validate(spec: Spec) -> None:
    names = set(spec.class_names)
    if spec.start not in spec.states:
        raise SpecError(f"start state {spec.start!r} is not defined")
    for s, st in spec.states.items():
        for key in st:
            if key not in {"on", "default", "like", "token", "lookahead"}:
                raise SpecError(f"state {s!r}: unknown key {key!r}")
        la = st.get("lookahead") or {}
        if not isinstance(la, dict):
            raise SpecError(f"state {s!r}: lookahead must map next states to states")
        for nxt, t in la.items():
            if nxt not in spec.states or t not in spec.states:
                raise SpecError(f"state {s!r}: lookahead {nxt!r}: {t!r} must name two states")
        for k, t in (st.get("on") or {}).items():
            if k not in names:
                raise SpecError(f"state {s!r}: unknown class {k!r}")
            if t not in spec.states:
                raise SpecError(f"state {s!r}: unknown target {t!r}")
        for key in ("default", "like"):
            if key in st and st[key] not in spec.states:
                raise SpecError(f"state {s!r}: {key} {st[key]!r} is not a state")
    spec.table()  # raises on missing transitions or like-cycles
    if spec.ruler is not None and (not isinstance(spec.ruler, int) or isinstance(spec.ruler, bool)
                                   or spec.ruler < 1):
        raise SpecError("ruler must be a column number, 1 or more")
    if spec.brackets:
        b = spec.brackets
        unknown = set(b.states or ()) - set(spec.states)
        if unknown:
            raise SpecError(f"brackets.states: unknown states {sorted(unknown)}")
        chars = b.openers + b.closers
        if len(set(chars)) != len(chars):
            raise SpecError("brackets.pairs: a character is in two pairs")
        if spec.syllables:
            raise SpecError("brackets need a lexer, not syllables")
    if spec.word_sets:
        if spec.word_state not in spec.states:
            raise SpecError("words.state must name a state")
        if spec.word_state == spec.start:
            raise SpecError("words.state can't be the start state")
    if spec.suffix_sets:
        if spec.suffix_state not in spec.states:
            raise SpecError("suffixes.state must name a state")
        if spec.suffix_state == spec.start:
            raise SpecError("suffixes.state can't be the start state")
        if spec.word_sets and spec.suffix_state != spec.word_state:
            raise SpecError("suffixes.state must be the same as words.state")
    for s in spec.states:
        if not re.fullmatch(r"[A-Za-z0-9_]+", s):
            raise SpecError(f"state name {s!r} must be [A-Za-z0-9_]+")
    if spec.syllables:
        unknown = set(spec.syllables.letters) - names
        if unknown:
            raise SpecError(f"syllables.letters: unknown classes {sorted(unknown)}")
        if len(spec.states) != 1 or spec.word_sets or spec.suffix_sets:
            raise SpecError("syllables need a spec with one state and no words or suffixes")
    tokens = ({spec.token(s) for s in spec.states} | {n for n, _ in spec.word_sets}
              | {n for n, _ in spec.suffix_sets} | set(spec.syllables.colors if spec.syllables else ()))
    for text, expected in spec.examples:
        unknown = set(expected) - tokens
        if unknown:
            raise SpecError(f"example {text!r}: unknown tokens {sorted(map(str, unknown))}")


def _load_sets(section: dict, base_dir: Path) -> list[tuple[str, list[str]]]:
    """Entries of a `words` or `suffixes` section: inline `sets` ({set: [...]})
    plus `files`, TSV files of `entry<TAB>set` lines relative to the spec.
    An entry listed more than once keeps its first set: inline sets come
    first, then the files in order, so an earlier file can override a later one."""
    first: dict[str, str] = {}
    for k, v in (section.get("sets") or {}).items():
        for w in v:
            first.setdefault(str(w), str(k))
    for name in section.get("files") or []:
        path = base_dir / str(name)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as e:
            raise SpecError(f"can't read {path}: {e.strerror}") from None
        for n, line in enumerate(lines, 1):
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) != 2 or not parts[0] or not parts[1]:
                raise SpecError(f"{path}:{n}: expected entry<TAB>set")
            first.setdefault(parts[0], parts[1])
    sets: dict[str, list[str]] = {}
    for w, k in first.items():
        sets.setdefault(k, []).append(w)
    return list(sets.items())


def _load_syllables(raw: dict, base_dir: Path, classes) -> Syllables:
    """`syllables: {letters: [classes], patterns: [files], colors: [tokens],
    min_left: 2, min_right: 2}`. Pattern files are TeX/Liang patterns, one or
    more per line, % for comments; a pattern listed twice keeps the higher
    level at each place. min_left/min_right (1 or 2) forbid a break after a
    word's first letter or before its last, as level-8 patterns at the word
    edges, which level-9 patterns can override."""
    letters = [str(c) for c in raw.get("letters") or []]
    colors = [str(c) for c in raw.get("colors") or []]
    if not letters or len(colors) < 2:
        raise SpecError("syllables needs letters (class names) and at least two colors")
    patterns: dict[str, list[int]] = {}

    def add(p, where):
        if not re.fullmatch(r"\.?(\d?[^\d.])+\d?\.?", p):
            raise SpecError(f"{where}: bad pattern {p!r}")
        key, levels = _parse_pattern(p)
        old = patterns.get(key)
        patterns[key] = [max(a, b) for a, b in zip(old, levels)] if old else levels

    for name in raw.get("patterns") or []:
        path = base_dir / str(name)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            raise SpecError(f"can't read {path}: {e.strerror}") from None
        for n, line in enumerate(text.splitlines(), 1):
            for p in line.split("%")[0].split():
                add(p, f"{path}:{n}")
    alphabet = {c for p in patterns for c in p} - {"."}
    chars = {c.lower() for name, cs in classes if name in letters for c in cs}
    for side in ("min_left", "min_right"):
        m = int(raw.get(side, 1))
        if m not in (1, 2):
            raise SpecError(f"syllables.{side} must be 1 or 2")
        if m == 2:
            for c in sorted(chars):
                add(f".{c}{MIN_LEVEL}" if side == "min_left" else f"{MIN_LEVEL}{c}.", side)
    return Syllables(letters=letters, patterns=patterns, colors=colors, alphabet=alphabet)


def _load_brackets(raw) -> Brackets:
    """`brackets: {pairs: ["()", ...], depth: [tokens], unmatched: token,
    rounds: 16, states: [states]}`."""
    if not isinstance(raw, dict):
        raise SpecError("brackets must be a mapping")
    for key in raw:
        if key not in {"pairs", "depth", "unmatched", "rounds", "states"}:
            raise SpecError(f"brackets: unknown key {key!r}")
    pairs = [str(p) for p in raw.get("pairs") or []]
    if not pairs or any(len(p) != 2 for p in pairs):
        raise SpecError('brackets.pairs must list two-character pairs, like "()"')
    depth = [str(t) for t in raw.get("depth") or []]
    if not depth:
        raise SpecError("brackets.depth must list at least one token")
    rounds = raw.get("rounds", 16)
    if not isinstance(rounds, int) or isinstance(rounds, bool) or rounds < 1:
        raise SpecError("brackets.rounds must be 1 or more")
    states = raw.get("states")
    return Brackets(pairs=[(p[0], p[1]) for p in pairs], depth=depth,
                    unmatched=str(raw["unmatched"]) if raw.get("unmatched") else None,
                    rounds=rounds, states=[str(x) for x in states] if states is not None else None)


def _load_examples(raw) -> list[tuple[str, list[str | None]]]:
    """`examples: {legend: {code: token}, cases: [[text, codes], ...]}`, where
    `codes` has one legend character per character of `text`. A legend
    entry with no token (null) marks uncolored characters."""
    if not raw:
        return []
    legend = raw.get("legend") or {}
    out = []
    for case in raw.get("cases") or []:
        if not (isinstance(case, list) and len(case) == 2):
            raise SpecError(f"example {case!r} must be [text, codes]")
        text, codes = str(case[0]), str(case[1])
        if len(codes) != len(text):
            raise SpecError(f"example {text!r}: {len(codes)} codes for {len(text)} characters")
        bad = set(codes) - set(legend)
        if bad:
            raise SpecError(f"example {text!r}: codes {sorted(bad)} not in legend")
        out.append((text, [legend[c] for c in codes]))
    return out


# --------------------------------------------------------------------------
# Reference lexer (what the font is supposed to compute)
# --------------------------------------------------------------------------

class Model:
    """The spec bound to a concrete font's cmap, at glyph level."""

    def __init__(self, spec: Spec, cmap: dict[int, str]):
        self.spec = spec
        self.cmap = cmap
        self.glyph_class: dict[str, str] = {}
        for cname, chars in spec.classes:
            for ch in chars:
                g = cmap.get(ord(ch))
                if g and g not in self.glyph_class:
                    self.glyph_class[g] = cname
        for cp in sorted(cmap):
            g = cmap[cp]
            if g != ".notdef" and g not in self.glyph_class:
                self.glyph_class[g] = OTHER
        self.delta = spec.table()
        self.lookahead = {s: st["lookahead"] for s, st in spec.states.items() if st.get("lookahead")}
        self.words: dict[str, str] = {}
        for sname, words in spec.word_sets:
            for w in words:
                self.words.setdefault(w, sname)
        self.suffixes: dict[str, str] = {}
        for sname, sufs in spec.suffix_sets:
            for x in sufs:
                self.suffixes.setdefault(x, sname)
        self.longest_suffix = max(map(len, self.suffixes), default=0)

    def lex(self, text: str, missing: frozenset[int] = frozenset(),
            skip: frozenset[int] = frozenset()) -> list[tuple[str | None, str | None]]:
        """Per character: (state it is drawn in, or None for unknown chars;
        word set). `missing` lists more indices to treat as not in the font,
        e.g. ones the shaper draws from a fallback font anyway. `skip` lists
        characters the shaper passes over, as HarfBuzz does a variation
        selector the font lacks: they get no state, and the lexer's state,
        its words and its lookahead carry on across them."""
        states: list[str | None] = []
        prev: str | None = None
        for i, ch in enumerate(text):
            if i in skip:
                states.append(None)
                continue
            g = self.cmap.get(ord(ch))
            if g is None or g not in self.glyph_class or i in missing:
                states.append(None)
                prev = None
                continue
            cur = self.delta[prev if prev is not None else self.spec.start][self.glyph_class[g]]
            states.append(cur)
            prev = cur
        seen = [i for i in range(len(text)) if i not in skip]
        # Lookahead looks at the next glyph's state before any lookahead
        # applies, because the font's lookahead pass reads ahead of itself.
        if self.lookahead:
            drawn = list(states)
            for i, nxt in zip(seen, seen[1:]):
                la = self.lookahead.get(states[i])  # type: ignore[arg-type]
                if la and states[nxt] in la:
                    drawn[i] = la[states[nxt]]
            states = drawn
        sets: list[str | None] = [None] * len(text)
        ws = self.spec.word_state or self.spec.suffix_state
        k = 0
        while k < len(seen):
            if states[seen[k]] == ws:
                j = k
                while j < len(seen) and states[seen[j]] == ws:
                    j += 1
                run = "".join(text[i] for i in seen[k:j])
                sname = self.words.get(run)
                # Otherwise the longest listed ending of the run decides.
                for n in range(min(len(run), self.longest_suffix), 0, -1):
                    if sname is not None:
                        break
                    sname = self.suffixes.get(run[-n:])
                if sname is not None:
                    for i in seen[k:j]:
                        sets[i] = sname
                k = j
            else:
                k += 1
        if self.spec.syllables:
            sets = self._syllables(text, missing, skip)
        return list(zip(states, sets))

    def _syllables(self, text: str, missing: frozenset[int], skip: frozenset[int]) -> list[str | None]:
        """Each run of letters, split by the patterns, colored in turn."""
        syl = self.spec.syllables
        letters = set(syl.letters)
        sets: list[str | None] = [None] * len(text)
        seen = [i for i in range(len(text)) if i not in skip]

        def letter(i):
            return i not in missing and self.glyph_class.get(self.cmap.get(ord(text[i]))) in letters
        k = 0
        while k < len(seen):
            if not letter(seen[k]):
                k += 1
                continue
            j = k
            while j < len(seen) and letter(seen[j]):
                j += 1
            word = seen[k:j]
            breaks = set(syllable_breaks("".join(text[i] for i in word).lower(), syl.patterns, syl.longest))
            n = 0
            for p, i in enumerate(word):
                n += p in breaks
                sets[i] = syl.colors[n % len(syl.colors)]
            k = j
        return sets

    def brackets(self, text: str, missing: frozenset[int] = frozenset(),
                 split: bool = False, skip: frozenset[int] = frozenset()) -> list[int | str | None]:
        """Per character: None unless it's a bracket that counts (in a state
        that counts brackets, so not in a string or comment); else its
        pair's nesting depth on the line, modulo the number of depth colors,
        or UNMATCHED. Like the font, `rounds` rounds each pair up every
        opener with the closer of its kind right after it, among the
        brackets not paired yet; brackets still unpaired after them are
        unmatched, so a pair nested deeper than `rounds` is too. Depth counts
        the pairs around a pair, unmatched brackets aside. With `split`,
        characters not in the font (or in `missing`) end the line, as a
        fallback font starts a new run in Core Text; ones in `skip` (see
        lex) don't."""
        b = self.spec.brackets
        out: list[int | str | None] = [None] * len(text)
        if not b:
            return out
        counted = set(self.spec.bracket_states)
        segments: list[list[int]] = [[]]
        for i, (st, ws) in enumerate(self.lex(text, missing, skip)):
            if i in skip:
                continue
            if st is None:
                if split:
                    segments.append([])
            elif ws is None and st in counted and text[i] in b.openers + b.closers:
                segments[-1].append(i)
        for view in segments:
            matched = []
            for _ in range(b.rounds):
                rest, k = [], 0
                while k < len(view):
                    o = b.openers.find(text[view[k]])
                    if o >= 0 and k + 1 < len(view) and text[view[k + 1]] == b.closers[o]:
                        matched += view[k:k + 2]
                        k += 2
                    else:
                        rest.append(view[k])
                        k += 1
                if len(rest) == len(view):
                    break
                view = rest
            for i in view:
                out[i] = UNMATCHED
            depth = 0
            for i in sorted(matched):
                if text[i] in b.closers:
                    depth -= 1
                out[i] = depth % len(b.depth)
                if text[i] in b.openers:
                    depth += 1
        return out

    def tokens(self, text: str) -> list[str | None]:
        """Per character, the token it is colored as: its word set if it is
        part of a listed word, else its state's token; None if no theme
        gives that token a color (a `none` set, say)."""
        colored = {t for _, theme in self.spec.themes for t in theme}
        out = [ws or (self.spec.token(st) if st else None) for st, ws in self.lex(text)]
        return [t if t in colored else None for t in out]


# --------------------------------------------------------------------------
# Compiler
# --------------------------------------------------------------------------

def _hex_to_rgba(h: str) -> tuple[float, float, float, float]:
    h = h.lstrip("#")
    if len(h) not in (6, 8):
        raise SpecError(f"bad color {h!r}")
    vals = [int(h[i:i + 2], 16) / 255 for i in range(0, len(h), 2)]
    return tuple(vals + [1.0] * (4 - len(vals)))  # type: ignore[return-value]


def _fea_glyphs(names) -> str:
    return " ".join("\\" + n for n in names)


@dataclass
class Result:
    font: TTFont
    fea: str
    glyphmap: dict[str, dict]
    stats: dict


def compile_font(spec: Spec, base_path: str | Path, unify_scripts: bool = False,
                 unicodes: list[int] | None = None) -> Result:
    # Keep the base font's timestamp, so the same inputs build the same bytes.
    font = TTFont(str(base_path), recalcTimestamp=False)
    if unicodes is not None:
        subset_font(font, unicodes)
    if "glyf" not in font:
        raise SpecError("base font must be a TrueType (glyf) font")
    cmap = font.getBestCmap()
    if (spec.ruler or spec.brackets) and ("GDEF" not in font or font["GDEF"].table.GlyphClassDef is None):
        # Their passes tell glyphs apart by GDEF class.
        _guess_gdef(font, cmap)
    model = Model(spec, cmap)
    delta = model.delta
    order = font.getGlyphOrder()
    base_glyphs = [g for g in order if g in model.glyph_class]
    by_class: dict[str, list[str]] = {k: [] for k in spec.class_names}
    for g in base_glyphs:
        by_class[model.glyph_class[g]].append(g)

    # Which (state, class) pairs can occur: state t is entered by class k.
    entering: dict[str, set[str]] = {s: set() for s in spec.states}
    for s in spec.states:
        for k in spec.class_names:
            entering[delta[s][k]].add(k)
    # A glyph that lookahead redraws as state t needs a variant for t too.
    lookahead = {s: st["lookahead"] for s, st in spec.states.items() if st.get("lookahead")}
    for s, la in lookahead.items():
        for t in la.values():
            entering[t] |= entering[s]

    # 1. Variant glyphs, grouped by state so each state's glyph set is one
    #    contiguous run of glyph IDs (keeps coverage tables tiny).
    variant: dict[tuple[str, str], str] = {}     # (state, base) -> name
    glyphmap: dict[str, dict] = {}
    new_glyphs: list[tuple[str, str]] = []       # (name, base)
    for s in spec.states:
        if s == spec.start:
            continue
        for g in base_glyphs:
            if model.glyph_class[g] in entering[s]:
                name = f"{g}{SUFFIX}{s}"
                variant[(s, g)] = name
                new_glyphs.append((name, g))
                glyphmap[name] = {"base": g, "state": s, "set": None}

    # Words and suffixes recolor whole runs of one state. Each becomes a rule
    # at the run's last glyph, and a right-to-left pass spreads its set over
    # the run. The first glyph of every run gets its own variant, so a word's
    # rule, which starts there, matches only a whole run.
    ws = spec.word_state or spec.suffix_state
    word_variant: dict[tuple[str, str], str] = {}   # (set, base) -> name
    start_variant: dict[str, str] = {}              # base -> name
    usable_words: list[tuple[str, str, list[str]]] = []      # (entry, set, bases)
    usable_suffixes: list[tuple[str, str, list[str]]] = []
    skipped_words: list[str] = []
    skipped_suffixes: list[str] = []
    if ws:
        opening = {k for s in spec.states if s != ws for k in spec.class_names if delta[s][k] == ws}
        for g in base_glyphs:
            if (ws, g) in variant and model.glyph_class[g] in opening:
                name = f"{g}{START_SUFFIX}{ws}"
                start_variant[g] = name
                new_glyphs.append((name, g))
                glyphmap[name] = {"base": g, "state": ws, "set": None}

        def usable(listed, words):
            out, skipped, seen = [], [], set()
            for sname, entries in listed:
                for x in entries:
                    if x in seen:
                        continue
                    bases = [cmap.get(ord(c)) for c in x]
                    if (not x or any(b is None or (ws, b) not in variant for b in bases)
                            or words and (bases[0] not in start_variant
                                          or [st for st, _ in model.lex(x)] != [ws] * len(x))):
                        skipped.append(x)
                        continue
                    seen.add(x)
                    out.append((x, sname, bases))
            return out, skipped

        usable_words, skipped_words = usable(spec.word_sets, True)
        usable_suffixes, skipped_suffixes = usable(spec.suffix_sets, False)
        for sname in dict.fromkeys(sname for _, sname, _ in usable_words + usable_suffixes):
            for g in base_glyphs:
                if (ws, g) in variant:
                    name = f"{g}{WORD_SUFFIX}{sname}"
                    word_variant[(sname, g)] = name
                    new_glyphs.append((name, g))
                    glyphmap[name] = {"base": g, "state": ws, "set": sname}
    set_names = list(dict.fromkeys(sname for sname, _ in word_variant))
    letters = [g for g in base_glyphs if (ws, g) in variant]

    # Syllables: each letter's place in its word and the break before it,
    # while the pattern lookups run, then its color.
    syl = spec.syllables
    syl_letters: list[str] = []
    syl_key: dict[str, str] = {}                    # letter glyph -> lowercase letter
    syl_variant: dict[tuple[str, str], str] = {}    # (role, glyph) -> name
    if syl:
        # Letters no pattern uses only need to be letters: they share one key.
        in_patterns = syl.alphabet
        for cname, chars in spec.classes:
            if cname in syl.letters:
                for ch in chars:
                    g = cmap.get(ord(ch))
                    if g and model.glyph_class.get(g) == cname:
                        syl_key.setdefault(g, ch.lower() if ch.lower() in in_patterns else OTHER_LETTER)
        syl_keys = sorted(set(syl_key.values()))
        # Letters grouped by key, so each key's variants are contiguous glyphs
        # and the class definitions that group them stay a few ranges.
        syl_letters = [g for k in syl_keys for g in base_glyphs if syl_key.get(g) == k]
        # Undecided inner (i) and last (l) letters also know the letter before
        # them, so pattern rules can be filed under both (see _syllable_subtables).
        n = len(syl_keys)
        roles = (["last", "only", "first"] + [f"i{i}" for i in range(n)] + ["brk", "nobrk"]
                 + [f"l{i}" for i in range(n)] + ["lastbrk", "lastnobrk"])
        for g in syl_letters:
            for role in roles:
                name = f"{g}{SYLLABLE_INFIX}{role}"
                syl_variant[(role, g)] = name
                new_glyphs.append((name, g))
                glyphmap[name] = {"base": g, "state": spec.start, "set": None}
            for color in syl.colors:
                name = f"{g}{WORD_SUFFIX}{color}"
                syl_variant[(color, g)] = name
                new_glyphs.append((name, g))
                glyphmap[name] = {"base": g, "state": spec.start, "set": color}

    total = len(order) + len(new_glyphs)
    if total > 0xFFFF:
        raise SpecError(f"the font would need {total} glyphs, over the 65535 limit "
                        f"({len(new_glyphs)} variants for {len(base_glyphs)} base glyphs); "
                        "use --unicodes to keep fewer of the base font's characters, "
                        "or a spec with fewer states")
    _add_glyphs(font, new_glyphs)
    alias: dict[str, list[str]] = {}
    for name, base in new_glyphs:
        alias.setdefault(base, []).append(name)
    layout_notes = alias_layout(font, alias) + _alias_kern(font, alias)
    if unify_scripts:
        layout_notes += _unify_gpos_scripts(font)
    elif _splits_script_runs(font):
        layout_notes.append(
            "GPOS treats scripts differently or has an Arabic entry, so Core Text will "
            "split runs at script changes and the lexer resets there; --unify-scripts "
            "avoids it but applies every script's positioning to all text")

    # 2. Features. The lexer is the same for every script, and shapers fall
    # back to DFLT for scripts a table doesn't list. Listing more scripts
    # only makes Core Text split runs at script changes.
    for tag in DROPPED_TABLES:
        if tag in font:
            del font[tag]
    scripts = ["DFLT", "latn"]

    fea: list[str] = [f"# Generated by fontlex from spec {spec.name!r}"]
    fea += [f"languagesystem {sc} dflt;" for sc in scripts]
    fea.append("")
    for k in spec.class_names:
        if by_class[k]:
            fea.append(f"@C_{k} = [{_fea_glyphs(by_class[k])}];")
    groups = set()     # states with a non-empty @S_ group
    for s in spec.states:
        members = base_glyphs if s == spec.start else [v for (st, _), v in variant.items() if st == s]
        if members:
            fea.append(f"@S_{s} = [{_fea_glyphs(members)}];")
            groups.add(s)
    fea.append("")

    for s in spec.states:
        if s == spec.start:
            continue
        pairs = [(g, v) for (st, g), v in variant.items() if st == s]
        fea.append(f"lookup TO_{s} {{")
        fea.append(f"  sub [{_fea_glyphs(p[0] for p in pairs)}] by [{_fea_glyphs(p[1] for p in pairs)}];")
        fea.append(f"}} TO_{s};")
    def glyph_in(state, g):
        return g if state == spec.start else variant.get((state, g))

    la_rules = []
    for s, la in lookahead.items():
        for t in sorted(set(la.values()) - {s}):
            pairs = [(glyph_in(s, g), glyph_in(t, g)) for g in base_glyphs if glyph_in(s, g)]
            if not pairs:
                continue
            fea.append(f"lookup LA_{s}_{t} {{")
            fea.append(f"  sub [{_fea_glyphs(p[0] for p in pairs)}] by [{_fea_glyphs(p[1] for p in pairs)}];")
            fea.append(f"}} LA_{s}_{t};")
        for nxt, t in la.items():
            if t != s and s in groups and nxt in groups:
                la_rules.append(f"  sub @S_{s}' lookup LA_{s}_{t} @S_{nxt};")
    starts = [g for g in letters if g in start_variant]
    for sname in set_names:
        fea.append(f"lookup W_{sname} {{")
        fea.append(f"  sub [{_fea_glyphs(variant[(ws, g)] for g in letters)}] "
                   f"by [{_fea_glyphs(word_variant[(sname, g)] for g in letters)}];")
        fea.append(f"  sub [{_fea_glyphs(start_variant[g] for g in starts)}] "
                   f"by [{_fea_glyphs(word_variant[(sname, g)] for g in starts)}];")
        fea.append(f"}} W_{sname};")
    fea.append("")

    # The lexer: one rule per (previous state, class) whose result differs
    # from the start-state transition, then the no-context fallbacks.
    rules = 0
    dropped = 0
    fea.append("lookup LEX {")
    for s in spec.states:
        if s == spec.start:
            continue
        for k in spec.class_names:
            if not by_class[k]:
                continue
            t, t0 = delta[s][k], delta[spec.start][k]
            if t == t0:
                dropped += 1
                continue
            if t == spec.start:
                fea.append(f"  ignore sub @S_{s} @C_{k}';")
            else:
                fea.append(f"  sub @S_{s} @C_{k}' lookup TO_{t};")
            rules += 1
    for k in spec.class_names:
        t0 = delta[spec.start][k]
        if by_class[k] and t0 != spec.start:
            fea.append(f"  sub @C_{k}' lookup TO_{t0};")
            rules += 1
    fea.append("} LEX;")
    features = ["LEX"]
    if not rules:
        # A one-state lexer has no rules, and feaLib drops empty lookups,
        # which would shift the indices of the lookups after it.
        del fea[fea.index("lookup LEX {"):]
        features = []
    if la_rules:
        fea.append("lookup LOOKAHEAD {")
        fea += la_rules
        fea.append("} LOOKAHEAD;")
        features.append("LOOKAHEAD")
    match_rules: list[tuple[list[str], str, str]] = []
    if set_names:
        body = [variant[(ws, g)] for g in letters] + [start_variant[g] for g in starts]
        fea.append(f"@WORDLIKE = [{_fea_glyphs(body + list(word_variant.values()))}];")
        # Mark the first glyph of every run.
        fea.append("lookup TO_START {")
        fea.append(f"  sub [{_fea_glyphs(variant[(ws, g)] for g in starts)}] "
                   f"by [{_fea_glyphs(start_variant[g] for g in starts)}];")
        fea.append("} TO_START;")
        fea.append("lookup START {")
        fea.append(f"  ignore sub @WORDLIKE @S_{ws}';")
        fea.append(f"  sub @S_{ws}' lookup TO_START;")
        fea.append("} START;")
        # One rule per word and suffix at the run's last glyph, longest first
        # (a word before a suffix with the same text). Only the boundary rule
        # goes through feaLib: the others are added after the build as compact
        # format 1 subtables, since feaLib would make one subtable per rule
        # and tens of thousands of subtables don't fit in a lookup.
        fea.append("lookup WORDS {")
        fea.append(f"  ignore sub [{_fea_glyphs(body)}]' @WORDLIKE;")
        fea.append("} WORDS;")
        entries = [(x, sname, bases, 0) for x, sname, bases in usable_words]
        entries += [(x, sname, bases, 1) for x, sname, bases in usable_suffixes]
        for x, sname, bases, is_suffix in sorted(entries, key=lambda e: (-len(e[0]), e[3])):
            seq = [variant[(ws, b)] for b in bases]
            first = start_variant.get(bases[0])
            forms = [[first] + seq[1:]] if not is_suffix else [seq] + ([[first] + seq[1:]] if first else [])
            match_rules += [(f[:-1], f[-1], f"W_{sname}") for f in forms]
        # Spread the last glyph's set leftward: reverse chaining runs right to
        # left, so each glyph sees its already-recolored neighbor.
        fea.append("lookup PROPAGATE {")
        for sname in set_names:
            ahead = _fea_glyphs(word_variant[(sname, g)] for g in letters)
            for group in (letters, starts):
                src = [variant[(ws, g)] if group is letters else start_variant[g] for g in group]
                dst = [word_variant[(sname, g)] for g in group]
                fea.append(f"  rsub [{_fea_glyphs(src)}]' [{ahead}] by [{_fea_glyphs(dst)}];")
        fea.append("} PROPAGATE;")
        features += ["START", "WORDS", "PROPAGATE"]

    if syl:
        L, keys = syl_letters, syl_keys
        by_key = {k: [g for g in L if syl_key[g] == k] for k in keys}

        def v(role, gs=L):
            return _fea_glyphs(syl_variant[(role, g)] for g in gs)

        def each(kinds, gs=L):
            """All per-previous-letter variants of these kinds, letter by letter."""
            return [syl_variant[(f"{kind}{i}", g)] for g in gs for kind in kinds for i in range(len(keys))]

        base = _fea_glyphs(L)
        r = {role: v(role) for role in SYLLABLE_ROLES}
        inner_und, last_und = each("i"), each("l")
        fea.append(f"@SYL = [{base}];")
        fea.append(f"lookup SYL_TO_FIRST {{ sub [{base}] by [{r['first']}]; }} SYL_TO_FIRST;")
        fea.append(f"lookup SYL_TO_LAST {{ sub [{base}] by [{r['last']}]; "
                   f"sub [{r['first']}] by [{r['only']}]; }} SYL_TO_LAST;")
        for i in range(len(keys)):
            fea.append(f"lookup SYL_TO_PREV_{i} {{ sub [{base}] by [{v(f'i{i}')}]; "
                       f"sub [{r['last']}] by [{v(f'l{i}')}]; }} SYL_TO_PREV_{i};")
        # Many-to-one: repeat each target once per previous letter.
        rep = len(keys)
        fea.append(f"lookup SYL_BREAK {{ sub [{_fea_glyphs(inner_und)}] by "
                   f"[{_fea_glyphs(syl_variant[('brk', g)] for g in L for _ in range(rep))}]; "
                   f"sub [{_fea_glyphs(last_und)}] by "
                   f"[{_fea_glyphs(syl_variant[('lastbrk', g)] for g in L for _ in range(rep))}]; }} SYL_BREAK;")
        fea.append(f"lookup SYL_NOBREAK {{ sub [{_fea_glyphs(inner_und)}] by "
                   f"[{_fea_glyphs(syl_variant[('nobrk', g)] for g in L for _ in range(rep))}]; "
                   f"sub [{_fea_glyphs(last_und)}] by "
                   f"[{_fea_glyphs(syl_variant[('lastnobrk', g)] for g in L for _ in range(rep))}]; }} SYL_NOBREAK;")
        for i, color in enumerate(syl.colors):
            subs = [f"sub [{r[role]}] by [{v(color)}];" for role in ("first", "only", "brk", "nobrk", "lastbrk", "lastnobrk")]
            subs += [f"sub [{_fea_glyphs(each(kind))}] by [{_fea_glyphs(syl_variant[(color, g)] for g in L for _ in range(rep))}];"
                     for kind in ("i", "l")]
            fea.append(f"lookup SYL_TO_{i} {{ " + " ".join(subs) + f" }} SYL_TO_{i};")
        # Mark each word's first and last letter. (The letter before may
        # already be a first one: a lookup sees its own output.)
        fea.append(f"lookup SYL_FIRST {{ ignore sub [{base} {r['first']}] @SYL'; "
                   "sub @SYL' lookup SYL_TO_FIRST; } SYL_FIRST;")
        fea.append(f"lookup SYL_LAST {{ ignore sub [{base} {r['first']}]' [{base} {r['first']}]; "
                   f"sub [{base} {r['first']}]' lookup SYL_TO_LAST; }} SYL_LAST;")
        # Then tell every other letter which letter is before it.
        prev_rules = []
        for i, k in enumerate(keys):
            before = _fea_glyphs([syl_variant[("first", g)] for g in by_key[k]] + each("i", by_key[k]))
            prev_rules.append(f"sub [{before}] [{base} {r['last']}]' lookup SYL_TO_PREV_{i};")
        fea.append("lookup SYL_PREV { " + " ".join(prev_rules) + " } SYL_PREV;")
        # The patterns, in one lookup whose subtables go from the highest
        # level down: a shaper applies the first rule that matches, so the
        # highest level wins, as in Liang's algorithm. The rules are added
        # after the build (_syllable_subtables).
        fea.append(f"lookup SYL_PATTERNS {{ ignore sub \\{L[0]}'; }} SYL_PATTERNS;")
        # Color: a word starts with the first color, and each break moves on;
        # a letter whose break no pattern decided has none.
        no_break = f"{r['nobrk']} {r['lastnobrk']} {_fea_glyphs(inner_und + last_und)}"
        color_rules = [f"sub [{r['first']} {r['only']}]' lookup SYL_TO_0;"]
        n = len(syl.colors)
        for i, color in enumerate(syl.colors):
            color_rules.append(f"sub [{v(color)}] [{r['brk']} {r['lastbrk']}]' lookup SYL_TO_{(i + 1) % n};")
            color_rules.append(f"sub [{v(color)}] [{no_break}]' lookup SYL_TO_{i};")
        fea.append("lookup SYL_COLOR { " + " ".join(color_rules) + " } SYL_COLOR;")
        features += ["SYL_FIRST", "SYL_LAST", "SYL_PREV", "SYL_PATTERNS", "SYL_COLOR"]

    fea.append("")
    fea.append("feature calt {")
    fea += [f"  lookup {name};" for name in features]
    fea.append("} calt;")
    fea_text = "\n".join(fea) + "\n"
    # Build GSUB only: by default feaLib also rebuilds GPOS and GDEF from the
    # feature file, which has neither, and would delete the base font's.
    addOpenTypeFeaturesFromString(font, fea_text, tables=["GSUB"])
    # Lookup indices follow the order the feature text defines them in.
    names = [line.split()[1] for line in fea if line.startswith("lookup ") and "{" in line]
    if syl:
        index = {n: i for i, n in enumerate(names)}
        lookups = font["GSUB"].table.LookupList.Lookup
        lookup = lookups[index["SYL_PATTERNS"]]
        # The placeholder's rule has no context, so feaLib made it type 5.
        assert lookup.LookupType in (5, 6), "unexpected syllable lookup"
        lookup.LookupType = 6
        lookup.SubTable = _syllable_subtables(syl, syl_letters, syl_key, syl_keys, syl_variant,
                                              index["SYL_BREAK"], index["SYL_NOBREAK"], font.getGlyphID)
        lookup.SubTableCount = len(lookup.SubTable)
        fea_text += (f"\n# SYL_PATTERNS holds the rules of {len(syl.patterns):,} Liang patterns, "
                     f"in {lookup.SubTableCount:,} format 2 subtables.\n")
    if match_rules:
        index = {n: i for i, n in enumerate(names)}
        lookup = font["GSUB"].table.LookupList.Lookup[index["WORDS"]]
        assert lookup.LookupType == 6 and len(lookup.SubTable) == 1, "unexpected WORDS lookup"
        lookup.SubTable += _chain_format1(font, [(b, i, index[w]) for b, i, w in match_rules])
        lookup.SubTableCount = len(lookup.SubTable)
        fea_text += "\n# WORDS continues with these rules, longest first (built as format 1 subtables):\n"
        fea_text += "\n".join("#   sub " + " ".join(f"\\{g}" for g in b) + f" \\{i}' lookup {w};"
                               for b, i, w in match_rules) + "\n"

    bars = _add_ruler(font, spec.ruler, alias, cmap) if spec.ruler else []
    if bars:
        fea_text += (f"\n# Then the ruler: a slot after every glyph that isn't a mark, columns counted\n"
                     f"# on the slots (units mod {RULER_RADIX}, then tens), and a bar under every\n"
                     f"# character from column {spec.ruler + 1} on (built after feaLib).\n")
    brackets: dict[str, tuple[str, str, str]] = {}
    bracket_glyphs = bracket_lookups = 0
    if spec.brackets:
        # The glyphs the lexer draws a bracket as, in the states it counts in.
        lexed = []
        for ch in spec.brackets.openers + spec.brackets.closers:
            g = cmap.get(ord(ch))
            if g in model.glyph_class:
                for s in spec.bracket_states:
                    lx = glyph_in(s, g) if s != spec.start or model.glyph_class[g] in entering[s] else None
                    if lx:
                        lexed.append((lx, g, ch))
        n_glyphs, n_lookups = len(font.getGlyphOrder()), len(font["GSUB"].table.LookupList.Lookup)
        brackets = _add_brackets(font, spec, lexed)
        bracket_glyphs = len(font.getGlyphOrder()) - n_glyphs
        n_lookups = bracket_lookups = len(font["GSUB"].table.LookupList.Lookup) - n_lookups
        (depth_set, _), (unmatched_set, _) = BRACKET_SETS["depth"], BRACKET_SETS["unmatched"]
        fea_text += (f"\n# Then the brackets ({n_lookups} lookups, built after feaLib): {depth_set} colors them\n"
                     f"# by depth, {unmatched_set} marks the unmatched ones; {spec.brackets.rounds} rounds pair them up.\n")
        for name, (lx, g, tok) in brackets.items():
            glyphmap[name] = {**glyphmap.get(lx, {"base": g, "state": spec.start, "set": None}), "bracket": tok}
    if bars:
        skipping = _skip_ruler(font)
        if skipping:
            layout_notes.append(f"{skipping} GPOS lookups that see marks were given a mark filtering set "
                                "without the ruler's glyphs, so they skip them")

    # 3. Color.
    tokens: list[str] = []
    for s in spec.states:
        t = spec.token(s)
        if t and t not in tokens:
            tokens.append(t)
    for sname in [n for n, _ in spec.word_sets + spec.suffix_sets] + (spec.syllables.colors if syl else []):
        if sname not in tokens:
            tokens.append(sname)
    colored_tokens = [t for t in tokens if any(t in th for _, th in spec.themes)]
    if bars:
        colored_tokens.append(RULER_TOKEN)
    for _, _, tok in brackets.values():
        if tok not in colored_tokens:
            colored_tokens.append(tok)
    color_glyphs = {}
    for name, info in glyphmap.items():
        tok = info.get("bracket") or info["set"] or spec.token(info["state"])
        if tok in colored_tokens:
            color_glyphs[name] = [(info["base"], colored_tokens.index(tok))]
    for name in bars:
        color_glyphs[name] = [(name, colored_tokens.index(RULER_TOKEN))]
    if color_glyphs and spec.themes:
        first = spec.themes[0][1]
        palettes, types, = [], []
        for tname, th in spec.themes:
            palettes.append([_hex_to_rgba(th.get(t) or first.get(t)
                                          or (RULER_COLOR if t == RULER_TOKEN else "#000000"))
                             for t in colored_tokens])
            types.append({"light": 1, "dark": 2}.get(tname.lower(), 0))
        font["CPAL"] = buildCPAL(palettes, paletteTypes=types)
        font["COLR"] = buildCOLR(color_glyphs, version=0)

    set_family_name(font, spec.name)
    if brackets:
        _name_features(font, dict(BRACKET_SETS.values()))

    stats = {
        "states": len(spec.states),
        "classes": len(spec.class_names),
        "base_glyphs": len(base_glyphs),
        "variant_glyphs": len(new_glyphs),
        "total_glyphs": len(font.getGlyphOrder()),
        "lex_rules": rules,
        "lex_rules_dropped": dropped,
        "lookahead_rules": len(la_rules),
        "words": len(usable_words),
        "skipped_words": skipped_words,
        "suffixes": len(usable_suffixes),
        "skipped_suffixes": skipped_suffixes,
        "tokens": colored_tokens,
        "layout_notes": layout_notes,
        "ruler": spec.ruler,
        "bracket_glyphs": bracket_glyphs,
        "bracket_lookups": bracket_lookups,
    }
    return Result(font, fea_text, glyphmap, stats)


# Tables with an entry per glyph. Left alone, fontTools would copy them
# through sized for the base font's glyph count, which makes them invalid.
PER_GLYPH_TABLES = ("hdmx", "LTSH", "vmtx", "VORG", "gvar", "HVAR", "VVAR")


SYLLABLE_ROLES = ("first", "only", "last", "brk", "nobrk", "lastbrk", "lastnobrk")
OTHER_LETTER = "\x00"      # the key of letters no pattern uses
# Rules per format 2 subtable, small enough for its 16-bit offsets.
SYLLABLE_CHUNK = 2000


def _syllable_subtables(syl: Syllables, letters: list[str], key: dict[str, str], keys: list[str],
                        variant: dict[tuple[str, str], str], brk: int, nobrk: int, gid) -> list:
    """The pattern rules, as chaining contextual format 2 subtables, highest
    level first.

    A rule decides the break before one letter, the input: an inner or last
    letter not yet decided, whose variant also says which letter is before
    it. Its context is the pattern's other letters, any variant of each; a
    pattern anchored at a word edge (".ab", "ab.") needs the letter there to
    be a first or last one. A shaper only tries the rules filed under its
    glyph's input class, so classes are kept small: rules with letters before
    the break get subtables of their own per letter before, filed there by
    this letter; rules without, by this letter; and patterns ending in a digit
    ("ab1"), whose input is any letter, per letter before. Each kind of edge
    anchoring needs its own class definitions, since a glyph is in only one
    class of each.
    """
    by_key: dict[str, list[str]] = {}
    for g in letters:
        by_key.setdefault(key[g], []).append(g)
    kidx = {k: i for i, k in enumerate(keys)}
    n = len(keys)

    def vs(k, *roles):
        return [variant[(r, g)] for g in by_key[k] for r in roles]

    def und(k, kind, prev=None):
        """Undecided variants of letters with key k ("i" inner, "l" last)."""
        ps = range(n) if prev is None else [prev]
        return [variant[(f"{kind}{i}", g)] for g in by_key[k] for i in ps]

    def classdef(groups):
        cd = ot.ClassDef()
        cd.classDefs = {g: i for i, gs in enumerate(groups, 1) for g in gs}
        return cd

    def coverage(cd):
        cov = ot.Coverage()
        cov.glyphs = sorted(cd.classDefs, key=gid)
        return cov

    # Letters the pattern files don't use only appear in the edge minimums;
    # in the font they share one key. A pattern letter the font lacks drops
    # its pattern.
    merged: dict[str, list[int]] = {}
    for p, levels in syl.patterns.items():
        if any(c not in by_key and c in syl.alphabet for c in p):
            continue
        p = "".join(c if c == "." or c in by_key else OTHER_LETTER for c in p)
        old = merged.get(p)
        merged[p] = [max(a, b) for a, b in zip(old, levels)] if old else levels
    rules_by: dict[tuple, dict[int, list]] = {}
    for p, levels in merged.items():
        start, end = p.startswith("."), p.endswith(".")
        for b, lv in enumerate(levels):
            if not lv or (b == 0 and start) or (b == len(p) and end):
                continue
            if 0 < b < len(p) and "." in (p[b - 1], p[b]):
                continue                    # a word edge, not a break between letters
            back, inp, ahead = (p[:b], p[b], p[b + 1:]) if b < len(p) else (p, "*", "")
            back, ahead = back.lstrip("."), ahead.rstrip(".")
            if any(c not in by_key for c in back + ahead + inp.replace("*", "")):
                continue                    # uses a letter the font doesn't have
            kind = "wild" if inp == "*" else "pair" if back else "single"
            prev = kidx[back[-1]] if kind != "single" else None
            rules_by.setdefault((kind, start, end, prev), {}).setdefault(lv, []).append((back, inp, ahead))

    # Context classes: one per key, with first or last letters apart when anchored.
    bt_cds, la_cds = {}, {}
    for start in (False, True):
        groups = [vs(k, "first") + und(k, "i") + vs(k, "brk", "nobrk") if not start
                  else und(k, "i") + vs(k, "brk", "nobrk") for k in keys]
        bt_cds[start] = classdef(groups + ([vs(k, "first") for k in keys] if start else []))
    for end in (False, True):
        groups = [und(k, "i") + vs(k, "brk", "nobrk") + ([] if end else und(k, "l") + vs(k, "lastbrk", "lastnobrk"))
                  for k in keys]
        la_cds[end] = classdef(groups + ([und(k, "l") + vs(k, "lastbrk", "lastnobrk") for k in keys] if end else []))
    in_cds: dict[tuple, tuple] = {}

    def input_classes(kind, end, prev):
        if (kind, end, prev) not in in_cds:
            if kind == "wild":
                groups = [[g for k in keys for g in und(k, "i", prev) + und(k, "l", prev)]]
            else:
                groups = [und(k, "i", prev) + ([] if end else und(k, "l", prev)) for k in keys]
                groups += [und(k, "l", prev) for k in keys] if end else []
            cd = classdef(groups)
            in_cds[(kind, end, prev)] = (cd, coverage(cd))
        return in_cds[(kind, end, prev)]

    def subtable(kind, start, end, prev, rules):
        in_cd, cov = input_classes(kind, end, prev)
        sets: dict[int, list] = {}
        for back, inp, ahead in rules:
            rule = ot.ChainSubClassRule()
            bt = [kidx[c] + 1 + (n if start and i == 0 else 0) for i, c in enumerate(back)]
            la = [kidx[c] + 1 + (n if end and i == len(ahead) - 1 else 0) for i, c in enumerate(ahead)]
            rule.Backtrack, rule.BacktrackGlyphCount = list(reversed(bt)), len(bt)
            rule.Input, rule.InputGlyphCount = [], 1
            rule.LookAhead, rule.LookAheadGlyphCount = la, len(la)
            rec = ot.SubstLookupRecord()
            rec.SequenceIndex, rec.LookupListIndex = 0, brk if lv % 2 else nobrk
            rule.SubstLookupRecord, rule.SubstCount = [rec], 1
            c = 1 if kind == "wild" else kidx[inp] + 1 + (n if end and not ahead else 0)
            sets.setdefault(c, []).append(rule)
        st = ot.ChainContextSubst()
        st.Format = 2
        st.Coverage = cov
        st.BacktrackClassDef, st.InputClassDef, st.LookAheadClassDef = bt_cds[start], in_cd, la_cds[end]
        st.ChainSubClassSet = []
        for c in range(max(sets) + 1):
            cs = None
            if c in sets:
                cs = ot.ChainSubClassSet()
                cs.ChainSubClassRule, cs.ChainSubClassRuleCount = sets[c], len(sets[c])
            st.ChainSubClassSet.append(cs)
        st.ChainSubClassSetCount = len(st.ChainSubClassSet)
        return st

    out = []
    for lv in sorted({lv for by_level in rules_by.values() for lv in by_level}, reverse=True):
        for (kind, start, end, prev), by_level in sorted(rules_by.items(), key=lambda kv: str(kv[0])):
            rules = by_level.get(lv, [])
            for at in range(0, len(rules), SYLLABLE_CHUNK):
                out.append(subtable(kind, start, end, prev, rules[at:at + SYLLABLE_CHUNK]))
    return out


def _chain_format1(font: TTFont, rules: list[tuple[list[str], str, int]]) -> list:
    """Chaining contextual substitution subtables in format 1, SUFFIX_CHUNK
    rules each, from (backtrack glyphs in text order, input glyph, lookup
    index) rules. Rules keep their order, which decides which applies first."""
    out = []
    for start in range(0, len(rules), SUFFIX_CHUNK):
        by_input: dict[str, list] = {}
        for back, glyph, lookup in rules[start:start + SUFFIX_CHUNK]:
            rule = ot.ChainSubRule()
            rule.Backtrack = list(reversed(back))       # stored nearest first
            rule.BacktrackGlyphCount = len(back)
            rule.Input, rule.InputGlyphCount = [], 1     # the count includes the first glyph
            rule.LookAhead, rule.LookAheadGlyphCount = [], 0
            record = ot.SubstLookupRecord()
            record.SequenceIndex, record.LookupListIndex = 0, lookup
            rule.SubstLookupRecord, rule.SubstCount = [record], 1
            by_input.setdefault(glyph, []).append(rule)
        st = ot.ChainContextSubst()
        st.Format = 1
        st.Coverage = ot.Coverage()
        st.Coverage.glyphs = sorted(by_input, key=font.getGlyphID)
        st.ChainSubRuleSet = []
        for glyph in st.Coverage.glyphs:
            rule_set = ot.ChainSubRuleSet()
            rule_set.ChainSubRule = by_input[glyph]
            rule_set.ChainSubRuleCount = len(by_input[glyph])
            st.ChainSubRuleSet.append(rule_set)
        st.ChainSubRuleSetCount = len(st.ChainSubRuleSet)
        out.append(st)
    return out


def _guess_gdef(font: TTFont, cmap: dict[int, str]) -> None:
    """Give a font without GDEF glyph classes the ones HarfBuzz guesses for
    it: the glyphs of nonspacing marks are marks, every other glyph a base
    glyph."""
    if "GDEF" in font:
        gdef = font["GDEF"]
    else:
        gdef = font["GDEF"] = newTable("GDEF")
        gdef.table = ot.GDEF()
        gdef.table.Version = 0x00010000
        gdef.table.AttachList = gdef.table.LigCaretList = gdef.table.MarkAttachClassDef = None
    marks = {g for c, g in cmap.items() if unicodedata.category(chr(c)) == "Mn"
             and c not in (0x034F, *range(0x180B, 0x1810), *range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0))}
    gdef.table.GlyphClassDef = _classdef({g: 3 if g in marks else 1 for g in font.getGlyphOrder()})


def _coverage(font: TTFont, glyphs) -> ot.Coverage:
    cov = ot.Coverage()
    cov.glyphs = sorted(set(glyphs), key=font.getGlyphID)
    return cov


def _mark_set(font: TTFont, glyphs) -> int:
    """A new mark filtering set of these glyphs; returns its index."""
    gdef = font["GDEF"].table
    sets = getattr(gdef, "MarkGlyphSetsDef", None)     # GDEF 1.0 has none
    if sets is None:
        gdef.Version = max(gdef.Version, 0x00010002)    # 1.3 adds a VarStore: keep it
        sets = gdef.MarkGlyphSetsDef = ot.MarkGlyphSetsDef()
        sets.MarkSetTableFormat, sets.Coverage = 1, []
    sets.Coverage.append(_coverage(font, glyphs))
    sets.MarkSetCount = len(sets.Coverage)
    return sets.MarkSetCount - 1


def _add_lookup(font: TTFont, kind: int, subtables: list, flag: int = 0, marks: int | None = None) -> int:
    """Append a GSUB lookup; returns its index."""
    lookups = font["GSUB"].table.LookupList.Lookup
    lk = ot.Lookup()
    lk.LookupType, lk.LookupFlag, lk.SubTable = kind, flag, subtables
    lk.SubTableCount = len(subtables)
    if marks is not None:
        lk.LookupFlag |= 0x0010
        lk.MarkFilteringSet = marks
    lookups.append(lk)
    font["GSUB"].table.LookupList.LookupCount = len(lookups)
    return len(lookups) - 1


def _single(mapping: dict[str, str]) -> ot.SingleSubst:
    st = ot.SingleSubst()
    st.mapping = mapping
    return st


def _classdef(classes: dict[str, int]) -> ot.ClassDef:
    cd = ot.ClassDef()
    cd.classDefs = {g: c for g, c in classes.items() if c}
    return cd


def _add_ruler(font: TTFont, column: int, alias: dict[str, list[str]], cmap: dict[int, str]) -> list[str]:
    """Put a bar under every character from index `column` on (PEP 8's limit
    of 79 characters is column 79). Returns the glyphs that draw a bar.

    Runs after every other lookup. A multiple substitution puts an empty mark,
    a slot, after every glyph that isn't a mark (so combining marks don't
    count as columns). Two left-to-right passes see only the slots: base
    glyphs are skipped, and marks outside a mark filtering set. The first
    counts units mod 10 on the slots; the second reads its zeros as carries
    and counts tens, up to one past the column's. A last substitution turns
    the slots past the column into the bar.

    WebKit gives every glyph of a space character a space's width, so a
    space (and a no-break space, and their variants) gets no slot after it:
    it becomes a slot of its own kind, which turns back into the same glyph
    at the end, or into an underlined copy.
    """
    gdef = font["GDEF"].table
    classes = gdef.GlyphClassDef.classDefs
    order = font.getGlyphOrder()
    # Passes that skip base glyphs only skip glyphs GDEF calls base glyphs.
    for g in order:
        classes.setdefault(g, 1)
    spaces = [g for c in (0x20, 0xA0) if c in cmap for g in [cmap[c]] + alias.get(cmap[c], [])]
    letters = [g for g in order if classes[g] != 3 and g not in spaces]
    q, r = divmod(column, RULER_RADIX)
    tens = list(range(q)) + [(q, False), (q, True), q + 1]     # (q, past r) splits the column's ten

    def past(t):
        return t == q + 1 or t == (q, True)

    def recorded(t):
        return t[0] if isinstance(t, tuple) else t
    families = [""] + [str(i) for i in range(len(spaces))]       # "" is the plain slot
    names = {(f, k): f"{RULER_PREFIX}{f}_{k}" for f in families
             for k in ["in"] + [f"u{u}" for u in range(RULER_RADIX)]
             + [f"t{t[0]}{'x' if t[1] else ''}" if isinstance(t, tuple) else f"t{t}" for t in tens]}

    def tname(f, t):
        return names[(f, f"t{t[0]}{'x' if t[1] else ''}" if isinstance(t, tuple) else f"t{t}")]
    slot, bar = RULER_PREFIX, RULER_PREFIX + "_bar"
    underlined = {s: s + RULER_SUFFIX for s in spaces}
    blank = cmap[0x20]
    _add_glyphs(font, [(n, blank) for n in names.values()] + [(slot, blank), (bar, blank)]
                + [(u, s) for s, u in underlined.items()])
    glyf, hmtx = font["glyf"], font["hmtx"]
    width = hmtx[cmap.get(ord("0"), blank)][0]
    pen = TTGlyphPen(None)
    pen.moveTo((-width, -260))
    pen.lineTo((-width, -200))
    pen.lineTo((0, -200))
    pen.lineTo((0, -260))
    pen.closePath()
    glyf[bar] = pen.glyph()
    for n in list(names.values()) + [slot, bar]:
        hmtx[n] = (0, -width if n == bar else 0)
        # Marks, the bar too: kerning that skips marks then sees past them
        # (_skip_ruler gives the kerning that doesn't a mark filtering set).
        classes[n] = 3
    for s, u in underlined.items():
        g = Glyph()
        comp = GlyphComponent()
        comp.glyphName, comp.x, comp.y, comp.flags = bar, hmtx[s][0], 0, 0x0002 | 0x0004
        g.numberOfContours, g.components = -1, [comp]
        glyf[u] = g
        hmtx[u] = (hmtx[s][0], 0)
        classes[u] = classes[s]
    # An underlined space kerns, and takes marks, like the space it copies.
    # (Whatever can't be aliased was noted for the lexer's variants already.)
    copies = {s: [u] for s, u in underlined.items()}
    alias_layout(font, copies)
    _alias_kern(font, copies)
    glyf[bar].recalcBounds(glyf)
    gid = font.getGlyphID

    def coverage(glyphs):
        return _coverage(font, glyphs)

    def mark_set(glyphs):
        return _mark_set(font, glyphs)

    lookups = font["GSUB"].table.LookupList.Lookup

    def add(kind, subtables, flag=0, marks=None):
        return _add_lookup(font, kind, subtables, flag, marks)

    def single(mapping):
        return add(1, [_single(mapping)])

    def rule(back, inp, lookup):
        st = ot.ChainContextSubst()
        st.Format = 3
        st.BacktrackCoverage = [coverage(back)] if back else []
        st.InputCoverage, st.LookAheadCoverage = [coverage(inp)], []
        st.BacktrackGlyphCount, st.InputGlyphCount, st.LookAheadGlyphCount = len(st.BacktrackCoverage), 1, 0
        rec = ot.SubstLookupRecord()
        rec.SequenceIndex, rec.LookupListIndex = 0, lookup
        st.SubstLookupRecord, st.SubstCount = [rec], 1
        return st
    skip_bases = 0x0002 | 0x0004
    top = []
    ins = ot.MultipleSubst()
    ins.mapping = {g: [g, names[("", "in")]] for g in letters}
    ins.mapping.update({s: [names[(str(i), "in")]] for i, s in enumerate(spaces)})
    top.append(add(2, [ins]))
    # Units: each slot is one more than the slot before, mod 10; the first is 0.
    inputs = [names[(f, "in")] for f in families]
    units = [[names[(f, f"u{u}")] for f in families] for u in range(RULER_RADIX)]
    to_unit = [single({names[(f, "in")]: names[(f, f"u{u}")] for f in families}) for u in range(RULER_RADIX)]
    rules = [rule(units[u], inputs, to_unit[(u + 1) % RULER_RADIX]) for u in range(RULER_RADIX)]
    top.append(add(6, rules + [rule(None, inputs, to_unit[0])], skip_bases,
                   mark_set(inputs + sum(units, []))))
    # Tens: one more where the units wrapped to 0, up to one past the column's.
    def ten(t, u):
        if t == q:
            return (q, u >= r)
        return min(t, q + 1)
    to_ten = {t: single({names[(f, f"u{u}")]: tname(f, ten(t, u)) for f in families for u in range(RULER_RADIX)})
              for t in range(q + 2)}
    carry, other = units[0], sum(units[1:], [])
    rules = []
    for t in range(q + 2):
        before = [tname(f, x) for f in families for x in tens if recorded(x) == t]
        rules += [rule(before, carry, to_ten[min(t + 1, q + 1)]), rule(before, other, to_ten[t])]
    outs = [tname(f, t) for f in families for t in tens]
    top.append(add(6, rules + [rule(None, carry, to_ten[0])], skip_bases, mark_set(sum(units, []) + outs)))
    # The bar, and the spaces back.
    final = {}
    for t in tens:
        final[tname("", t)] = bar if past(t) else slot
        for i, s in enumerate(spaces):
            final[tname(str(i), t)] = underlined[s] if past(t) else s
    st = ot.SingleSubst()
    st.mapping = final
    top.append(add(1, [st]))
    done = set()
    for fr in font["GSUB"].table.FeatureList.FeatureRecord:
        if fr.FeatureTag == "calt" and id(fr.Feature) not in done:
            done.add(id(fr.Feature))
            fr.Feature.LookupListIndex += top
            fr.Feature.LookupCount = len(fr.Feature.LookupListIndex)
    font["GSUB"].table.LookupList.LookupCount = len(lookups)
    return [bar] + list(underlined.values())


def _skip_ruler(font: TTFont) -> int:
    """Make GPOS lookups that see marks skip the ruler's glyphs, so a slot or
    a bar between two glyphs doesn't split their kerning pair (or cursive
    connection, or context). A pair, cursive or contextual lookup that
    neither ignores marks nor filters them by set or attachment class gets
    a mark filtering set of every mark but the ruler's: other marks it sees
    as before. Returns how many lookups changed."""
    if "GPOS" not in font:
        return 0
    def kind(lk):
        return lk.SubTable[0].ExtensionLookupType if lk.LookupType == 9 and lk.SubTable else lk.LookupType
    lookups = [lk for lk in font["GPOS"].table.LookupList.Lookup
               if not lk.LookupFlag & (0x0008 | 0x0010 | 0xFF00) and kind(lk) in (2, 3, 7, 8)]
    if lookups:
        classes = font["GDEF"].table.GlyphClassDef.classDefs
        marks = _mark_set(font, [g for g, c in classes.items() if c == 3 and not g.startswith(RULER_PREFIX)])
        for lk in lookups:
            lk.LookupFlag |= 0x0010
            lk.MarkFilteringSet = marks
    return len(lookups)


def _add_brackets(font: TTFont, spec: Spec, lexed: list[tuple[str, str, str]]) -> dict[str, tuple[str, str, str]]:
    """Color brackets by nesting depth (stylistic set 1) and mark the ones
    with no partner on the line (stylistic set 2). `lexed` lists the glyphs
    the lexer draws a counted bracket as: (glyph, its base glyph, character).
    Returns the glyphs it draws, each as (lexer glyph, base glyph, token).

    Runs after every other lookup, the ruler's too, so whether a shaper
    applies the stylistic sets' lookups in lookup order with calt's or after
    them makes no difference. Each counted bracket becomes a temporary mark,
    *unpaired*; the passes that pair brackets up skip base glyphs and see
    only their own marks (a mark filtering set), so they see only brackets.
    Each of `rounds` rounds pairs up every opener with the closer of its
    kind right after it in that view, which then leave the view, so round k
    pairs the brackets with k - 1 levels of pairs inside (theory/README.md,
    Counting: peeling). Kinds come free: `(` next to `]` just doesn't pair. Brackets
    still unpaired after the rounds have no partner on the line (or are
    nested deeper than `rounds`), whether openers or closers: no
    right-to-left pass is needed. Then one left-to-right pass over the
    paired brackets counts their depth modulo the number of colors: each
    keeps the count after it, which is all the next one needs, since paired
    brackets nest properly. A last substitution draws them, as base glyphs
    again.
    """
    b = spec.brackets
    gdef = font["GDEF"].table
    classes = gdef.GlyphClassDef.classDefs
    # The passes skip base glyphs only if GDEF calls them base glyphs.
    for g in font.getGlyphOrder():
        classes.setdefault(g, 1)
    k = len(b.depth)
    blank = font.getBestCmap()[0x20]
    temps, finals, drawn = [], [], {}
    unpaired, paired, colored, final, red = {}, {}, {}, {}, {}
    opener, kind = {}, {}
    for lex, base, ch in lexed:
        opener[lex] = ch in b.openers
        kind[lex] = (b.openers + b.closers).index(ch) + 1    # openers 1.., then closers
        unpaired[lex] = f"{BRACKET_PREFIX}u.{lex}"
        paired[lex] = f"{BRACKET_PREFIX}p.{lex}"
        temps += [unpaired[lex], paired[lex]]
        for c in range(k):
            colored[(lex, c)] = f"{BRACKET_PREFIX}{c + 1}.{lex}"
            final[(lex, c)] = f"{lex}{BRACKET_SUFFIX}{c + 1}"
            temps.append(colored[(lex, c)])
            finals.append((final[(lex, c)], base))
            drawn[final[(lex, c)]] = (lex, base, b.depth[c])
        if b.unmatched:
            red[lex] = f"{lex}{BRACKET_SUFFIX}{UNMATCHED}"
            finals.append((red[lex], base))
            drawn[red[lex]] = (lex, base, b.unmatched)
    _add_glyphs(font, [(t, blank) for t in temps] + finals)
    hmtx = font["hmtx"]
    for t in temps:
        hmtx[t] = (0, 0)
        classes[t] = 3
    aliases: dict[str, list[str]] = {}
    for name, base in finals:
        aliases.setdefault(base, []).append(name)
    alias_layout(font, aliases)

    skip_bases = 0x0002 | 0x0004
    # Nested lookups first: a bracket paired, or given its color.
    to_paired = _add_lookup(font, 1, [_single({unpaired[x]: paired[x] for x in unpaired})])
    to_color = [_add_lookup(font, 1, [_single({paired[x]: colored[(x, c)] for x in paired})]) for c in range(k)]
    enter = _add_lookup(font, 1, [_single(dict(unpaired))])
    # One round: an opener and the next unpaired bracket, if it closes it.
    kinds = {unpaired[x]: kind[x] for x in unpaired}
    st = ot.ChainContextSubst()
    st.Format = 2
    st.Coverage = _coverage(font, [g for g, kind in kinds.items() if kind <= len(b.pairs)])
    st.BacktrackClassDef, st.LookAheadClassDef = _classdef({}), _classdef({})
    st.InputClassDef = _classdef(kinds)
    st.ChainSubClassSet = [None]
    for o in range(1, len(b.pairs) + 1):
        r = ot.ChainSubClassRule()
        r.Backtrack, r.BacktrackGlyphCount = [], 0
        r.Input, r.InputGlyphCount = [o + len(b.pairs)], 2
        r.LookAhead, r.LookAheadGlyphCount = [], 0
        r.SubstLookupRecord = []
        for pos in (0, 1):
            rec = ot.SubstLookupRecord()
            rec.SequenceIndex, rec.LookupListIndex = pos, to_paired
            r.SubstLookupRecord.append(rec)
        r.SubstCount = 2
        cs = ot.ChainSubClassSet()
        cs.ChainSubClassRule, cs.ChainSubClassRuleCount = [r], 1
        st.ChainSubClassSet.append(cs)
    st.ChainSubClassSetCount = len(st.ChainSubClassSet)
    sees_unpaired = _mark_set(font, unpaired.values())
    rounds = [_add_lookup(font, 6, [st], skip_bases, sees_unpaired) for _ in range(b.rounds)]
    # Depth, among the paired brackets: an opener takes the count before it
    # and adds one; a closer takes one less. Each colored bracket's
    # backtrack class is the count after it, plus one.
    after = {}
    for (x, c), g in colored.items():
        after[g] = ((c + 1) % k if opener[x] else c) + 1
    inputs = {paired[x]: 1 if opener[x] else 2 for x in paired}
    st = ot.ChainContextSubst()
    st.Format = 2
    st.Coverage = _coverage(font, inputs)
    st.BacktrackClassDef, st.InputClassDef, st.LookAheadClassDef = _classdef(after), _classdef(inputs), _classdef({})
    st.ChainSubClassSet = [None]
    for side in (1, 2):          # openers, closers
        cs = ot.ChainSubClassSet()
        cs.ChainSubClassRule = []
        for a in range(k):
            color = a if side == 1 else (a - 1) % k
            r = ot.ChainSubClassRule()
            r.Backtrack, r.BacktrackGlyphCount = [a + 1], 1
            r.Input, r.InputGlyphCount = [], 1
            r.LookAhead, r.LookAheadGlyphCount = [], 0
            rec = ot.SubstLookupRecord()
            rec.SequenceIndex, rec.LookupListIndex = 0, to_color[color]
            r.SubstLookupRecord, r.SubstCount = [rec], 1
            cs.ChainSubClassRule.append(r)
        if side == 1:      # the first paired bracket on the line
            r = ot.ChainSubClassRule()
            r.Backtrack, r.BacktrackGlyphCount = [], 0
            r.Input, r.InputGlyphCount = [], 1
            r.LookAhead, r.LookAheadGlyphCount = [], 0
            rec = ot.SubstLookupRecord()
            rec.SequenceIndex, rec.LookupListIndex = 0, to_color[0]
            r.SubstLookupRecord, r.SubstCount = [rec], 1
            cs.ChainSubClassRule.append(r)
        cs.ChainSubClassRuleCount = len(cs.ChainSubClassRule)
        st.ChainSubClassSet.append(cs)
    st.ChainSubClassSetCount = len(st.ChainSubClassSet)
    depth = _add_lookup(font, 6, [st], skip_bases, _mark_set(font, list(paired.values()) + list(colored.values())))
    mark = [_add_lookup(font, 1, [_single({unpaired[x]: red[x] for x in red})])] if red else []
    # Back to base glyphs: colored ones drawn in color, the rest as before.
    back = {g: final[key] for key, g in colored.items()}
    back.update({unpaired[x]: x for x in unpaired})
    back.update({paired[x]: x for x in paired})
    last = _add_lookup(font, 1, [_single(back)])
    _add_features(font, {BRACKET_SETS["depth"][0]: [enter, *rounds, depth, last],
                         BRACKET_SETS["unmatched"][0]: [enter, *rounds, *mark, last]})
    return drawn


def _add_features(font: TTFont, features: dict[str, list[int]]) -> None:
    """Add GSUB features of these lookups to every script and language."""
    table = font["GSUB"].table
    records = table.FeatureList.FeatureRecord
    new = []
    for tag, indices in sorted(features.items()):
        fr = ot.FeatureRecord()
        fr.FeatureTag = tag
        fr.Feature = ot.Feature()
        fr.Feature.FeatureParams = None
        fr.Feature.LookupListIndex = list(indices)
        fr.Feature.LookupCount = len(indices)
        records.append(fr)
        new.append(len(records) - 1)
    table.FeatureList.FeatureCount = len(records)
    for sr in table.ScriptList.ScriptRecord:
        for ls in [sr.Script.DefaultLangSys] + [r.LangSys for r in sr.Script.LangSysRecord]:
            if ls is not None:
                ls.FeatureIndex = list(ls.FeatureIndex) + new
                ls.FeatureCount = len(ls.FeatureIndex)


def _name_features(font: TTFont, names: dict[str, str]) -> None:
    """Give stylistic sets the names apps show for them."""
    for fr in font["GSUB"].table.FeatureList.FeatureRecord:
        if fr.FeatureTag in names:
            fr.Feature.FeatureParams = ot.FeatureParamsStylisticSet()
            fr.Feature.FeatureParams.Version = 0
            fr.Feature.FeatureParams.UINameID = font["name"].addName(names[fr.FeatureTag], minNameID=255)


def _add_glyphs(font: TTFont, new_glyphs: list[tuple[str, str]]) -> None:
    glyf, hmtx = font["glyf"], font["hmtx"]
    old_order = font.getGlyphOrder()
    # Decompile while the glyph order still matches the binary tables.
    per_glyph = {tag: font[tag] for tag in PER_GLYPH_TABLES if tag in font}
    for tag, maps in (("HVAR", ("AdvWidthMap", "LsbMap", "RsbMap")),
                      ("VVAR", ("AdvHeightMap", "TsbMap", "BsbMap", "VOrgMap"))):
        if tag not in per_glyph:
            continue
        t = per_glyph[tag].table
        for attr in maps:
            m = getattr(t, attr, None)
            if m is None and attr in ("AdvWidthMap", "AdvHeightMap"):
                # No map means glyph ID == variation index; new IDs need a map.
                m = ot.VarIdxMap()
                m.mapping = {g: i for i, g in enumerate(old_order)}
                setattr(t, attr, m)
            if m is not None:
                for name, base in new_glyphs:
                    m.mapping[name] = m.mapping[base]
    if "hdmx" in per_glyph:
        hdmx = per_glyph["hdmx"].hdmx
        for ppem in hdmx:
            hdmx[ppem] = {g: hdmx[ppem][g] for g in old_order}
    for name, base in new_glyphs:
        if "hdmx" in per_glyph:
            for widths in per_glyph["hdmx"].hdmx.values():
                widths[name] = widths[base]
        if "LTSH" in per_glyph:
            per_glyph["LTSH"].yPels[name] = per_glyph["LTSH"].yPels[base]
        if "vmtx" in per_glyph:
            per_glyph["vmtx"][name] = per_glyph["vmtx"][base]
        if "VORG" in per_glyph and base in per_glyph["VORG"].VOriginRecords:
            per_glyph["VORG"].VOriginRecords[name] = per_glyph["VORG"].VOriginRecords[base]
        # gvar: a variant is a composite of its base, so it varies with it and
        # needs no deltas of its own; fontTools writes empty entries.
    order = old_order + [n for n, _ in new_glyphs]
    font.setGlyphOrder(order)
    glyf.glyphOrder = order
    for name, base in new_glyphs:
        src = glyf[base]
        g = Glyph()
        if src.numberOfContours == 0:
            g.numberOfContours = 0
        else:
            comp = GlyphComponent()
            comp.glyphName = base
            comp.x = comp.y = 0
            comp.flags = 0x0002 | 0x0004 | 0x0200   # XY values, round, USE_MY_METRICS
            g.numberOfContours = -1
            g.components = [comp]
        glyf[name] = g
        hmtx[name] = hmtx[base]
    if "post" in font and hasattr(font["post"], "extraNames"):
        font["post"].formatType = 2.0
        if not hasattr(font["post"], "mapping"):   # absent after subsetting
            font["post"].mapping = {}


def _alias_kern(font: TTFont, alias: dict[str, list[str]]) -> list[str]:
    """Give the legacy `kern` table a pair for every variant of each kerned pair.

    Shapers fall back to `kern` when GPOS has no kerning (HarfBuzz) or the
    font has no GPOS. A format 0 subtable's 16-bit length caps it at 10,920
    pairs, so the expanded pairs are split across subtables; shapers apply
    every subtable, and each pair appears in only one.
    """
    if "kern" not in font:
        return []
    notes = []
    max_pairs = (0xFFFF - 14) // 6
    tables = []
    for st in font["kern"].kernTables:
        if getattr(st, "format", None) != 0:
            notes.append(f"kern subtable format {getattr(st, 'format', '?')} not aliased")
            tables.append(st)
            continue
        pairs = {}
        for (left, right), value in st.kernTable.items():
            for l in [left] + alias.get(left, []):
                for r in [right] + alias.get(right, []):
                    pairs[(l, r)] = value
        items = sorted(pairs.items(), key=lambda kv: (font.getGlyphID(kv[0][0]), font.getGlyphID(kv[0][1])))
        for i in range(0, max(len(items), 1), max_pairs):
            chunk = copy.copy(st)
            chunk.kernTable = dict(items[i:i + max_pairs])
            tables.append(chunk)
    font["kern"].kernTables = tables
    font["kern"].nTables = len(tables)
    return notes


def alias_layout(font: TTFont, alias: dict[str, list[str]]) -> list[str]:
    """Make GDEF and GPOS treat every variant glyph like its base glyph.

    The base font's kerning and mark anchors are keyed by glyph, so without
    this a lexed glyph loses them. Returns a note for each subtable that could
    only be aliased in part.
    """
    gid = font.getGlyphID

    def classdef(cd):
        if cd is not None:
            for g, c in list(cd.classDefs.items()):
                for v in alias.get(g, ()):
                    cd.classDefs[v] = c

    def coverage(cov, *arrays):
        """Add variants to `cov`, sharing the base glyph's entry in each
        parallel array. Returns the new arrays."""
        if cov is None:
            return arrays
        rows = list(zip(cov.glyphs, *arrays)) if arrays else [(g,) for g in cov.glyphs]
        rows += [(v, *r[1:]) for r in rows for v in alias.get(r[0], ())]
        rows.sort(key=lambda r: gid(r[0]))
        cov.glyphs = [r[0] for r in rows]
        return tuple([r[i] for r in rows] for i in range(1, len(arrays) + 1))

    if "GDEF" in font:
        gdef = font["GDEF"].table
        classdef(gdef.GlyphClassDef)
        classdef(gdef.MarkAttachClassDef)
        if getattr(gdef, "MarkGlyphSetsDef", None):
            for cov in gdef.MarkGlyphSetsDef.Coverage:
                coverage(cov)
        if gdef.AttachList:
            al = gdef.AttachList
            al.AttachPoint, = coverage(al.Coverage, al.AttachPoint)
        if gdef.LigCaretList:
            lc = gdef.LigCaretList
            lc.LigGlyph, = coverage(lc.Coverage, lc.LigGlyph)

    notes: list[str] = []
    if "GPOS" not in font:
        return notes
    for li, lookup in enumerate(font["GPOS"].table.LookupList.Lookup):
        for st in lookup.SubTable:
            kind = lookup.LookupType
            if kind == 9:
                kind, st = st.ExtensionLookupType, st.ExtSubTable
            fmt = st.Format
            if kind == 1:
                if fmt == 1:
                    coverage(st.Coverage)
                else:
                    st.Value, = coverage(st.Coverage, st.Value)
            elif kind == 2:
                if fmt == 1:
                    for ps in {id(p): p for p in st.PairSet}.values():
                        recs = list(ps.PairValueRecord)
                        for r in ps.PairValueRecord:
                            for v in alias.get(r.SecondGlyph, ()):
                                nr = copy.copy(r)
                                nr.SecondGlyph = v
                                recs.append(nr)
                        ps.PairValueRecord = sorted(recs, key=lambda r: gid(r.SecondGlyph))
                    st.PairSet, = coverage(st.Coverage, st.PairSet)
                else:
                    coverage(st.Coverage)
                    classdef(st.ClassDef1)
                    classdef(st.ClassDef2)
            elif kind == 3:
                st.EntryExitRecord, = coverage(st.Coverage, st.EntryExitRecord)
            elif kind in (4, 5, 6):
                marks, bases = {
                    4: (("MarkCoverage", "MarkArray", "MarkRecord"),
                        ("BaseCoverage", "BaseArray", "BaseRecord")),
                    5: (("MarkCoverage", "MarkArray", "MarkRecord"),
                        ("LigatureCoverage", "LigatureArray", "LigatureAttach")),
                    6: (("Mark1Coverage", "Mark1Array", "MarkRecord"),
                        ("Mark2Coverage", "Mark2Array", "Mark2Record")),
                }[kind]
                for cov_name, arr_name, rec_name in (marks, bases):
                    arr = getattr(st, arr_name)
                    new, = coverage(getattr(st, cov_name), getattr(arr, rec_name))
                    setattr(arr, rec_name, new)
            elif kind in (7, 8):
                if fmt == 1:
                    # Rules list literal glyph sequences; aliasing them would
                    # multiply the rules. Only the first glyph is aliased.
                    sets = "PosRuleSet" if kind == 7 else "ChainPosRuleSet"
                    new, = coverage(st.Coverage, getattr(st, sets))
                    setattr(st, sets, new)
                    notes.append(f"GPOS lookup {li}: contextual format 1, only first glyphs aliased")
                elif fmt == 2:
                    coverage(st.Coverage)
                    for name in ("ClassDef", "BacktrackClassDef", "InputClassDef", "LookAheadClassDef"):
                        classdef(getattr(st, name, None))
                else:
                    for name in ("Coverage", "BacktrackCoverage", "InputCoverage", "LookAheadCoverage"):
                        for cov in getattr(st, name, None) or []:
                            coverage(cov)
    return notes


def subset_font(font: TTFont, unicodes: list[int]) -> None:
    """Keep only these characters of the base font, in place.

    Every state that any character can enter (strings, comments) costs one
    variant per character, so this is the main lever on glyph count and size.
    Layout tables are kept for the remaining glyphs.
    """
    opts = subset.Options()
    opts.layout_features = ["*"]
    opts.layout_scripts = ["*"]
    opts.layout_closure = False      # GSUB is replaced; don't keep its alternates
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.name_legacy = True
    opts.glyph_names = True
    opts.notdef_outline = True
    opts.hinting = True
    opts.legacy_kern = True
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=unicodes)
    sub.subset(font)


def _langsys_features(table) -> dict[str, frozenset]:
    """Script tag -> the (feature tag, lookups) its default language uses."""
    out = {}
    for r in table.ScriptList.ScriptRecord:
        ls = r.Script.DefaultLangSys
        feats = table.FeatureList.FeatureRecord
        out[r.ScriptTag] = frozenset(
            (feats[i].FeatureTag, tuple(feats[i].Feature.LookupListIndex))
            for i in (ls.FeatureIndex if ls else []))
    return out


def _splits_script_runs(font: TTFont) -> bool:
    """Would Core Text shape each script as its own run with this GPOS?

    Observed with Core Text on macOS 27, not documented: it splits when the
    scripts get different features, or when there is an `arab` entry at all.
    """
    if "GPOS" not in font:
        return False
    per_script = _langsys_features(font["GPOS"].table)
    return "arab" in per_script or len(set(per_script.values())) > 1


def _unify_gpos_scripts(font: TTFont) -> list[str]:
    """Give every script and language the union of GPOS's features, under
    DFLT and latn only, so Core Text has no reason to split runs."""
    if "GPOS" not in font:
        return []
    t = font["GPOS"].table
    if getattr(t, "FeatureVariations", None):
        return ["GPOS has FeatureVariations; scripts not unified"]
    used = set()
    for r in t.ScriptList.ScriptRecord:
        for ls in [r.Script.DefaultLangSys] + [l.LangSys for l in r.Script.LangSysRecord]:
            if ls:
                used |= set(ls.FeatureIndex)
    lookups: dict[str, set[int]] = {}
    params = {}
    for i in sorted(used):
        fr = t.FeatureList.FeatureRecord[i]
        lookups.setdefault(fr.FeatureTag, set()).update(fr.Feature.LookupListIndex)
        params.setdefault(fr.FeatureTag, fr.Feature.FeatureParams)
    records = []
    for tag in sorted(lookups):
        fr = ot.FeatureRecord()
        fr.FeatureTag = tag
        fr.Feature = ot.Feature()
        fr.Feature.FeatureParams = params[tag]
        fr.Feature.LookupListIndex = sorted(lookups[tag])
        records.append(fr)
    t.FeatureList.FeatureRecord = records
    scripts = []
    for tag in ("DFLT", "latn"):
        ls = ot.LangSys()
        ls.LookupOrder = None
        ls.ReqFeatureIndex = 0xFFFF
        ls.FeatureIndex = list(range(len(records)))
        sr = ot.ScriptRecord()
        sr.ScriptTag = tag
        sr.Script = ot.Script()
        sr.Script.DefaultLangSys = ls
        sr.Script.LangSysRecord = []
        scripts.append(sr)
    t.ScriptList.ScriptRecord = scripts
    return []


def set_family_name(font: TTFont, family: str) -> None:
    """Name the font `family` (Regular), so it can't be mistaken for its base font."""
    name = font["name"]
    ps = re.sub(r"[^A-Za-z0-9-]", "", family) + "-Regular"
    for rec_id in (16, 17, 21, 22):
        name.removeNames(nameID=rec_id)
    for rec_id, value in ((1, family), (2, "Regular"), (3, f"{ps};fontlex"),
                          (4, f"{family} Regular"), (6, ps)):
        name.setName(value, rec_id, 3, 1, 0x409)
        name.setName(value, rec_id, 1, 0, 0)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("spec")
    ap.add_argument("--base", required=True, help="base TrueType font")
    ap.add_argument("--out", default="build", help="output directory")
    ap.add_argument("--unicodes", help="keep only these characters of the base font, "
                    "e.g. U+0020-007E,U+00A0-024F (fewer glyphs, smaller font)")
    ap.add_argument("--unify-scripts", action="store_true",
                    help="apply all of GPOS's scripts' positioning to every script, so "
                         "Core Text doesn't split runs (and reset the lexer) at script changes")
    args = ap.parse_args(argv)

    try:
        spec = load_spec(args.spec)
        unicodes = subset.parse_unicodes(args.unicodes) if args.unicodes else None
        res = compile_font(spec, args.base, unify_scripts=args.unify_scripts, unicodes=unicodes)
    except SpecError as e:
        print(f"spec error: {e}", file=sys.stderr)
        return 2

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9]+", "-", spec.name).strip("-")
    ttf = out / f"{stem}.ttf"
    res.font.save(str(ttf))
    res.font.flavor = "woff2"
    res.font.save(str(out / f"{stem}.woff2"))
    (out / f"{stem}.fea").write_text(res.fea)
    (out / f"{stem}.glyphmap.json").write_text(json.dumps(res.glyphmap))
    print(json.dumps({"font": str(ttf), **res.stats}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

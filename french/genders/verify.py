#!/usr/bin/env python3
"""Check Fontlex French Genders letter by letter against its lexicon and rules.

    python french/genders/verify.py build/Fontlex-French-Genders.ttf \\
        [--shaper harfbuzz --shaper coretext] [--corpus FILE ...]

expected() is the reference: what color the font should draw each character
in, from the lexicon and the rules gfont.py's docstring lists, written
separately from the passes. The checks shape every listed word alone,
capitalized, in capitals, in punctuation, in a sentence and after l'; every
context word after each kind of cue, after a subject and an article, after
two spaces and before a listed noun, and with each reading marker; every cue
before a sample of context words; every compound alone, capitalized, in a
sentence, with a curly apostrophe, joined to another word and with a letter
added; words before -là, -ci and other hyphens; listed words inside longer
words and made-up words. Each character must come out in the color
expected() gives it, or plain. Corpus files are checked line by line.
Markers must add no width.
"""

import argparse
import io
import random
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
import test_fontlex  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402

sys.path.insert(0, str(HERE))
import gfont  # noqa: E402
from gfont import APOSTROPHES, ARTICLES, JOINERS, LEFT_JOINERS, MARKERS, VOWELS  # noqa: E402

READING = {ch: kind for kind, ch in MARKERS.items()}
NOUN, VERB = MARKERS["noun"], MARKERS["verb"]
LETTERSET, WORD = set(), None


def use_font(data):
    """Read words as the font does: French letters, and the font's other
    letters (gfont.extra_letters)."""
    global LETTERSET, WORD
    cmap = TTFont(io.BytesIO(data) if isinstance(data, bytes) else data).getBestCmap()
    LETTERSET = set(gfont.LETTERS + gfont.LETTERS.upper()) | set(gfont.extra_letters(cmap))
    WORD = re.compile("[" + "".join(sorted(re.escape(c) for c in LETTERSET)) + "]+")


use_font(str(ROOT / "fonts" / "NotoSans-Regular.ttf"))


def expected(text, lex):
    """The color of each character of `text`, as the font should draw it:
    m, f, or . for plain."""
    n = len(text)
    low = text.replace("’", "'")
    toks = [(m.start(), m.end()) for m in WORD.finditer(text)]
    ends = {e: i for i, (_, e) in enumerate(toks)}

    def joined_start(i):          # pass 3: a word right after a hyphen or another left joiner
        s, e = toks[i]
        return e - s > 1 and s > 0 and text[s - 1] in LEFT_JOINERS

    def joined_end(i):            # pass 3: a word right before a hyphen, not -là or -ci
        s, e = toks[i]
        if e - s == 1 or e >= n or text[e] != "-":
            return False
        return not (text[e + 1:e + 3].lower() in JOINERS and (e + 3 >= n or text[e + 3] not in LETTERSET))

    def free(i):
        return not joined_start(i) and not joined_end(i)

    # 4. Cues, case ignored: l'un and quelqu'un make un a pronoun, and a
    # subject, one space and an article the article; else a determiner is a
    # cue; l' needs its apostrophe.
    cue, i = {}, 0
    while i < len(toks):
        s, e = toks[i]
        w = text[s:e].lower()
        if e - s > 1 and not free(i):
            i += 1
            continue
        if i + 1 < len(toks) and low[e:e + 1] == "'" and toks[i + 1][0] == e + 1:
            s2, e2 = toks[i + 1]
            if (w, text[s2:e2].lower()) in lex.pronouns and not joined_end(i + 1):
                cue[i + 1] = "pronoun"
                i += 2
                continue
        if w in lex.subjects and i + 1 < len(toks) and text[e:e + 1] == " " and toks[i + 1][0] == e + 1:
            s2, e2 = toks[i + 1]
            w2 = text[s2:e2].lower()
            if (w2 in ARTICLES and e2 - s2 > 1 and not joined_end(i + 1)) or (w2 == "l" and low[e2:e2 + 1] == "'"):
                cue[i + 1] = "pronoun"
                i += 2
                continue
        if e - s == 1:
            if w == "l" and low[e:e + 1] == "'":
                cue[i] = "hide"
        elif w in lex.determiners:
            cue[i] = lex.determiners[w]
        i += 1
    # 5. mon, ton, son hide the gender before a vowel or h.
    for i, k in list(cue.items()):
        if k == "poss":
            e = toks[i][1]
            cue[i] = "hide" if text[e:e + 1] == " " and text[e + 1:e + 2].lower() in VOWELS else "m"
    # 6. Words and compounds, lowercase.
    units, i = [], 0             # (token indices, "A" colored by the lists or "K" waiting for a cue, genders)
    while i < len(toks):
        s, e = toks[i]
        w = text[s:e]
        found = None
        if not joined_start(i):
            for c in lex.by_start.get(w, ()):
                end = s + len(c)
                if low[s:end] == c and end in ends and not joined_end(ends[end]):
                    found = c
                    break
        if found:
            last = ends[s + len(found)]
            units.append((list(range(i, last + 1)), "A", lex.words[found]))
            i = last + 1
            continue
        if free(i) and w in lex.words:
            units.append(([i], "A", lex.words[w]))
        elif free(i) and w in lex.context:
            gs = lex.context[w]
            units.append(([i], "A" if len(gs) == 1 and text[e:e + 1] == NOUN else "K", gs))
        i += 1
    # 7. A word waiting for a cue: a determiner and one space before it, or l'.
    kind, gender = [None] * n, [None] * n
    for idx, k, gs in units:
        if k == "K":
            i, s = idx[0], toks[idx[0]][0]
            c = None
            if i and toks[i - 1][1] == s - 1:
                ps, pe = toks[i - 1]
                if text[s - 1] == " " and pe - ps > 1:
                    c = cue.get(i - 1)
                elif text[s - 1] in APOSTROPHES and pe - ps == 1 and cue.get(i - 1) == "hide":
                    c = "hide"
            if c in ("m", "f") and c in gs:
                k, gs = "C", c
            elif c == "hide" and len(gs) == 1:
                k = "C"
            else:
                continue
        for i in idx:
            for p in range(*toks[i]):
                kind[p], gender[p] = k, gs
    # 9. Right to left: a marker for a verb uncolors a word (a compound
    # whole), and a listed noun after a space uncolors a word colored by a cue.
    for p in range(n - 1, -1, -1):
        if kind[p] in ("A", "C"):
            nx = text[p + 1] if p + 1 < n else ""
            if nx == VERB or (p + 1 < n and kind[p + 1] == "R") \
                    or (nx in "-" + APOSTROPHES and p + 2 < n and kind[p + 2] == "R") \
                    or (kind[p] == "C" and nx == " " and p + 2 < n and kind[p + 2] == "A"):
                kind[p] = "R"
    return "".join(gender[p] if kind[p] in ("A", "C") else "." for p in range(n))


class View:
    def __init__(self, data, shaper):
        self.order = TTFont(io.BytesIO(data)).getGlyphOrder()
        self.shaper = shaper

    def colors(self, text):
        """What the font draws for each character: m or f for a colored
        letter, . for a plain glyph, ? for a glyph that should never be drawn."""
        out = ["." if c in READING else "?" for c in text]
        for gid, cluster, *_ in self.shaper.shape(text)[0]:
            name = self.order[gid] if gid is not None else ""     # None: drawn by a fallback font
            if text[cluster] in READING or name in gfont.MARKER_GLYPHS:
                continue
            if name.endswith(".masc"):
                out[cluster] = "m"
            elif name.endswith(".fem"):
                out[cluster] = "f"
            elif ".v_" in name or name.endswith((".vs1", ".vs2")):
                out[cluster] = "?"          # a variant the last lookup should have mapped back
            else:
                out[cluster] = "."
        return "".join(out)


def cases(lex, rng):
    words = sorted(w for w in lex.words if w not in lex.compounds)
    context = sorted(lex.context)
    nouns = [w for w in words if len(w) > 3][:: max(1, len(words) // 400)]
    cues = sorted(lex.determiners)
    for i, w in enumerate(words + context):
        yield w
        yield w.capitalize()
        yield w.upper()
        yield f"({w}),"
        yield f"Je crois que {w} est là."
        yield f"l'{w}"
        if i % 10 == 0:
            yield f"{w}{NOUN} x"
            yield f"{w}{VERB}, x"
            yield f"ce {w}-là"
            yield f"{w}-ci"
            yield f"{w}-x"
            yield f"x-{w}"
            yield f"re{w}"
            yield f"{w}x"
    for i, w in enumerate(context):
        for c in ("le", "la", "les", "l'", "mon", "ma", "son", "une", "aux", "Cette", "LES"):
            yield f"{c} {w}" if not c.endswith("'") else c + w
        yield f"il la {w}"
        yield f"Ils les {w}"
        yield f"on l’{w}"
        yield f"la  {w}"
        yield f"une petite {w}"
        yield f"La {w.upper()}"
        yield f"la {w} {rng.choice(nouns)}"
        yield f"le {w} {rng.choice(nouns).capitalize()}"
        yield f"la {w}{VERB} x"
        yield f"les {w}{NOUN}."
        yield f"un {w}{NOUN} {rng.choice(nouns)}"
        if i % 20 == 0:
            yield f"le {w}-là"
            yield f"la {w} -x"
    for c in cues:
        for w in rng.sample(context, 40):
            yield f"{c} {w}" if not c.endswith("'") else c + w
            yield f"{c.capitalize()} {w}, puis {c} {rng.choice(words)}"
    for s in sorted(lex.subjects):
        for a in ARTICLES:
            for w in rng.sample(context, 5):
                yield f"{s} {a} {w}" if not a.endswith("'") else f"{s} {a}{w}"
                yield f"{s.capitalize()}  {a} {w}" if not a.endswith("'") else f"{s}-{a}{w}"
    for c in sorted(lex.compounds):
        yield c
        yield c.capitalize()
        yield f"Il dit : {c}, puis rien."
        yield c.replace("'", "’")
        yield c + "s"
        yield f"{c}-x"
        yield f"x-{c}"
        yield f"le {c}{VERB} x"
    for _ in range(3000):        # made-up words and listed words inside longer ones
        w = rng.choice(words + context)
        yield rng.choice(["x", "in", "re"]) + w
        yield w + rng.choice(["x", "zz", "q"])
        yield "".join(rng.choice(gfont.LETTERS) for _ in range(rng.randint(2, 9)))


def report(label, texts, view, lex, name, show):
    """Shape each text and compare it with expected(); returns the misses."""
    bad, shown, t = 0, 0, time.perf_counter()
    for text in texts:
        want, got = expected(text, lex), view.colors(text)
        if want != got:
            bad += 1
            if shown < show:
                shown += 1
                print(f"  {text!r}\n    expected {want}\n    drawn    {got}")
    ms = (time.perf_counter() - t) * 1000 / max(1, len(texts))
    print(f"{label}: {len(texts) - bad}/{len(texts)} right ({name}, {ms:.3f} ms each)")
    return bad


def widths(view, lex, name):
    """A marker adds no width."""
    texts = [w for w in sorted(lex.context)[::20] + sorted(lex.words)[::200]]
    texts = [(f"la {w}{m}", f"la {w}") for w in texts for m in MARKERS.values()]
    bad = [a for a, b in texts if view.shaper.shape(a)[1] != view.shaper.shape(b)[1]]
    print(f"width with a marker: {len(texts) - len(bad)}/{len(texts)} the same ({name})"
          + (f"; e.g. {bad[:5]}" if bad else ""))
    return len(bad)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("font")
    ap.add_argument("--lexicon", default=str(HERE / "lexicon"))
    ap.add_argument("--shaper", action="append", choices=sorted(test_fontlex.SHAPERS))
    ap.add_argument("--corpus", nargs="*", default=[])
    ap.add_argument("--show", type=int, default=10)
    args = ap.parse_args()
    lex = gfont.Lexicon(args.lexicon)
    data = Path(args.font).read_bytes()
    use_font(data)
    failed = 0
    for name in args.shaper or ["harfbuzz"]:
        view = View(data, test_fontlex.SHAPERS[name](data))
        sets = [("lexicon words in context", list(cases(lex, random.Random(1))))]
        for path in args.corpus:
            sets.append((f"lines of {path}", [l for l in Path(path).read_text(encoding="utf-8").splitlines()
                                              if l.strip()]))
        for label, texts in sets:
            failed += report(label, texts, view, lex, name, args.show)
        failed += widths(view, lex, name)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

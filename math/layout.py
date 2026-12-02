"""What Fontlex Math draws for a line of text: the reference the font is
checked against.

A line is ordinary text in which a small subset of LaTeX is laid out:

    \\frac{N}{D}    a fraction            x^a  x^{..}   a superscript
    \\binom{N}{K}   a binomial coefficient: N over K, no bar, in parentheses
    \\sqrt{X}       a square root         x_a  x_{..}   a subscript
    \\overline{X}   a bar over X          x_a^b  x^b_a  stacked scripts
    \\hat{X} ...    an accent (ACCENTS) on each character of X
    \\overrightarrow{X}  one arrow over X, as \\vec over two or more
                   letters is (\\vec{AB})
    \\left( X \\right)  X between delimiters (LEFT, RIGHT) as tall as it
                   needs (its kind, as a root's)
    {X}            a group
    \\alpha ...     a symbol (SYMBOLS); \\sin ... an operator name (OPERATORS)

A construct the font can't lay out shows as the source text, in the style
of whatever contains it. That's the case when it is incomplete (a brace
never closed, a fraction without its denominator, or BRACE_LIMIT braces
open when another one opens: that one and the rest of the line are text), holds a space (Safari
gives a space its full width wherever it is, so nothing can be placed
across one), has a brace closed by \\right or a \\left( closed by a brace, nests deeper than MAX_DEPTH (MAX_FRACTIONS for fractions), or,
for a construct that isn't inside another, runs longer than MAX_CHARS
characters. Everything else is plain text, drawn in the text style.

Sizes are in font units. Text is set in three styles (text, script,
scriptscript, as in TeX): style 0 at full size, 1 at 0.7 and 2 at 0.5.
Every advance is a multiple of UNIT.

layout(line) returns (ink, advance): ink is a sorted list of
  ("glyph", name, style, x, y)        a character's glyph (name in the base
                                      font) at `style`, its origin at (x, y)
  ("accent", code, style, x, y)       an accent (ACCENTS) over the character
                                      at (x, y)
  ("rule", x0, x1, y0, y1)            a fraction bar, or a root's or
                                      \\overline's overbar
  ("radical", style, kind, x, y)      a radical sign, `kind` its height
  ("paren", side, style, kind, x, y)  a binomial's parenthesis, side "L" or
                                      "R", kind 1 if a part holds a fraction
  ("arrow", x0, x1, y0, y1)           a wide arrow's head (arrow_head), by its box
  ("delim", char, style, kind, x, y)  a \\left or \\right delimiter taller than
                                      a character (kind 1 or 2, delim_reach)
and advance the line's width. Rules that touch or overlap at the same
height are merged, since the font draws them in pieces.
"""

UNIT = 30
SCALE = (1.0, 0.7, 0.5)
WIDTH = (600, 420, 300)        # a character's advance in each style
MARGIN = 60                    # space on each side of a fraction
AXIS = (330, 230, 170)         # the fraction bar's center above the baseline
RULE = (40, 30, 20)            # bar and overbar thickness
GAP = (70, 50, 40)             # clearance between a bar and what's above or below it
DEPTH = (180, 130, 90)         # how far a character reaches below the baseline
HEIGHT = (760, 530, 380)       # and above it
SUP = (380, 270, 190)          # a superscript's baseline, above the base's
SUB = (160, 110, 80)           # a subscript's, below it
SUB_STACKED = (220, 150, 110)  # a subscript's below a superscript

PAREN = (240, 180, 120)        # a binomial's parenthesis: its box's width

MAX_DEPTH = 3       # constructs inside constructs
MAX_FRACTIONS = 2   # fractions (and binomials) inside fractions
MAX_CHARS = 30      # characters in a construct that isn't inside another
BRACE_LIMIT = MAX_DEPTH + 1   # braces open at once

SYMBOLS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ",
    "nu": "ν", "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ",
    "phi": "ϕ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ",
    "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    "cdot": "·", "times": "×", "div": "÷", "pm": "±", "mp": "∓", "circ": "∘",
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠", "approx": "≈",
    "equiv": "≡", "sim": "∼", "ll": "≪", "gg": "≫", "perp": "⊥", "parallel": "∥",
    "in": "∈", "notin": "∉", "subset": "⊂", "subseteq": "⊆", "cup": "∪", "cap": "∩",
    "forall": "∀", "exists": "∃", "neg": "¬", "land": "∧", "lor": "∨",
    "infty": "∞", "partial": "∂", "nabla": "∇", "sum": "∑", "prod": "∏", "int": "∫",
    "to": "→", "rightarrow": "→", "leftarrow": "←", "leftrightarrow": "↔",
    "Rightarrow": "⇒", "iff": "⇔", "ldots": "…", "cdots": "⋯", "prime": "′",
    # since 0.5.5
    "Upsilon": "Υ", "varpi": "ϖ", "varsigma": "ς",
    "ast": "*", "star": "⋆", "bullet": "∙", "setminus": "\\", "wedge": "∧", "vee": "∨",
    "oplus": "⊕", "ominus": "⊖", "otimes": "⊗", "odot": "⊙", "dagger": "†", "ddagger": "‡",
    "leqslant": "≤", "geqslant": "≥", "cong": "≅", "simeq": "≃", "supset": "⊃", "supseteq": "⊇",
    "ni": "∋", "mid": "∣", "vdash": "⊢", "emptyset": "∅", "varnothing": "∅", "ell": "ℓ",
    "top": "⊤", "bot": "⊥", "lnot": "¬", "nexists": "∄", "therefore": "∴", "because": "∵",
    "coprod": "∐", "bigcup": "⋃", "bigcap": "⋂", "dots": "…", "vdots": "⋮", "ddots": "⋱",
    "gets": "←", "Leftarrow": "⇐", "Leftrightarrow": "⇔", "implies": "⇒", "impliedby": "⇐",
    "mapsto": "↦", "uparrow": "↑", "downarrow": "↓", "longrightarrow": "⟶", "longleftarrow": "⟵",
    "langle": "⟨", "rangle": "⟩", "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉",
    "lbrace": "{", "rbrace": "}", "vert": "|", "Vert": "‖", "lvert": "|", "rvert": "|",
}
# A backslash and one character that isn't a letter: a symbol too. \\, \\:
# and \\; are a blank as wide as a character (" ").
ESCAPES = {"{": "{", "}": "}", "|": "‖", ",": " ", ":": " ", ";": " "}
# \\mathbb{R} and the others the base font has: a symbol ten characters long.
DOUBLE_STRUCK = {"R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ", "C": "ℂ", "P": "ℙ", "E": "𝔼"}
# Other names for commands: \\dfrac and \\tfrac are \\frac (whose parts are
# set smaller, as \\tfrac's are, in every style).
ALIASES = {"dfrac": "frac", "tfrac": "frac", "dbinom": "binom", "tbinom": "binom"}
# Operator names, drawn as their letters: the backslash hides, and the first
# letter stands for it and itself (a symbol two characters long), so a
# script after one goes after its last letter, as in LaTeX's text style.
OPERATORS = ("arccos", "arcsin", "arctan", "arg", "cos", "cosh", "cot", "coth", "csc", "deg", "det", "dim",
             "exp", "gcd", "hom", "inf", "ker", "lg", "lim", "liminf", "limsup", "ln", "log", "max", "min",
             "Pr", "sec", "sin", "sinh", "sup", "tan", "tanh")
# \\left( and \\right): the delimiters each takes. \\left's ( opens a group as
# a brace would, and \\right's backslash closes it; its letters and
# delimiter follow, hidden where the group is laid out.
LEFT = "([|"
RIGHT = ")]|"

# Accents: the command and its code. An accent is drawn over each character
# of its argument (the innermost accent, where they nest).
ACCENTS = {"hat": "h", "bar": "b", "vec": "v", "dot": "d", "ddot": "e", "tilde": "t"}
ACCENT_GAP = 60     # the font's: between a character's top and its accent


def accent_offset(top, s):
    """Where the font puts an accent's center and bottom, from the origin
    of a character at style s whose outline reaches `top` unscaled."""
    return round(WIDTH[0] / 2 * SCALE[s]), round((top + ACCENT_GAP) * SCALE[s])


# One arrow over all of X: an overline raised by its head's half-height,
# ending in a head (arrow_head). \\vec over two or more letters and nothing
# else is one too (wide_vecs), in the relaxed notation as well (relaxed.wide_vec).
WIDE_ARROW = "overrightarrow"
COMMANDS = ("frac", "binom", "sqrt", "overline") + tuple(ACCENTS) + (WIDE_ARROW,)
FRACS = ("frac", "binom")      # two parts, one over the other


def is_frac(n):
    return n.kind in FRACS


def down(s):
    return min(s + 1, 2)


def numerator_shift(s, holds_fraction):
    """How far a fraction at style s raises its numerator's baseline."""
    t = down(s)
    below = fraction_depth(t) if holds_fraction else DEPTH[t]
    return AXIS[s] + RULE[s] // 2 + GAP[s] + below


def denominator_shift(s, holds_fraction):
    """How far it lowers its denominator's."""
    t = down(s)
    above = fraction_height(t) if holds_fraction else HEIGHT[t]
    return above + GAP[s] + RULE[s] // 2 - AXIS[s]


def fraction_depth(s):
    return denominator_shift(s, False) + DEPTH[down(s)]


def fraction_height(s):
    return numerator_shift(s, False) + HEIGHT[down(s)]


def paren_reach(s, kind):
    """How far a binomial's parentheses reach above and below its axis:
    as far as its parts do, where both hold a fraction if kind is 1."""
    t, f = down(s), bool(kind)
    top = numerator_shift(s, f) + (fraction_height(t) if f else HEIGHT[t])
    bottom = denominator_shift(s, f) + (fraction_depth(t) if f else DEPTH[t])
    return max(top - AXIS[s], bottom + AXIS[s])


def root_top(s, kind):
    """Where a square root's overbar starts: kind 0 over plain text, 1 over a
    superscript, 2 over a fraction."""
    return (HEIGHT[s], SUP[s] + HEIGHT[down(s)], fraction_height(s))[kind] + GAP[s]


def delim_reach(s, kind):
    """How far a delimiter of `kind` (1 over a superscript, 2 over a
    fraction, as a root's) reaches above and below the axis, a little past
    what it holds; kind 0 is the character itself."""
    t = down(s)
    top, bottom = ((SUP[s] + HEIGHT[t], DEPTH[s]), (fraction_height(s), fraction_depth(s)))[kind - 1]
    return max(top - AXIS[s], bottom + AXIS[s]) + GAP[s] // 2


def arrow_head(s):
    """A wide arrow's head at style s, a chevron in multiples of the bar's
    thickness t: (reach, half height, stroke, overshoot). Its arms reach 3t
    back from the tip and 2.5t up and down, 1.5t thick across; the tip
    passes the bar's end by 0.6t, where the arms' outer edges cross the
    bar's corners, so the bar ends inside the head."""
    t = RULE[s]
    return 3 * t, 5 * t // 2, 3 * t // 2, 3 * t // 5


def arrow_points(s, x, y):
    """The head's outline (clockwise) for a bar ending at x, centered on y."""
    a, h, w, e = arrow_head(s)
    tip = x + e
    return [(tip, y), (tip - a, y - h), (tip - a - w, y - h), (tip - w, y),
            (tip - a - w, y + h), (tip - a, y + h)]


def arrow_box(s, x, y):
    """The head's box, as ink: ("arrow", x0, x1, y0, y1)."""
    pts = arrow_points(s, x, y)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return ("arrow", min(xs), max(xs), min(ys), max(ys))


def arrow_band(s, kind):
    """A wide arrow's bar: an overline's, raised so that its head's lowest
    point is where the overline would be."""
    c = root_top(s, kind) + arrow_head(s)[1]
    return (c - RULE[s] // 2, c + RULE[s] // 2)


# tokens --------------------------------------------------------------------

def tokenize(line):
    """[(kind, start, end, value)]: kind is "cmd" (value the name), "sym"
    (value the symbol), "{", "}", "^", "_", " ", "char" or "text"."""
    return give_up(lex(line), line)


def lex(line):
    """The tokens before braces are counted."""
    out, i = [], 0
    while i < len(line):
        ch = line[i]
        if ch == "\\":
            j = i + 1
            while j < len(line) and line[j].isascii() and line[j].isalpha():
                j += 1
            name = line[i + 1:j]
            if name == "left" and j < len(line) and line[j] in LEFT:
                out += [("cmd", i, j, "left"), ("{", j, j + 1, line[j])]
                i = j + 1
                continue
            if name == "right" and j < len(line) and line[j] in RIGHT:
                out += [("}", i, i + 1, "\\"), ("rcmd", i + 1, j + 1, line[i + 1:j + 1])]
                i = j + 1
                continue
            if name == "mathbb" and line[j:j + 1] == "{" and line[j + 2:j + 3] == "}" \
                    and line[j + 1:j + 2] in DOUBLE_STRUCK:
                out.append(("sym", i, j + 3, DOUBLE_STRUCK[line[j + 1]]))
                i = j + 3
                continue
            if name in ALIASES:
                out.append(("cmd", i, j, ALIASES[name]))
                i = j
                continue
            if name in COMMANDS:
                out.append(("cmd", i, j, name))
                i = j
                continue
            if name in SYMBOLS:
                out.append(("sym", i, j, SYMBOLS[name]))
                i = j
                continue
            if name in OPERATORS:
                out.append(("sym", i, i + 2, name[0]))
                out += [("char", k, k + 1, line[k]) for k in range(i + 2, j)]
                i = j
                continue
            if not name and j < len(line) and line[j] in ESCAPES:
                out.append(("sym", i, j + 1, ESCAPES[line[j]]))
                i = j + 1
                continue
        kind = ch if ch in "{}^_ " else "char"
        out.append((kind, i, i + 1, ch))
        i += 1
    return wide_vecs(out)


def wide_vecs(toks):
    """\\vec{AB}, over two or more letters and nothing else, becomes a wide
    arrow, as the font reads it: from the characters, before braces are
    counted. (A longer run than MAX_CHARS can't be laid out anyway, and the
    font's rules stop there.)"""
    out = list(toks)
    for i, (kind, start, end, value) in enumerate(toks):
        if kind == "cmd" and value == "vec" and i + 1 < len(toks) and toks[i + 1][0] == "{":
            j = i + 2
            while j < len(toks) and toks[j][0] == "char" and is_letter(toks[j][3]):
                j += 1
            if 2 <= j - i - 2 <= MAX_CHARS and j < len(toks) and toks[j][0] == "}":
                out[i] = (kind, start, end, WIDE_ARROW)
    return out


def is_letter(ch):
    """A letter the font has: an ASCII one, or a Greek one that a symbol
    (SYMBOLS) also gives."""
    return ch.isalpha() and (ch.isascii() or ch in SYMBOLS.values())


def give_up(toks, line):
    """A brace opened while BRACE_LIMIT are open, and everything after it,
    is plain text: kind "text", which, unlike "char", can't be a script's
    argument. So is a closing brace with nothing open."""
    out, depth, dead = [], 0, False
    for kind, start, end, value in toks:
        if not dead and kind == "{":
            if depth == BRACE_LIMIT:
                dead = True
            else:
                depth += 1
        elif not dead and kind == "}":
            if depth == 0:
                kind = "text"
            else:
                depth -= 1
        if dead and kind in ("{", "}", "^", "_", "cmd"):
            if kind == "cmd":
                out += [("text", k, k + 1, line[k]) for k in range(start, end)]
                continue
            kind = "text"
        out.append((kind, start, end, value))
    return out


# parsing -------------------------------------------------------------------

class Node:
    """A construct: kind "frac", "sqrt", "overline", an accent, "group", "sup" or "sub"; `parts`
    are lists of items (a fraction has two, the others one); `start` and
    `end` its first and last token; `ok` whether it is laid out."""

    def __init__(self, kind, start):
        self.kind, self.start, self.end = kind, start, None
        self.parts, self.ok, self.complete = [], True, False
        self.single = False       # a script whose argument is one token, not a group
        self.braces = []          # (opener, closer) of each of its groups
        self.close = None         # \\left's: \\right's backslash (its letters end it)


def parse(toks):
    """Items of the whole line: token indices and Nodes. A construct's
    region runs from its first token to its last; an incomplete one runs to
    the end of the line."""
    pos = 0

    def items(closing):
        nonlocal pos
        out = []
        while pos < len(toks):
            kind = toks[pos][0]
            if kind == "}" and closing:
                return out, True
            node = construct(pos)
            if node is None:
                out.append(pos)
                pos += 1
            else:
                out.append(node)
        return out, False

    def group(kind, start):
        """A brace group at pos; returns the node with parts filled."""
        nonlocal pos
        node = Node(kind, start)
        opener = pos
        pos += 1
        part, closed = items(True)
        node.parts.append(part)
        if closed:
            node.end = pos
            node.braces.append((opener, pos))
            pos += 1
        node.complete = closed
        return node

    def construct(i):
        nonlocal pos
        kind = toks[i][0]
        nxt = toks[i + 1][0] if i + 1 < len(toks) else None
        if kind == "cmd" and nxt == "{":
            node = Node(toks[i][3], i)
            pos = i + 1
            inner = group("group", i + 1)
            node.parts = inner.parts
            node.end = inner.end
            node.braces = inner.braces
            if not inner.complete:
                return node
            if node.kind == "left" and toks[node.end][3] == "\\":
                node.close = node.end          # \\right's letters and delimiter are its own
                node.end += 1
                pos += 1
            if node.kind not in FRACS:
                node.complete = True
                return node
            if pos < len(toks) and toks[pos][0] == "{":
                den = group("group", pos)
                node.parts += den.parts
                node.end = den.end
                node.braces += den.braces
                node.complete = den.complete
            else:
                node.complete = False       # a numerator without a denominator ends here
                node.end = inner.end
                node.broken = True
            return node
        if kind in "^_" and nxt in ("char", "sym", "{"):
            node = Node("sup" if kind == "^" else "sub", i)
            if nxt == "{":
                pos = i + 1
                inner = group("group", i + 1)
                node.parts, node.end, node.complete = inner.parts, inner.end, inner.complete
                node.braces = inner.braces
            else:
                node.single, node.parts, node.end, node.complete = True, [[i + 1]], i + 1, True
                pos = i + 2
            return node
        if kind == "{":
            pos = i
            return group("group", i)
        return None

    out, _ = items(False)
    return out


def validate(items, toks, depth=0, fractions=0, chars=None):
    """Mark which constructs are laid out (see the module docstring);
    `chars` is the limit on a construct outside all others (MAX_CHARS)."""
    chars = MAX_CHARS if chars is None else chars
    for it in items:
        if not isinstance(it, Node):
            continue
        d, f = depth + 1, fractions + is_frac(it)
        has_space = any(toks[t][0] == " " for t in region(it, toks))
        last = toks[it.close if it.close is not None else it.end][2] if it.end is not None else toks[-1][2]
        long = depth == 0 and last - toks[it.start][1] > chars
        # \\left('s ( is closed by \\right, and a brace by a brace
        matched = all((toks[o][3] in LEFT) == (toks[c][3] == "\\") for o, c in it.braces)
        it.ok = it.complete and not has_space and d <= MAX_DEPTH and f <= MAX_FRACTIONS and not long and matched
        for part in it.parts:
            validate(part, toks, d, f, chars)


def region(node, toks):
    end = node.end if node.complete else len(toks) - 1
    if not node.complete and getattr(node, "broken", False):
        end = node.end
    return range(node.start, end + 1)


# layout --------------------------------------------------------------------

def has(items, test):
    for it in items:
        if isinstance(it, Node) and it.ok:
            if test(it) or any(has(p, test) for p in it.parts):
                return True
    return False


class Layout:
    def __init__(self, line):
        self.line = line
        self.toks = tokenize(line)
        self.items = parse(self.toks)
        validate(self.items, self.toks)
        self.ink = []

    def run(self):
        width = self.seq(self.items, 0, 0, 0, top=True)
        return sorted(merge(self.ink)), width

    def glyph(self, tok, s, x, y, acc=None):
        kind, start, end, value = self.toks[tok]
        if kind == " ":
            return WIDTH[0]
        if kind == "sym":
            self.char(value, s, x, y, acc)
            return WIDTH[s]
        # a command (\frac, \sqrt) is drawn letter by letter
        for k, ch in enumerate(self.line[start:end]):
            self.char(ch, s, x + k * WIDTH[s], y, acc)
        return (end - start) * WIDTH[s]

    def char(self, ch, s, x, y, acc):
        if ch == " ":                # \\, draws nothing
            return
        self.ink.append(("glyph", ch, s, x, y))
        if acc:
            self.ink.append(("accent", acc, s, x, y))

    def source(self, node, s, x, y, acc=None):
        """A construct that isn't laid out: its characters as text."""
        w = 0
        for t in region(node, self.toks):
            w += self.glyph(t, s, x + w, y, acc)
        return w

    def seq(self, items, s, x, y, top=False, acc=None):
        """Lay out items from (x, y) at style s; returns the width. acc: the
        accent each character gets."""
        w, i = 0, 0
        while i < len(items):
            it = items[i]
            if not isinstance(it, Node):
                w += self.glyph(it, s, x + w, y, acc)
            elif not it.ok:
                w += self.source(it, s, x + w, y, acc)
            elif it.kind in ("sup", "sub"):
                nxt = items[i + 1] if i + 1 < len(items) else None
                pair = isinstance(nxt, Node) and nxt.ok and nxt.kind in ("sup", "sub") \
                    and nxt.kind != it.kind and nxt.start == it.end + 1
                if pair:
                    sub, sup = (it, nxt) if it.kind == "sub" else (nxt, it)
                    a = self.seq(sub.parts[0], down(s), x + w, y - SUB_STACKED[s], acc=acc)
                    b = self.seq(sup.parts[0], down(s), x + w, y + SUP[s], acc=acc)
                    w += max(a, b)
                    i += 2
                    continue
                shift = SUP[s] if it.kind == "sup" else -SUB[s]
                w += self.seq(it.parts[0], down(s), x + w, y + shift, acc=acc)
            elif it.kind == "group":
                w += self.seq(it.parts[0], s, x + w, y, acc=acc)
            elif it.kind in ACCENTS:
                w += self.seq(it.parts[0], s, x + w, y, acc=ACCENTS[it.kind])
            elif it.kind == "left":
                kind = self.height(it.parts[0])
                inner = self.seq(it.parts[0], s, x + w + WIDTH[s], y, acc=acc)
                self.delim(self.toks[it.start + 1][3], s, kind, x + w, y)
                self.delim(self.toks[it.end][3][-1], s, kind, x + w + WIDTH[s] + inner, y)
                w += 2 * WIDTH[s] + inner
            elif it.kind in ("sqrt", "overline", WIDE_ARROW):
                kind = self.height(it.parts[0])
                sign = WIDTH[s] if it.kind == "sqrt" else 0     # an overline has no sign
                inner = self.seq(it.parts[0], s, x + w + sign, y, acc=acc)
                if sign:
                    self.ink.append(("radical", s, kind, x + w, y))
                if it.kind == WIDE_ARROW:
                    y0, y1 = arrow_band(s, kind)
                    self.ink.append(("rule", x + w, x + w + inner, y + y0, y + y1))
                    self.ink.append(arrow_box(s, x + w + inner, y + (y0 + y1) // 2))
                else:
                    top_ = y + root_top(s, kind)
                    self.ink.append(("rule", x + w + sign, x + w + sign + inner, top_, top_ + RULE[s]))
                w += sign + inner
            elif it.kind in FRACS:
                t = down(s)
                num, den = it.parts
                wn = self.measure(num, t)
                wd = self.measure(den, t)
                m = max(wn, wd)
                fn, fd = has(num, is_frac), has(den, is_frac)
                up = numerator_shift(s, fn)
                dn = denominator_shift(s, fd)
                p = PAREN[s] if it.kind == "binom" else 0      # the parenthesis on each side
                self.seq(num, t, x + w + MARGIN + p + (m - wn) // 2, y + up, acc=acc)
                self.seq(den, t, x + w + MARGIN + p + (m - wd) // 2, y - dn, acc=acc)
                if p:
                    kind = int(fn or fd)
                    self.ink.append(("paren", "L", s, kind, x + w + MARGIN // 2, y))
                    self.ink.append(("paren", "R", s, kind, x + w + 3 * MARGIN // 2 + p + m, y))
                else:
                    bar = y + AXIS[s]
                    self.ink.append(("rule", x + w + MARGIN // 2, x + w + m + 3 * MARGIN // 2,
                                     bar - RULE[s] // 2, bar + RULE[s] // 2))
                w += m + 2 * MARGIN + 2 * p
            i += 1
        return w

    def height(self, items):
        """A root's or delimiters' kind: 2 over a fraction (or a wide
        arrow, whose head reaches as high as a fraction would), 1 over a
        superscript, else 0."""
        return 2 if has(items, lambda n: is_frac(n) or n.kind == WIDE_ARROW) else \
            1 if has(items, lambda n: n.kind == "sup") else 0

    def delim(self, ch, s, kind, x, y):
        self.ink.append(("delim", ch, s, kind, x, y) if kind else ("glyph", ch, s, x, y))

    def measure(self, items, s):
        saved = self.ink
        self.ink = []
        w = self.seq(items, s, 0, 0)
        self.ink = saved
        return w


def merge(ink):
    """Rules at the same height that touch or overlap, as one."""
    rules = sorted((r for r in ink if r[0] == "rule"), key=lambda r: (r[3], r[4], r[1]))
    out = [r for r in ink if r[0] != "rule"]
    cur = None
    for r in rules:
        if r[2] <= r[1]:
            continue
        if cur and cur[3:] == r[3:] and r[1] <= cur[2]:
            cur = cur[:2] + (max(cur[2], r[2]),) + cur[3:]
        else:
            if cur:
                out.append(cur)
            cur = r
    if cur:
        out.append(cur)
    return out


def layout(line):
    return Layout(line).run()


if __name__ == "__main__":
    import sys
    for line in sys.argv[1:]:
        ink, w = layout(line)
        print(line, "width", w)
        for r in ink:
            print("  ", r)

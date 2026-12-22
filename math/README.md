# Fontlex Math: formulas typeset by a font

A font that typesets a little LaTeX as you type it, in any text box:
fractions, binomial coefficients, square roots, superscripts and
subscripts, delimiters that grow, Greek letters, symbols and operator
names. The text engine that lays out the letters does the layout. The
characters stay exactly as typed, so copying them gives back the LaTeX, and
with the font's `calt` feature off you see them all. `math/demo.html` is a
page with the font in a text box.

A second font, Fontlex Relaxed Math, reads math the way people type it in
plain text, `(a+b)/(c+d)` or `x^2`, and leaves ordinary text alone: see
[the relaxed notation](#the-relaxed-notation) below, and
`math/relaxed.html`.

- `\frac{a}{b}`, with the numerator and denominator centered over a bar
  (`\dfrac` and `\tfrac` are the same).
- `\binom{n}{k}`, n over k with no bar, between parentheses as tall as the
  parts reach (taller when either part holds a fraction); `\dbinom` and
  `\tbinom` are the same.
- `\sqrt{x}`, with a sign as tall as its contents need (one height for
  text, one over superscripts, one over fractions) and an overbar.
- `\overline{z}`, a bar over its contents at the height a root's overbar
  would have.
- `\overrightarrow{AB}`, one arrow over its contents: an overline ending in
  a head, raised so the head clears them.
- Accents: `\hat{x}`, `\bar{x}`, `\vec{v}`, `\dot{x}`, `\ddot{x}` and
  `\tilde{n}`, each placed over its character by the character's own
  height. An accent goes on every character of what it covers: `\hat{xy}`
  is x̂ŷ, not one wide hat. Where accents nest, the inner one wins. The
  exception is `\vec` over two or more letters and nothing else, one arrow
  over them all, as `\overrightarrow`: `\vec{AB}`.
- `x^2`, `x_1` and `x^{n+1}`, and both scripts at once, stacked over each
  other (`x_1^2` or `x^2_1`).
- `\left(` … `\right)`, delimiters as tall as what they hold, with the
  heights a root's sign has: the character itself around text, taller
  around a superscript, as tall as a fraction around one. `(`, `[` and
  `|` open, `)`, `]` and `|` close, in any pair: `\left[0,1\right)`.
- Braces as groups: `{a+b}^2`.
- `\alpha` … `\Omega`, operators, relations, arrows and delimiters such
  as `\pm`, `\le`, `\to`, `\infty`, `\sum`, `\oplus`, `\subseteq`,
  `\mapsto`, `\langle`, `\lfloor` and `\{` (`\}`, `\|`), and
  `\mathbb{R}` (N, Z, Q, C, P, E): the list is `SYMBOLS` in `layout.py`.
  `\,`, `\:` and `\;` are a blank as wide as a character: `\int f\,dx`.
- Operator names, `\sin`, `\cos`, `\log`, `\ln`, `\exp`, `\lim`,
  `\max`, `\det` and the rest of `OPERATORS` in `layout.py`, drawn as their
  letters. A script goes after the last one, as in LaTeX's inline style:
  `\lim_{x\to0}`, `\sin^2x`. So do big operators' limits, `\sum_{i=1}^{n}`,
  as LaTeX sets them inline (see the limits below).

Constructs nest 3 deep, with at most 2 fractions (or binomials) inside one
another and at most 30 characters in a construct that isn't inside
another: the quadratic formula's `\frac{-b\pm\sqrt{b^2-4ac}}{2a}` is 30.
`\left(` … `\right)` counts as a construct, up to `\right`'s backslash:
`\left(\frac{a}{b}\right)` is 18 and `\sqrt{\left(\frac{a}{b}\right)}` 31.
Text inside a fraction or a script is set smaller, in three sizes.
Anything incomplete (`\frac{a}{`), or past those limits, stays as its
characters until it isn't, so a formula appears as you finish typing it.
A space inside a construct also leaves it as characters: WebKit gives
every glyph of a space character a space's width, which would break the
layout. Spaces between formulas are fine. In LaTeX a space ends a command
name, as in `\sin x` or `2\pi r`; inside a construct, write `\sin\,x`
(a blank, above) or `\sin(x)` instead. Each line is read on its own.

## Results

Each line is shaped with the font. What it draws is read back from the
glyphs (characters by name and size, rules from their outlines) and
compared with `layout.py`, a separate Python model of the layout, to the
font unit.

| Lines | Count | HarfBuzz 14.6.0 | Core Text (macOS 27) |
|---|---:|---:|---:|
| Edge cases (`samples.EDGES`: incomplete and broken input, the limits) | 268 | 100% | 100% |
| Random formulas, some mistyped | 20,000 | 100% | 100% |

The passes themselves, run in Python by `program.py`, match the model on
the same lines.

In browsers I checked by screenshot. A page draws each line as text in the
font and, in the same place, as the font's outlines placed where HarfBuzz
places them. Two screenshots, one with each, are compared pixel by pixel
with 2 px of tolerance at 100 px per em, where the layout's smallest step
(30 units) is 3 px. `browsers.py` also checks that the browser lays each
line out as wide as HarfBuzz's advances: whatever follows on the line goes
by that width. Results on its 563 lines:

- **Chromium 139 and Firefox 160, on Linux and on Windows** (CI's Browsers
  workflow), **Chrome 158, and Chrome 159 and Firefox 162 and 163** (the
  Canary workflow, December 2026): 561 of 563. The other two, `\vec{αβ}`
  and `\vec{ΥϖB}`, mix Greek and Latin letters inside a construct, which
  these browsers shape as two runs.
- **Chrome 161** (beta in December 2026, on Linux and Windows; Chrome 160
  has the same HarfBuzz): 561 too. That HarfBuzz stops applying lookups
  once a line has used up a budget of work (Relaxed Math, below), which 3
  lines did before the font's rules were in order of use (Compiling,
  below): `\frac{1}{\vec{AB}}`, `\frac{\vec{AB}}{\vec{CD}}` and
  `\frac{1}{\left(x\right)^2}`. Now no line takes more than half of it.
- **WebKit (macOS 27):** Playwright's build of WebKit 27.2 draws 562 of 563
  the same, Greek letters included. The other is an empty
  `\overrightarrow{}`, an arrowhead that takes no room, which WebKit
  doesn't draw. Safari's WebKit drew the 439 lines checked before 0.5.5 as
  Playwright's did; it wasn't rechecked. With the lines placed otherwise,
  Safari's WebKit once left unpainted the end of a line with a space inside
  and the tops of `\binom{\binom{a}{b}}{c}`'s outer parentheses. With
  `word-break: keep-all` every line is as wide as drawn but 18 with a space
  inside and the 2 that mix Greek and Latin letters; without it, 203 of the
  439 weren't (see the limits below).
- **Chrome 155:** the same on the 340 lines checked before `\overline`, the
  accents and `\binom`.

Typing a formula into a text box key by key ends with the same pixels as
setting the text at once, in all of these browsers (WebKit: Playwright's).

The font has 40,944 glyphs, 1,669 substitution lookups (1,344 of them
nested lookups shared by every pass, in 3,333 subtables) and 426
positioning lookups. It is 11.6 MB as TrueType and 1.41 MB as WOFF2. Most
glyphs hold a value on a track for a while, and a glyph id goes on to
another use once no token can hold its value (`Font.recycle`): a later
value, a two-step pass's go-between (below), or, at the end, a glyph
drawn as a mark with no advance, such as a character in a fraction
(`Font.reuse`). Every glyph is a mark through all of it, so no lookup can
tell one use from another. Without that the font had 64,916 glyphs with
constructs of 24 characters, 600 short of OpenType's 65,535; with it,
39,939, and the room went to 30. Accents had taken a glyph for each
character, size and accent, 5,070 of them. As 30 marks of their own,
placed by positioning, they leave the font 6,428 glyphs smaller (it had
45,763), its WOFF2 4% smaller and its shaping 3% faster. Shaping takes
about 0.016 ms per character in HarfBuzz (0.75 ms for a line of 47) and
0.026 ms in Core Text; before the rules were in order of use (Compiling,
below), 0.24 and 0.33 ms. A freed glyph already in 700 nested lookups isn't
reused (`Font.unused`): the glyph freed last is the first reused, so one
glyph was in all 2,000 of them, and the reverse chaining lookups had 1 KB
to spare before they would go inside extension lookups, which DirectWrite
ignores them inside (see the relaxed notation below). That gave them 11 KB,
and made the font 0.4% smaller as WOFF2 and 2% faster to shape.

Since then the font has taken more LaTeX, measured an addition at a time
(each against the build before it; the last column is how far the
reverse chaining lookups could grow before saving would put them inside
extension lookups, by a model of HarfBuzz's packer):

| Addition | Glyphs | Substitution lookups | WOFF2 | Spare for reverse chaining |
|---|---:|---:|---:|---:|
| 0.5.4 | 39,359 | 1,757 | 1,281,132 | 11.7 KB |
| 61 symbols, `\{` `\}` `\|`, 32 operator names | +895 | +100 | +20,644 (+1.6%) | 8.1 KB |
| `\left(` … `\right)` | +546 | +14 | +78,872 (+6.1%) | 6.8 KB |
| `\mathbb`, `\dfrac` and the like, `\,` | +144 | +22 | −1,800 | 6.3 KB |
| The commands' substitutions in the shared pool | 0 | −240 | −12,760 | 10.1 KB |
| Rules in order of use | 0 | +16 | +42,536 (+3.1%) | 8.5 KB |

A character costs about five subtables, as every chaining rule that can
see it holds it in a class definition, and a lookup for each symbol's
backslash; those now go into the nested lookups shared by every pass
(on 0.5.4's font alone that saves 104 lookups and 1.7 KB of the reverse
chaining lookups' room). The delimiters cost their size in rules, not
passes: they are told apart from a root's tokens in the passes a root's
go through. Shaping in HarfBuzz, each line shaped in turn with this font
and 0.5.4's on a busy machine, takes 6% longer on 0.5.4's test lines, and
3% less on this version's, where a new command is one token or a few
that 0.5.4 read as a character each; the delimiters alone took 4% longer.

## How it works

`layout.py` is the reference: it lexes a line, parses it, decides which
constructs are complete and within the limits, and lays them out. The font
does the same with substitutions and positioning:

1. **Tracks.** Every character's glyph is followed by four empty marks,
   tracks S, A, B and C. A pass reads and rewrites one track and sees, through
   mark filtering sets, only that track's glyphs. Commands are recognized
   first: `\frac` and `\sqrt` get their own glyphs, and a symbol's
   backslash becomes the symbol (its letters are hidden). An operator
   name's backslash hides and its first letter stands for both. `\left(`'s
   parenthesis opens a group as a brace does and `\right`'s backslash
   closes one, so the passes below see delimiters as braces: the group
   is measured as a root's is, and learns its height as a root's sign
   does, with no passes of its own.
2. **Passes.** `program.py` holds 245 passes as Python functions, with a
   simulator that runs them on a line. They:
   - count brace depth, and decide what each brace opens (a numerator,
     denominator, root, script or group);
   - check for spaces, fractions in fractions, and length;
   - decide, a level at a time from the inside, which constructs are laid
     out (right to left, since a construct is valid only once its end is
     seen);
   - give every character its role, size and height;
   - add up widths, innermost level first. Numerators, denominators, roots
     and stacked scripts are counted in two base-16 digits: one pass adds
     the low digits and leaves each glyph its carry, the next adds the high
     digits. A pass's rules then grow with a digit's states, not a whole
     width's;
   - carry each fraction's difference of widths back to its start (right to
     left, in two digits as well), and turn every glyph into what it
     finally draws.
3. **Glyphs.** Outside fractions, text keeps its advance and is raised or
   lowered. Inside a fraction nothing advances: every glyph is a mark,
   attached to the one before it by a mark-to-mark chain. Movers between
   them (empty marks a fixed distance from the link before) carry the chain
   to the numerator, back over the bar, and down to the denominator. Bars
   and overbars are pieces hung off the chain, in two lengths per rule. An
   accent is a mark of its own, one for each accent and size: in a fraction
   it hangs off its character, and outside one it is placed from where the
   pen is past the character, raised as high as the character reaches.
   `assemble.py` says what each token's glyphs are and emulates GPOS
   placing them, so the simulator checks the whole layout before any font
   is built.
4. **Compiling.** `mathfont.py` turns the passes into lookups:
   - transducers through `markdown/passes.py`;
   - per-token passes as class-based chaining contexts (format 2);
   - context passes as reverse chaining.

   It keeps the values each kind of token's glyphs can hold, grouped by
   their S track, and compiles rules only for those.

   Last, `ruleorder.py` puts the rules that lines use most first. A shaper
   tries a glyph's rules in order, and for each it walks to the glyph
   before, over every track between them; a transducer has a rule for each
   state, up to hundreds. HarfBuzz tried 106 rules that didn't match for
   each that did (Relaxed Math: 64), more than half of its work. So the
   compiler runs the lookups, in Python, on a few thousand lines
   (`samples.typical`), counts the steps to each rule, and orders the rules
   by them. Only rules of which at most one can match change places, and a
   context that no rule names, which went past all of them to the default,
   gets a rule of its own, so the font draws the same. Now 1 try fails for
   each that matches, and shaping is 15 times faster in HarfBuzz and 13 in
   Core Text (Relaxed Math: 9 and 7), for 16 more lookups and a WOFF2 3%
   larger (21 and 5.5%). `tests/test_ruleorder.py` checks it on random
   lookups, in HarfBuzz.

The main constraint is OpenType's lookup list. It addresses lookups with
16-bit offsets, so a font holds only a few thousand lookups, or about
6,500 subtables. The first compiler emitted reverse chaining rules (one per
subtable) and needed 178,000. Three changes brought it under:

- class-based rules;
- one pool of nested lookups, shared by all passes;
- a two-step substitution for any glyph that one pass could send to more
  than 32 different glyphs.

A step's count, not a pass's, is what costs lookups. The finals read only
what each glyph needs of the tracks (`assemble.slot_key`, `assemble.need`),
which keeps their rules few.

## Building and checking

    python math/verify.py --simulate --n 20000        # the passes, in Python
    python math/mathfont.py build/Fontlex-Math.ttf    # a few minutes
    python math/verify.py build/Fontlex-Math.ttf --shaper harfbuzz --shaper coretext --n 20000
    python math/build_page.py --font build/Fontlex-Math.ttf --out math/demo.html

`./check.sh math` runs these, and the same for the relaxed notation (each
with `--relaxed`). The build sets `PYTHONHASHSEED=0` for itself, so the same
sources give the same font.

For a release, `python math/package_demo.py VERSION` packs the Relaxed Math
demo (the page, the font, a stylesheet, licenses and a README) into
`build/fontlex-relaxed-math-demo-VERSION.zip`, from the committed page and
font only. `demo/record_relaxed.mjs` records the page being typed into, for
the top-level README and the demos page (it needs playwright-core, a
Chromium and ffmpeg).

`browsers.py` checks either font in browsers by screenshot, and CI's
Browsers workflow runs it in Chromium and Firefox on Linux and Windows:

    python math/browsers.py pages /tmp/m --relaxed        # pages of lines, text and outlines
    node math/browsers.mjs /tmp/m chromium                # or firefox, webkit: screenshots
    SLICE=4000 node math/browsers.mjs /tmp/m chromium     # Chrome 158: wide pages in slices
    python math/browsers.py compare /tmp/m chromium

Browsers pins Chromium 139 and Firefox 160, so CI's Canary workflow runs
the same checks every Wednesday in the newest Chrome and Firefox, stable
and beta, on Linux and Windows (Chrome's headless shell, in slices), and
the extension's test in both: a new browser's shaping should show up
there before users meet it, as Chrome 158's and Firefox 158's did only
in a local check, and as Chrome 160's did in its first run (below).
`compare --summary` lists in the job summary every line that differs and
whether it is a known difference: a line that mixes Greek and Latin
letters, or one at HarfBuzz's width with a pixel or two off where two
outlines nearly touch and the browser's antialiasing fills the gap the
outlines leave white (one Relaxed Math line, in Chrome 158 and 159 on
Linux). A job fails only on others.

## Known limits

- The limits above. More depth, more fractions or longer constructs mean
  more passes and more glyphs. 30 characters took 5,800 glyphs more than
  24 did, 36 took 12,200 and 40 took 15,200, with a TrueType file twice
  the size; at 32, neither HarfBuzz's nor fontTools' table packer could
  lay out the substitution table. A third fraction inside two would
  hardly fit anyway: `\frac{\frac{\frac{a}{b}}{c}}{d}` is 31 characters.
- Big operators take their limits beside them: `\sum_{i=1}^{n}` is ∑
  with i=1 and n stacked to its right, as LaTeX sets it inline, in a line
  of text. Under and over the operator, as in a LaTeX display, the
  operator and the limit below would have to learn the widest of the
  three before they are placed: passes from right to left, as a
  fraction's pads are, a reverse chaining lookup each at each depth, which
  the 8.5 KB the font has left outside extension lookups (DirectWrite,
  below) would hardly hold. `\sum_i^n`, with no braces, has no groups for
  them to work on, either. Nor are big operators drawn larger.
- Delimiters and a root's sign have three heights, so around a fraction
  that holds another they are as tall as around one fraction, and the
  inner fraction's numerator reaches past them. `\left.` (no delimiter),
  `\left\{` and `\left\langle` aren't laid out.
- In a fraction, the caret stays at the fraction's start while its glyphs
  are drawn where they belong, since they take no room of their own.
  Selecting part of a fraction highlights nothing visible.
- Chrome keeps the old shaping of text before an edit. A keystroke that
  completes a construct changes glyphs before the caret. With this font
  Chrome reshaped them in my test, but with a simpler test font it didn't,
  so the demo page makes it lay the box out again on every input by
  switching `font-kerning`.
- Chrome shapes canvas text (`fillText`, `measureText`) word by word, so on
  a canvas a construct can't span a space. Text boxes and other page text
  are shaped whole.
- WebKit draws a line shaped whole, but measures it in pieces, split where
  it could break the line, as between `}` and `{`. Each piece shaped alone
  is another formula, so the line is laid out at another width than it is
  drawn: `\frac{a}{b}` as 9 characters wide. Whatever follows on the line
  goes by that width, and ink past it can go unpainted. The caret doesn't:
  WebKit draws it where the text ends. Set `word-break: keep-all`, as the
  demo pages and the demo zip's stylesheet do, and WebKit measures whole
  words. A space still splits a line, so where the font reads across one,
  as in `\frac{a }{b}`, the width is off.
- Native Windows apps shape text with DirectWrite, which ignores reverse
  chaining lookups inside extension lookups. The font's right-to-left
  passes are reverse chaining lookups, kept out of extension lookups, and
  566 of the 568 lines checked come out as in HarfBuzz; the other two mix
  Greek and Latin letters inside a construct, as in Chrome
  ([engines/README.md](../engines/README.md)).

## The relaxed notation

Fontlex Relaxed Math typesets what plain-text math looks like:

- fractions: `1/2`, `x/2`, `2a/3`, `(a+b)/(c+d)`, `f(x)/2`, `sin(x)/x`,
  `1/(1+1/x)`;
- scripts: `x^2`, `x^(n+1)`, `x^-1`, `x_1`, `H_2O`, and stacked, `x_i^2`;
- roots: `sqrt(x^2+1)`;
- accents, over letters: `hat(x)`, `bar(z)`, `vec(v)`, `dot(x)`,
  `ddot(x)`, `tilde(f)`; `vec` over two or more letters is one arrow over
  them all, `vec(AB)`;
- `<=` `>=` `!=` `->` `=>` `+-` as ≤ ≥ ≠ → ⇒ ±.

Parentheses around all of a fraction's part, a script's argument or a
root's contents go; with a script after them they stay, as in
`(a+b)^2/c`. Limits, sizes and layout are Fontlex Math's.

What matters as much is what it leaves alone. A font like this runs on
every line of every text box it is used in, and slashes, carets and
underscores are common in prose and code. The rules, in `relaxed.py`:

- A fraction's part is a number (`12`, `3.5`), a number and one letter
  (`2a`), one letter, a group in parentheses, a call (`f(x)`, `sin(x)`), a
  root or an accent, each with its scripts. A longer word is never one:
  `and/or`, `km/h`, `page/2` stay text.
- Two lone letters make a fraction only next to an operator with an
  operand past it (`a+b/c`, `x = a/b`), so `w/o`, `n/a`, `I/O-conversion`
  and `C/C++` stay text.
- A fraction's neighbors are spaces, operators, punctuation or nothing:
  slashes in a row (`a/b/c`, `10/23/2026`, `//`) make no fraction. Nor does
  any slash in a run of characters without a space where some slash touches
  a longer word (`tr/a-z/A-Z/`, `s/x/y/g`).
- An accent's parentheses hold letters and nothing else: `dot(a,b)`,
  `hat()` and `vec(x+1)` stay text. Its name, like `sqrt`, counts only
  after no letter, digit, point or underscore: `np.dot(x)` stays text.
- No script touches another underscore, and a number takes no subscript:
  `T_U_INT`, `1_000_000`, `1.09_01` stay text.
- A number has at most one point, so an IP address is no fraction.

`prose.py` reads text the way the font would and lists what it would
typeset. Over this project's READMEs and every macOS man page (461,327
lines, rendered with `mandoc`), 311 lines get a construct. About half are
real math (`2^63 - 1`, `1/9 the page length`, `-1/2`); the rest are mostly
numbers over numbers (`7/8 bit`, `27/811 test scripts`, a date like
`6/14`), which can't be told from `1/2`, and some code (`^G` for a control
character, `A-Z_a-z` in a regular expression). Accents came later; over the
same pages rendered again (547,908 lines, as macOS now has more), they
typeset five more lines, none of them math: `bar(baz)` four times in a Perl
example and `bar(i)` in a sentence about C.

### How it works

`front.py` has 124 passes that read a line as `relaxed.py` does and leave
it as the tokens of the LaTeX that lays out the same: `(a+b)/(c+d)` becomes
`\frac{a+b}{c+d}`, with the parentheses as the braces. What the line
doesn't have, the `\frac` and the braces around `1` and `2` in `1/2`, is
inserted, by a multiple substitution, as tokens whose glyphs draw nothing
and count no characters. The slash stays between the fraction's parts, as a
token that hides. Then program.py's passes (`program(relaxed=True)`) lay
the line out as they do LaTeX.

The front end works a parenthesis level at a time, outermost first, as
the passes after it work a brace level at a time:

- paren depth, which parentheses match, and words with their kinds;
- the poisoned runs;
- then, per level: each script's argument (right to left), the scripts
  (left to right), where elements end, each slash's left and right side,
  the verdict, and the parts' ends.

Two things kept it within the font's limits. Values that no token can hold
any more give their glyphs to new ones (`Font.recycle`). Each pass reads a
small view of a token on a scratch track, and a level's results go to a
track of their own, not into S, where every combination of them would have
been a value. A brace opened past `BRACE_LIMIT`, which deep relaxed formulas
reach without as many parentheses, is text with its closer, instead of
ending the line's structure as in LaTeX: nothing that deep is laid out
anyway.

| Lines | Count | HarfBuzz 14.6.0 | Core Text (macOS 27) |
|---|---:|---:|---:|
| Edge cases (`samples.RELAXED_EDGES`: incomplete input, prose, the limits) | 92 | 100% | 100% |
| Random formulas and words, some mistyped | 20,000 | 100% | 100% |

The passes, run in Python, match `relaxed.py` on 100,000 more random lines.
By screenshot, as for Fontlex Math:

- **Chrome 155:** 348 of 349 lines the same (before accents). The
  exception is a line that mixes Greek and Latin letters inside a construct
  (see below).
- **WebKit (macOS 27):** Playwright's build of WebKit 27.2 draws 389 of
  393 the same, Greek letters included, and 4 lines (3 of them nested
  fractions) 1 pixel apart. Safari's WebKit drew all 388 lines of the
  font with constructs of 24 characters the same. With `word-break:
  keep-all`, every line is as wide as drawn but 25 with Greek letters and
  3 with a space inside; without it, 78 of 388 weren't, and Safari's
  WebKit left the ends of 2 long lines unpainted. Typing key by key ends
  as setting the text at once does.
- **Chromium 139 and Firefox 160, on Linux and on Windows, and Chrome 159
  and Firefox 162 and 163** (the Canary workflow, December 2026): 368 of
  393 (Chrome 159 on Linux one more a pixel apart, antialiasing). The other
  25 mix Greek and Latin letters inside a construct. Typing key by key
  ends as setting the text at once does.
- **Chrome 161** (beta in December 2026, on Linux and Windows; Chrome 160
  has the same HarfBuzz): 368 of 393 too, one of them a pixel or two apart
  on Linux. That HarfBuzz, a snapshot between 15.1.0 and 15.2.0, charges
  each lookup pass and each glyph a context skips over to the buffer's
  budget of operations (4,096 per character, at least 65,536), and stops
  applying lookups once it is spent. Before the font's rules were in order
  of use (`ruleorder.py`, above), 31 more lines spent it and stayed text
  or half laid out, `x=(-b+-sqrt(b^2-4ac))/(2a)`, `sqrt(sqrt(sqrt(x)))`
  and `vec(AB)/vec(CD)` among them: 58% of the work was trying rules that
  didn't match. Now the lines spend 24% of it in the middle and 71% at
  most, and none of 5,526 more random lines runs out. Deeper nesting still
  can: of 490 formulas nested up to 5 deep at random, 2 run out,
  `(1/(1/(2)))/((y^2)/(x+1))` for one, and 233 did. HarfBuzz 15.2.0 gives
  65,536 per character, at least 524,288, and charges a skipped glyph 1/32
  ([harfbuzz/harfbuzz#6664](https://github.com/harfbuzz/harfbuzz/pull/6664)).
- **Chrome 158 and Firefox 158:** their HarfBuzz (14.5) mixes up glyph ids
  32,768 apart in a coverage cache, fixed in 14.6.0, and 0.5.0's font drew
  32 and 36 more lines wrong there (1,565 of 5,087 `verify.py` lines in
  Chrome 158's HarfBuzz). The glyphs are now ordered around it
  ([theory/README.md](../theory/README.md)): Chrome 158 draws 367 of 393
  the same, one more 1 pixel apart and 25 mixing Greek and Latin, as
  Chromium 139 (with constructs of 24 characters, 361 of 388, and 26
  mixing them). No two of the font's glyph ids 32,768 apart can be mixed
  up there; in Chrome 158's HarfBuzz, every `verify.py` line of 0.5.1's
  font was right. Firefox 158 wasn't rechecked; CI checks Firefox 160.

The font has 53,187 glyphs, 1,432 substitution lookups (881 of them nested,
844 of those shared by every pass, in 2,752 subtables) and 409 positioning
lookups. It is 14.0 MB as TrueType and 1.86 MB as WOFF2. With constructs of
24 characters it had 47,046 glyphs (61,886 before its drawn marks and
two-step passes reused glyph ids, and 50,400 before its accents were marks
of their own, as Fontlex Math's are), 2,217 substitution lookups and 345
positioning ones, 11.1 MB and 1.56 MB. Its right-to-left passes run on the
few kinds of value each tells apart (`keyed_rtl` in `mathfont.py`), so
their reverse chaining lookups come to 40 KB, not 386 KB, and stay out of
extension lookups, which DirectWrite ignores them inside. They fit only
beside few other lookups and subtables: HarfBuzz's packer counts 8 bytes
for each subtable inside an extension lookup, and each lookup's own table,
and keeps lookups out of them only while that and theirs come to under 64
KB. At 24 characters that left under 2 KB. At 30 it put 7 of the 51 into
extension lookups, as the nested ones had grown to 2,034 of 2,601: the
glyph freed last is the first a new value takes, so one glyph was reused in
nearly every pass, mapped in every nested lookup, each time to another
glyph, and each new mapping of it took a new lookup. A freed glyph that is
in 550 nested lookups already now goes unused (`Font.unused`), which leaves
844, as many as B's blank is mapped in (every pass deriving B maps it to
that pass's values), and left 5 KB to spare (11 KB now). Shaping takes
about 0.045 ms per character in HarfBuzz and 0.072 ms in Core Text; before
the rules were in order of use, 0.39 and 0.51 ms.

### Its limits

- Fontlex Math's limits, and its caret and selection behavior: at most
  30 characters in a construct that isn't inside another. The notation
  says the same in fewer (the quadratic formula's
  `(-b+-sqrt(b^2-4ac))/(2a)` is 24), so it had 24 until its reverse
  chaining lookups fit outside extension ones at 30 (above).
- A space inside a construct leaves it as its characters: `(a + b)/2`
  stays text, `(a+b)/2` doesn't.
- In Chrome 160 and 161, a few deeply nested formulas run out of their
  HarfBuzz's budget and stay text or half laid out (above).
- `a/b` on its own stays text (as `w/o` does); `(a)/(b)` or `x = a/b`
  doesn't.
- Chrome and Firefox shape runs of Greek and Latin letters apart, and a
  construct can't span two runs, so `e^(iπ)` stays text there. HarfBuzz on
  its own and WebKit lay it out.
- A part is a whole word, so `2/3x` is 2 over 3x, and `x^2y` is x² y.
- An accent goes over letters only, each its own, as in Fontlex Math:
  `hat(xy)` is x̂ŷ. The exception is `vec` over two or more letters, one
  arrow over them all, as LaTeX's `\overrightarrow`. For an accented
  letter with a script, write `hat(x)_1`; `hat(x_1)` stays text.
- Native Windows apps (DirectWrite) lay out 375 of the 392 lines checked.
  The others mix Greek and Latin letters inside a construct, as in Chrome
  ([engines/README.md](../engines/README.md)).

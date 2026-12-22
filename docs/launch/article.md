> **Draft notes, not for posting as is.** Claude wrote this from the
> repository's docs. Hacker News asks for no generated text in posts and no
> generated or AI-edited text in comments, so rewrite it in your own words
> before it goes there. [README.md](README.md) lists the claims to check
> first.

# How a font can typeset math as you type

*Fontlex compiles a lexer, CommonMark's inline rules and a math layout
model into OpenType fonts, and checks every glyph against an independent
reference model.*

<a href="https://fmindstormer.github.io/fontlex/relaxed-math.html#try"><img src="../images/relaxed-math-demo.gif" width="468" alt="Typing (a+b)/(c+d), x^2 and sqrt(x^2+1) into a plain text box: each becomes a fraction, a superscript and a square root as it is completed. Turning the font's rules off shows the characters exactly as typed; turning them on typesets them again."></a>

Type `(a+b)/(c+d)` into an ordinary text box set in Fontlex Relaxed Math,
and the font draws a fraction. `x^2` gets a superscript and `sqrt(x^2+1)` a
square root, while `and/or`, `w/o` and dates stay text. No script reads the
text, and the characters never change: copy the fraction and you paste
`(a+b)/(c+d)`. The recording is the
[live demo](https://fmindstormer.github.io/fontlex/relaxed-math.html#try)
in Chrome.

Relaxed Math is one of twelve fonts the Fontlex compilers build. Others
render GitHub Flavored Markdown with the markup hidden, typeset a subset of
LaTeX, or highlight Python and JavaScript with a lexer compiled from a YAML
spec.

Why a font? It runs wherever text is drawn, including pages whose Content
Security Policy forbids scripts, and the text stays the source: search,
screen readers and `diff` all see `(a+b)/(c+d)`.

## A font is a program

A text box hands each run of text, with the font, to a shaping engine:
HarfBuzz in Chrome, Firefox and Android, Core Text in Safari and on the
Mac, DirectWrite in native Windows apps. The engine maps characters to
glyphs and runs the font's lookup tables, which exist so that Arabic
letters can join and *f* and *i* can form a ligature. Those tables are also
a small programming language, run on every keystroke.

The substitution table, GSUB, is a list of lookups applied in order, each
one pass over the row of glyph ids:

- A **contextual lookup** goes left to right. A rule reads the glyphs
  behind (already rewritten by this pass), the current one and the ones
  ahead, and may replace the current glyph: each pass is a finite-state
  machine.
- A **reverse chaining lookup** goes right to left, so a glyph can learn
  about something later in the line.
- A **mark filtering set** lets a lookup see only chosen glyphs. With only
  `*` visible, an opening `*` and the next `*` are neighbors, however far
  apart they are.
- A **multiple substitution** turns one glyph into several, so the compiler
  can slip in invisible glyphs to hold state.

After substitution, positioning (GPOS) moves glyphs and hangs marks on
other glyphs. Between passes, the only memory is which glyph sits where. In
Fontlex Python, the `h` in a string is a different glyph from the `h` in a
name: they look alike, but the next rule can tell them apart.

Each pass computes a rational function, what a finite-state transducer
can do, and compositions stay rational. By Elgot and Mezei's theorem
(1965), any rational function is a right-to-left pass followed by a
left-to-right one. So a font can't count or see the next line, but any
lexer or bounded grammar fits with one change of direction, given enough
glyphs. That proviso is the hard part:

| Budget | Limit |
|---|---|
| Glyph ids | 65,535 per font; every state a pass remembers costs a copy of each character it can be on |
| Lookups | about 4,700, not OpenType's nominal 65,535, because of 16-bit offsets; about 6,550 subtables in one lookup |
| Engine work | HarfBuzz gives up past about 4,096 operations per character |

Glyphs are scarce and passes cheap, so a font compiler's main job is to
trade states for passes. Fontlex Python puts a bar under every character
past PEP 8's 79 columns: a counter to 79 in variants of JetBrains Mono's
1,363 characters would take 110,403 glyphs, more than a font can hold, but
an empty glyph after each character holding the count, units mod 10 in one
pass and tens in the next, takes 199.

## Markdown: one change of direction

Markdown can't be done in one direction. Whether a run of backticks opens
a code span depends on what follows (a closing run of the same length) and
on what came before (whether it's already inside a span). A left-to-right
pass can't know the first, and a right-to-left pass can't know the second.
Fontlex Markdown runs CommonMark's inline rules as 43 right-to-left passes,
then 22 left-to-right ones: one change of direction, the fewest possible.

Nesting is matched in rounds. Each round sees only the unmatched
delimiters, through a mark filtering set, and pairs every opener with the
closer right after it. Matched pairs leave the view, so the next round
matches the next level out. One pass keeping a stack of three openers
would need about 14,000 states, each a copy of every character; six rounds
need a few states each.

GitHub's extensions add six more changes of direction, to save glyphs. The
font has 226 lookups (839 counting nested ones) and uses 38,781 of the
65,535 glyph ids. Its bounds take in 447 of CommonMark's 514 one-line spec
examples, and it renders all of those, and 10,723 lines of real documents,
exactly as GitHub does.

## Math: layout from substitutions

Fontlex Math typesets a subset of LaTeX, such as `\frac{a}{b}`, `\sqrt{x}`,
`x^{n+1}` and `x_1^2`, with substitution and mark attachment alone. Every
character is followed by four empty marks, *tracks*, each a scratch memory
that a pass reads and writes. 245 passes, written as Python functions with
a simulator, work out what each brace opens, which constructs are
complete, each character's size and height, and how wide every numerator
and denominator is.

Widths are added in two base-16 digits, since one pass adding whole
widths would need a rule for every width: one pass adds the low digits and
leaves each glyph its carry, the next adds the high digits. Inside a
fraction nothing advances. Every glyph is a mark chained to the one before
it, and invisible *movers* carry the chain up to the numerator, back over
the bar and down to the denominator. The first compiler emitted 178,000
lookup subtables, where the format holds a few thousand lookups.
Class-based rules, one pool of nested lookups shared by every pass, and a
two-step substitution brought it within the limit: Fontlex Math now has
1,669 substitution lookups and 40,944 glyphs.

Relaxed Math adds a compiler front end. 124 passes parse plain-text math
and rewrite it, inside the font, as the LaTeX that Fontlex Math lays out:
`(a+b)/(c+d)` becomes `\frac{a+b}{c+d}`, and what the line lacks, such as
the `\frac`, is inserted as glyphs that draw nothing. The hard part is
restraint, because prose is full of slashes: `and/or`, `w/o`, `km/h`,
`10/23/2026`. Of 461,327 lines of macOS man pages and READMEs, the rules
give 311 a construct, about half of them real math. The first build needed
113,000 glyphs; moving results onto scratch tracks, and giving dead values'
glyphs to new ones, brought it to 53,187.

## How it's checked

A demo page proves little: the interesting failures are on the line nobody
tried. So every font is compiled from, and checked against, a reference
model written separately in Python: the lexer's DFA, ports of
commonmark.js and cmark-gfm, a math layout model. Each check shapes
thousands of lines (20,000 random ones, every spec example, every DFA
transition, real documents) in HarfBuzz and Core Text, and compares every
glyph, or for the math fonts every glyph's position, to the font unit.

The math fonts are also screenshotted in Chrome and WebKit on macOS and in
Chromium and Firefox on Linux and Windows, and compared pixel by pixel with
their outlines drawn where HarfBuzz places them. Chromium and Firefox draw
561 of Fontlex Math's 563 test lines the same; the other two mix Greek and
Latin letters inside a construct. Every font is also shaped in DirectWrite
on GitHub's Windows runners. CI rebuilds every font and page from source
and fails unless the result matches the repository byte for byte (WOFF2
files by the fonts they hold, as Brotli's output varies by machine).

This checks the compiler, not the data: the English and French
pronunciation lists haven't been reviewed by fluent speakers yet.

## What the checking found

Compiled fonts reach places hand-drawn ones don't, so checking them finds
engine bugs as a by-product.

**HarfBuzz, glyph ids 32,512 to 32,767.** The proportional Markdown font
failed only in HarfBuzz, on lines like `<a>x`. From version 12.3.1, a new
coverage cache made HarfBuzz miss every glyph id from 32,512 to 32,767 in
format 2 context rules. Hand-made fonts rarely put a glyph that matters
there, but a compiler's state variants fill the glyph space. Bisected and
reported as [harfbuzz#6418](https://github.com/harfbuzz/harfbuzz/issues/6418),
it was fixed within a day; the fix shipped in HarfBuzz 15.0.0.

**HarfBuzz, ids 32,768 apart.** Before 14.6.0, the same cache also mixed up
glyph ids 32,768 apart
([harfbuzz#6320](https://github.com/harfbuzz/harfbuzz/issues/6320)). Chrome
158 and Firefox 158 shipped 14.5, and Relaxed Math 0.5.0 drew 32 of its 388
test lines wrong in Chrome 158. The builds now order glyphs so that no
rule can mix up such a pair.

**HarfBuzz's work limit, in Chrome 160.** HarfBuzz stops applying a font's
rules once a line has used up a budget of work. The version in Chrome 160
also charges for every glyph a rule skips, which left 31 of Relaxed Math's
393 test lines partly or wholly as typed, the quadratic formula among them,
and 3 of Fontlex Math's 563. The first weekly check in the newest browsers
caught it while Chrome 160 was in beta. HarfBuzz 15.2.0 already had a fix
([harfbuzz#6664](https://github.com/harfbuzz/harfbuzz/pull/6664)), but
Chrome doesn't ship it yet. More than half of the work was trying rules
that didn't match, so the compiler now puts the rules that typical lines
use first. Every test line fits the budget, and the fonts shape 9 and 15
times faster in HarfBuzz.

**WebKit measures in pieces.** WebKit draws a line shaped whole, but lays it
out at the sum of its pieces' widths, split where the line could break, as
between `}` and `{`. A piece of a formula shaped alone is another formula,
so `\frac{a}{b}` is laid out about 9 characters wide and whatever follows
moves. With `word-break: keep-all` WebKit measures whole words, which
avoids it except across spaces. WebKit's bug 327579 has the same cause for
CJK text and kerning; the repository has a test case, with a 1.5 KB font,
for substitutions.

**DirectWrite ignores reverse chaining lookups inside extension lookups**,
which a large GSUB table needs. With them wrapped, 327 of Fontlex Math's
345 test lines differed. The fonts now keep their right-to-left lookups
unwrapped, within 16-bit offsets: Relaxed Math's shrank from 386 KB to
40 KB once each such pass ran on only the kinds of values it tells apart.
DirectWrite now draws 566 of Fontlex Math's 568 test lines as HarfBuzz
does.

## Limits

- **One line at a time.** A font never sees the next line. Fenced code,
  setext headings and reference links are out of reach, and multi-line
  strings and comments start over on each line.
- **Bounded constructs.** Math nests 3 deep, with at most 2 fractions inside
  one another and 30 characters in a construct that isn't inside another;
  the quadratic formula's `\frac{-b\pm\sqrt{b^2-4ac}}{2a}` is exactly 30. At
  32, neither HarfBuzz's nor fontTools' packer could lay out the table.
  Anything incomplete, too long or with a space inside stays as typed.
- **Script runs.** Chrome and Firefox shape Greek and Latin letters as
  separate runs, so `e^(iπ)` stays text there, while WebKit lays it out.
  Chrome also starts over at every tab, and Safari at soft line wraps.
- **Cost.** Every pass visits the whole run: in HarfBuzz, Fontlex Math takes
  about 0.016 ms per character and Relaxed Math 0.045 ms. The HarfBuzz in
  Chrome 160 and 161 counts more of that work against its limit, so there a
  few deeply nested formulas stay partly or wholly as typed. The math fonts
  are 1.41 MB and 1.86 MB as WOFF2.
- **Not a math engine.** Big operators take their limits beside them,
  delimiters come in three heights, and the caret stays at a fraction's
  start.

## Prior art

Fonts have done surprising things before.
[Sans Bullshit Sans](https://pixelambacht.nl/2015/sans-bullshit-sans/)
(2015) replaces buzzwords with a ligature,
[AtF Spark](https://github.com/aftertheflood/spark) (2017) draws sparklines
from numbers, [Numderline](https://github.com/trishume/numderline) groups
digits, [Fontemon](https://www.coderelay.io/fontemon.html) (2021) is a whole
game, and [Fira Code](https://github.com/tonsky/FiraCode) uses contextual
alternates for ligatures. [Matthew Skala](https://ansuz.sooke.bc.ca/entry/131)
(2010) compared GSUB to a finite-state transducer. The Litherum blog's
[Addition Font](https://litherum.blogspot.com/2019/03/addition-font.html)
(2019) added numbers in GSUB and argued that recursive lookups make GSUB
Turing complete; it ran on a HarfBuzz built with its recursion limits
raised. [llama.ttf](https://github.com/fuglede/llama.ttf) (2024) runs a
language model through HarfBuzz's experimental WebAssembly shaper, which
browsers don't enable. Heikki Lotvonen's
[font with built-in syntax highlighting](https://blog.glyphdrawing.club/font-with-built-in-syntax-highlighting/)
(2024) colors HTML, CSS and JavaScript from hand-written patterns, and
K. V. Rajeesh and C. V. Radhakrishnan's
[font with TeX syntax highlighting](https://tug.org/TUGboat/tb46-2/tb143rajeesh-colorfont-syntax.pdf)
(TUGboat 46:2, 2025) brings the idea to TeX and LaTeX. Apple's `morx`
tables and SIL's Graphite put finite-state machines in fonts by design, but
run in fewer places than GSUB. TeX and MathML lay math out with a layout
engine, which an OpenType MATH table feeds with the font's measurements.

As far as we've found, no earlier font renders Markdown, or lays out
fractions and roots on its own. If you know of earlier work we've missed,
please open an issue.

## Try it

- **Demos:** [fmindstormer.github.io/fontlex](https://fmindstormer.github.io/fontlex/),
  each one a plain text box.
- **Source, tests and fonts:**
  [github.com/fMindstormer/fontlex](https://github.com/fMindstormer/fontlex).
  [theory/README.md](https://github.com/fMindstormer/fontlex/blob/main/theory/README.md)
  works out what a font can compute, with measurements, down to how a font
  matches brackets 4,000 deep although it can't count.
- **Fonts:** TTF and WOFF2 on the
  [releases page](https://github.com/fMindstormer/fontlex/releases/latest).
  The code is MIT; the fonts are modified JetBrains Mono and Noto Sans,
  under the SIL Open Font License.

> **Draft notes, not for posting as is.** Claude wrote this from the
> repository's docs. Hacker News asks for no generated text in posts and no
> generated or AI-edited text in comments, so rewrite it in your own words
> before it goes there. [README.md](README.md) lists the claims to check
> first.

# Show HN

## Title

Recommended (69 characters; HN titles are capped at 80):

```text
Show HN: A font that typesets math as you type it in a plain text box
```

URL: <https://fmindstormer.github.io/fontlex/relaxed-math.html#try>. The
page opens on the text box, with no sign-up.

Alternatives:

| Title | Characters | URL |
|---|---:|---|
| `Show HN: Fontlex – fonts that typeset math and render Markdown in a text box` | 76 | <https://fmindstormer.github.io/fontlex/> |
| `Show HN: Compiling a Markdown parser and math layout into OpenType fonts` | 72 | <https://github.com/fMindstormer/fontlex> |

Why these:

- A Show HN title starts with "Show HN" and says what people can try. HN
  asks for no capitals or exclamation marks to stand out, and no saying how
  good the thing is.
- They present the project, not a release: HN says new versions and feature
  releases generally don't make a Show HN.

## Text

HN text posts can't contain links, so submit the URL above and post this
as the first comment. HN comments show backticks as typed, so the text has
none, and only a blank line starts a new line.

```text
Fontlex compiles lexers, Markdown's inline rules and a math layout model
into OpenType fonts, so the text engine does the parsing and layout as you
type. In a plain textarea set in Fontlex Relaxed Math, (a+b)/(c+d) is
drawn as a fraction, x^2 gets a superscript and sqrt(x^2+1) a root, while
and/or, w/o and dates stay text. No JavaScript reads the text, and the
characters never change: copy the fraction and you get (a+b)/(c+d) back.

The same compilers build a font that renders GitHub Flavored Markdown line
by line with the markup hidden, one that typesets a subset of LaTeX, and
Python and JavaScript fonts that highlight code with a lexer compiled from
a YAML spec.

How: each GSUB lookup is one pass over the row of glyphs, left to right or
right to left, and between passes the only memory is which glyph sits
where. A font is a chain of finite-state transducers, so the work is in
the budgets: 65,535 glyph ids and about 4,700 lookups. Markdown takes one
change of direction (right to left, then left to right). Fontlex Math runs
245 passes, adds widths in base-16 digits and builds fractions from
chained marks.

Checking: each font is compared glyph by glyph with an independent
reference model (the lexer's DFA, ports of commonmark.js and cmark-gfm, a
math layout model) in HarfBuzz and Core Text, and the math fonts also by
screenshot in Chrome, Firefox and WebKit. Every font is shaped in
DirectWrite too, and CI rebuilds them all from source, byte for byte. The
checking found a HarfBuzz bug (harfbuzz#6418, fixed in 15.0.0).

As far as we've found, no earlier font renders Markdown, or lays out
fractions and roots on its own.

Limits: one line at a time, math constructs up to 30 characters and 3
deep, and Chrome starts a new run at every change of script.

Demos: https://fmindstormer.github.io/fontlex/

Code, tests, and a write-up of what a font can compute:
https://github.com/fMindstormer/fontlex
```

Where each figure comes from is in [README.md](README.md#where-the-numbers-come-from).

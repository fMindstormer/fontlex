# The lexer compiler

`fontlex.py` compiles a lexer, written as a YAML spec, into an OpenType
font that colors each token as it's typed. This is the compiler behind
Fontlex Python, JavaScript and the German fonts; the [top-level
README](../README.md) tells the story, and this page is the reference.

## The spec

`python.yaml`, `javascript.yaml`, `german.yaml` and `german-syllables.yaml`
here are commented examples. A spec has:

- `classes`: named character classes (`"a-zA-Z_"`). Every other character in
  the base font falls into the implicit class `other`.
- `states`: a DFA. Each state has an optional `token`, an `on` map from class
  to next state, and either `default` (target for unlisted classes) or `like`
  (behave as another state for unlisted classes). An optional `lookahead`
  maps a next state to a state to draw this glyph in instead: in
  `javascript.yaml`, a `/` is redrawn as a comment once the next character
  shows it opened `//` or `/*`.
- `words`: word lists recolored when a whole run of glyphs in `words.state`
  spells one of them. Lists can be inline (`sets`) or in TSV files of
  `word<TAB>set` lines (`files`); a word listed twice keeps its first set, so
  an earlier file can override a later one. A set no theme colors (`none` in
  the German spec) leaves its words uncolored.
- `suffixes` (optional): endings that recolor a run of the same state that no
  listed word matched; the longest listed ending of the run decides. Same
  `sets` and `files` as `words`.
- `themes`: token colors. Each theme becomes a CPAL palette; themes named
  `light` and `dark` are tagged so CSS `font-palette: light|dark` picks them.
- `syllables` (optional, instead of a lexer): words, made of the characters
  of `letters` classes, split by TeX/Liang hyphenation patterns (`patterns`
  files), with `min_left`/`min_right` (1 or 2) forbidding breaks next to a
  word's edges, and colored with `colors` in turn, one per syllable.
- `ruler` (optional): a column. A bar goes under every character from there
  on, in the themes' `ruler` color. The Python spec's 79 is PEP 8's limit, so
  the 80th character and the ones after it get a bar. Combining marks don't
  count as columns.
- `brackets` (optional): bracket `pairs` (`["()", "[]", "{}"]`), paired up
  within the line. Stylistic set 1 (`ss01`, "Bracket pair colors") draws
  each pair in the `depth` tokens' colors in turn, by how many pairs are
  around it; stylistic set 2 (`ss02`, "Unmatched brackets") draws a bracket
  with no partner on the line in the `unmatched` token's color. Both are off
  unless an app or CSS turns them on (`font-feature-settings: "ss01"`).
  Brackets count only in states without a token (or in `states`, if given),
  so not in strings or comments. Pairs nested deeper than `rounds` (16) on
  one line read as unmatched.
- `examples` (optional): lines with the token expected for each character,
  written as a code string under a `legend`. The tests check the spec's lexer
  against them, which catches spec bugs that font-versus-spec checks can't.

The JavaScript spec shows what a DFA can do with context: it tells regex
literals from division by remembering whether a value (name, number, string,
closing bracket) came last, across spaces and comments, and handles `[...]`
and escapes inside regexes.

## How it compiles

1. **Variant glyphs.** For each (state, character) pair the DFA can produce,
   add `<glyph>.lx_<state>`, a composite of the original outline. The start
   state uses the original glyphs.
2. **Lexer lookup.** One chaining contextual GSUB lookup. Shapers let a rule's
   backtrack context see glyphs already replaced earlier in the same pass, so
   the previous glyph's variant carries the DFA state. Each table cell becomes
   `sub @S_<state> @C_<class>' lookup TO_<next>;`. Cells that agree with the
   start state's row are dropped, since the final no-context rules produce the
   same result.
3. **Lookahead.** If the spec uses `lookahead`, one more contextual lookup
   redraws a glyph based on the state of the glyph after it. GSUB applies each
   lookup to the whole run before the next, so this can't disturb the lexer.
4. **Words and suffixes.** A lookup marks the first glyph of every run of the
   word state with its own variant. Then each word and suffix becomes one rule
   at the run's last glyph, longest first: a word's rule starts at the marked
   first glyph, so it matches only a whole run, while a suffix's doesn't. A
   reverse chaining lookup, which runs right to left, then spreads the set
   from the last glyph over the run. These rules are plain glyph sequences,
   so the compiler packs them into compact format 1 subtables itself (feaLib
   would make one subtable per rule, and tens of thousands don't fit in a
   lookup); the German font has 32,000 of them and compiles in 3 seconds.
5. **Color.** COLR v0 paints each colored variant with the original outline in
   a palette color. Uncolored glyphs follow the CSS text color.
6. **Ruler** (optional). After the lexer and words, a multiple substitution puts
   an empty mark, a *slot*, after every glyph that isn't a mark. Two
   left-to-right passes that see only the slots count columns on them: units
   mod 10, then tens. Slots past the column become a bar under their
   character. Both are marks, so kerning that skips marks sees past them,
   and other kerning gets a mark filtering set that leaves them out. A space
   becomes its own slot, as WebKit gives every glyph of a space character a
   space's width. A [cascade](../theory/README.md#cascades-and-what-else-fits):
   one counter to 79 would take 81 states and more glyphs than a font can
   have; the two counters take 19 states and 199 glyphs.
7. **Brackets** (optional), the last passes, in the stylistic sets. A
   substitution turns each bracket the lexer drew in a counting state into
   a temporary mark, and the next passes see only those: they skip base
   glyphs, and other marks through a mark filtering set. Each of `rounds`
   identical lookups pairs every opener with the closer of its kind right
   after it in that view. Paired brackets leave the view, so round *k*
   pairs the brackets with *k* − 1 levels of pairs inside: the peeling of
   [theory/README.md](../theory/README.md#counting-a-font-cant-count-but-it-can-count-to-4000).
   What is left after the rounds has no partner on the line, openers and
   closers alike, so finding an opener that never closes takes no
   right-to-left pass. Kinds cost nothing: `(` next to `]` doesn't pair, so
   all four brackets of `([)]` are unmatched. Then one left-to-right pass
   over the paired brackets, which nest properly, counts their depth
   modulo the number of colors: each bracket's glyph records the count
   after it, which is all the next one reads. `ss01` runs that pass, `ss02`
   one that marks what's left over, and a last substitution draws them all
   as base glyphs again. Each bracket takes 2 + 2 × colors + 1 glyphs, 54 in
   all for three pairs and three colors, whatever the depth: depth costs
   lookups, one per round, not glyphs.
8. **Positioning and metrics.** The base font's GPOS, GDEF and legacy `kern`
   table are kept, and every variant, the ruler's underlined spaces too, is
   added wherever its original glyph appears, so kerning and mark anchors
   still apply. Other per-glyph tables (`hdmx`, `LTSH`, `vmtx`, `VORG`, and
   `gvar`/`HVAR`/`VVAR` in variable fonts) get entries for the variants too.

For `syllables`, the font marks each word's first and last letter, gives
every other letter a variant that also records the letter before it, runs
the patterns as class-based rules filed under (this letter, the letter
before) so each glyph tries only a few, highest level first, and then colors
the letters, switching color at each break.

The base font's substitution tables (GSUB, AAT `morx`) are replaced: their
ligatures would hide glyphs from the lexer, and Core Text prefers `morx` over
GSUB. Fontlex's GSUB lists only the `DFLT` and `latn` scripts, since the lexer
is the same for every script and shapers fall back to `DFLT`.

The compiler also writes `<name>.fea`, the generated feature file, if you
want to read the rules, and `<name>.glyphmap.json`, each variant glyph's base
glyph, state, and word set or syllable color.

### Brackets: the choices, measured

How deep do lines nest? In 1,060,234 lines of real code (Python 3.13's
standard library, and the JavaScript of eight npm packages), under the
specs' own lexers, 15 lines nest 10 deep or more, and one nests deeper than
12: a JSON test's `[[[…"Not too deep"…]]]`, 19 deep. So 16 rounds cover
every line but that one. Unpaired brackets are common, because of
multi-line calls and blocks: 8% of the Python lines and 40% of the
JavaScript ones have one.

The alternative to peeling is counting. A left-to-right pass can count
depth to a bound *D* and mark a closer at depth 0, and a right-to-left pass
can count pending closers and mark an opener with none left. Without kinds,
`(` pairs with `]`; with kinds counted separately, three counters each way,
`([)]` passes; a stack of kinds would take (3^(*D*+1) − 1)/2 states, 64
million to depth 16. Peeling pairs brackets without counting. Built into
Fontlex Python and measured on 2,000 lines of this repository's Python (raw
shaping time, the fastest of 15 runs, taken in turn; WOFF2 as each font's
TTF re-encodes, so the rows compare alike):

| Brackets | Kinds | Glyphs | GSUB lookups | GSUB bytes | WOFF2 (re-encoded) | ns/char, HarfBuzz | Core Text |
|---|---|---|---|---|---|---|---|
| none (before) | | 6,406 | 40 | 65,690 | 129,068 | 832 | 2,156 |
| peeling, 8 rounds | yes | +54 | +16 | +736 | +704 | 889 | 2,330 |
| **peeling, 16 rounds** | yes | +54 | +24 | +784 | +560 | 904 | 2,489 |
| peeling, 32 rounds | yes | +54 | +40 | +880 | +440 | 932 | 2,606 |
| peeling, 50 rounds | yes | +54 | +58 | +988 | +468 | 947 | 2,828 |
| counters to 16, both ways | no | +246 | +23 | +6,436 | +1,948 | 889 | 2,385 |
| counters to 50, both ways | no | +654 | +57 | +39,212 | +4,284 | 949 | 2,545 |

The times are with both sets on; with them off, every font shapes as fast
as before (829 to 843 ns in HarfBuzz). Each round costs about 1.4 ns a
character in HarfBuzz and 12 in Core Text, so 16 rounds cost 9% and 15%;
counters to 16 cost 7% and 11%, but four and a half times the glyphs, a
right-to-left lookup DirectWrite ignores if it ever gets wrapped in an
Extension lookup ([engines/README.md](../engines/README.md)), and they
count past the bound wrong. On real code, kinds rarely change the answer:
of the 651,355 lines above with a bracket, untyped counters disagree with
pairing by kind on 9, and three counters for three kinds on 2, all lines
that already had an unmatched bracket. They differ on typos, `f(a]`,
which is what `ss02` is for: counters pair those two, peeling marks both.

The fonts as built, before and after: Fontlex Python went from 6,406 to
6,460 glyphs and from 128,280 to 129,592 bytes of WOFF2; Fontlex JavaScript
from 13,094 to 13,148 glyphs and from 147,640 to 146,132 bytes, smaller,
because every glyph now has a GDEF class and the class table shrank from
3,878 bytes to 432. Shaping 2,000 lines of npm JavaScript, JavaScript takes
811 ns a character in HarfBuzz before and 813 after with the sets off, 876
with both on (+8%); in Core Text 1,403, 1,377 and 1,564 (+11%).

## Testing

`test_fontlex.py` shapes text with HarfBuzz (Chrome, Firefox, Android) and,
with `--shaper coretext`, Core Text (Safari, native Mac apps), and checks:

- **States.** Each output glyph's state against `Model.lex`, a direct
  simulation of the spec, over hand-written cases, the spec's examples,
  20,000 random strings, transition cases (for each state and class, the
  shortest text reaching the state, a character of the class and a random
  tail: random text rarely reaches the end of `/* */`), and random strings
  with characters the font lacks, as each shaper draws them (below).
- **Positioning** (with `--base`). Every glyph must sit exactly where the base
  font puts the same glyph, over the same strings plus random strings full of
  combining marks, and for variable fonts also at each axis's minimum and
  maximum. A font compiled with `--unicodes` is detected from its cmap; one
  compiled with `--unify-scripts` needs the same flag here.
- **Examples.** The spec's `examples` against the spec's own lexer.
- **Color records.** Every glyph meant to be drawn in a token's color has a
  COLR record (shaping alone can't show a missing color table).
- **Ruler** (if the spec has one). Random lines up to twice the column long,
  with spaces, combining marks and characters the font lacks, must have a bar
  under exactly the characters past the column, as each shaper counts them,
  and keep the base font's positions. Other checks skip the ruler's glyphs.
- **Brackets** (if the spec has them). With both stylistic sets on, each
  bracket's color or unmatched mark against `Model.brackets`, and every
  glyph's state as above, over the hand-written cases, random lines of
  nested brackets (names, strings and comments between them, up to three
  levels past `rounds`, some with a bracket dropped, added or of another
  kind), the random and transition cases, lines with characters the font
  lacks, and lines of real code given with `--corpus` (`check.sh` gives
  this repository's own `.py` or `.js` files, all of them). A sample runs
  again with each set alone and with neither, and the ruler and positioning
  checks run again with both on. `Model.brackets` pairs brackets the way
  the font does, round by round; a unit test checks that within the rounds
  that is what a stack of open brackets gives.

Core Text needs two allowances, both reported with counts: it improvises
positions for marks the base font has no anchor for, but not once a mark or
its base glyph has been lexed; and around a mark the font lacks, it falls back
to another font per character cluster, sometimes differently for the compiled
and the base font. For characters the font lacks, the checks follow what
each shaper was seen to do (`drawn` in `test_fontlex.py`): HarfBuzz draws
most as `.notdef` in the same run, Core Text from another font in a run of
its own, and lines either draws otherwise are skipped, with counts.

Results with JetBrains Mono, both shapers: everything passes for all four
specs. Python: 7/7 examples, 33 hand cases, 20,000 random, 1,980 transition,
41,980 positioning and 2,007 ruler cases, positioned too; with both bracket
sets on, 46 hand-written lines, 5,000 nested, 21,980 random and transition,
every line of this repository's Python (22,927), 2,046 lines with each set
alone and with neither, and again the ruler's cases and 10,046 positioning
cases. JavaScript: 14/14 examples, 40 hand cases, 20,000 random, 7,840
transition and 47,840 positioning cases; brackets: 53 hand-written lines,
5,000 nested, 27,840 random and transition, this repository's 554 lines of
JavaScript, 2,053 with each set alone and with neither, and 10,053
positioning cases. German: 12/12 examples, 38 hand cases, 20,000 random, 180
transition and 40,180 positioning cases. German syllables: 6/6 examples, 32
hand cases, 20,000 random, 40 transition and 40,040 positioning cases. Each
passes 2,000 random strings with characters the font lacks too (2,500 with
brackets, and again with the sets on), and Python's ruler 2,000 more.

JavaScript, brackets and all, also passes everything with Arial, Arial
Black, Times New Roman Italic, STIX Two, SF Pro and Trattatello as base
fonts, in HarfBuzz and in Core Text, where Arial and Times need
`--unify-scripts`, and so does Python, ruler and all, with those (but Arial
Black in Core Text: Known limits) and with DIN Alternate and Noto Sans
(which needs `--unify-scripts` too). One exception: SF Pro has no GDEF glyph
classes, so the compiler adds the ones HarfBuzz would guess (the bracket
passes need them), and Core Text then spaces a combining mark the font has
no anchor for differently (101 of JavaScript's 11,840 random strings, 120 of
Python's 5,980 and 50 of its 207 ruler lines). Before brackets, fonts with
no GDEF glyph classes or GDEF 1.0 (Arial, Times) didn't compile with a ruler.

How well the German lists match the language is a separate question, which
`german/evaluate.py` answers against gender-annotated text (see
[german/README.md](../german/README.md)).

`tests/test_spec.py` (`python -m unittest discover tests`) covers spec
validation errors, the reference lexer, word and suffix lists, and the
compiler's glyph-limit error.

`demo/build_demo.py` runs the HarfBuzz checks on the font it embeds, puts the
real pass count on the page, and exits with status 1 if any check fails.
`demo/check_webkit.py` renders a demo page in WebKit, the engine Safari uses,
in light and dark mode and with each option of the palette menu, and checks
which theme's colors dominate the code box's pixels.

## Known limits

- State lives within one shaping run. Browsers start new runs at line breaks
  and font fallback, so multi-line strings and comments reset. Chrome also
  starts one at every tab: after a tab inside a string or comment, the rest
  is lexed afresh there (Safari keeps the state across tabs).
- Colors are decided left to right, with one glyph of lookahead for words and
  for states that declare `lookahead`. Anything needing more context needs
  more passes: `f"` string prefixes and `"""` as a unit in Python; in
  JavaScript, a regex right after `return` or `typeof` is read as division,
  since the lexer can't tell those words from other names.
- A DFA can't track nesting, so JavaScript `${}` interpolation is colored as
  part of the template string.
- Contextual GPOS lookups in format 1 are only partly aliased (first glyphs
  only); the compiler lists them under `layout_notes`.
- A font holds at most 65,535 glyphs. Large base fonts or many-state specs
  need `--unicodes`: Arial Unicode would need 167,372 glyphs, and fits in
  6,559 when subset to the ranges above.
- With some base fonts, including Arial and Times, Core Text splits text into
  separate shaping runs at script changes, so without `--unify-scripts`
  `# жук x` stops being a comment at `x` in Safari. By experiment on macOS 27
  (Apple doesn't document it), it splits when the scripts in the text get
  different GSUB/GPOS features, or when the font has an `arab` script entry
  at all. JetBrains Mono, STIX Two, SF Pro and Trattatello don't trigger it.
- In Core Text, a mark the base font has no anchor for is drawn unpositioned
  when it or its base glyph has been lexed, where the base font alone would
  get Core Text's improvised position. In Fontlex Python that's always the
  case, since the ruler puts a slot after every base glyph. HarfBuzz never improvises when GPOS is
  present, so there both fonts draw it unpositioned.
- Brackets pair up within one shaping run as well, so a call or a block
  that spans lines leaves an unpaired bracket on each line, which `ss02`
  draws as unmatched: that's why it is a set of its own, for one-line
  fields. Chrome also ends a run at a tab or a change of script, and Safari
  where a fallback font takes over. Pairs nested deeper than `rounds` on one
  line read as unmatched.
- The ruler's glyphs are marks, which kerning skips, but Core Text doesn't
  skip marks in a legacy `kern` table: on a base font that kerns only there
  (Arial Black, Verdana), each slot splits a pair. JetBrains Mono has none.
- The ruler counts characters, not widths, in one shaping run: Chrome
  starts one at a tab, a change of script or an emoji, Safari at a fallback
  font. In Chrome a mark or invisible character the font lacks counts too.
- Native Windows apps (DirectWrite, [engines/README.md](../engines/README.md))
  also start a new run at a change of script, and otherwise color as HarfBuzz
  does, brackets included: of this repository's Python, they get 26 lines with
  Greek, Cyrillic or Chinese letters wrong, and 3 with marks in other clusters.

## Compiler options

- `--unicodes U+0020-007E,U+00A0-024F,...` keeps only these characters of the
  base font. Every state that any character can enter (strings, comments)
  costs one variant glyph per character, so this is the main lever on glyph
  count and size. Keeping Latin, Greek, Cyrillic, combining marks,
  punctuation, arrows and math operators of JetBrains Mono (865 of its 1,363
  characters):

  | Font | Full base font | With `--unicodes` |
  |---|---|---|
  | Python | 6,406 glyphs, 125 KB WOFF2 | 4,067 glyphs, 70 KB |
  | JavaScript | 13,094 glyphs, 144 KB | 8,265 glyphs, 88 KB |

  Characters left out fall back to another font, which resets the lexer.
- `--unify-scripts` merges the base font's per-script positioning into one
  set used for all text. With some fonts, Core Text otherwise shapes each
  script as its own run and the lexer resets there (see Known limits); the
  compiler says so in `layout_notes`. The cost: every script gets every
  script's positioning, so Latin anchors also apply in Cyrillic-led text.

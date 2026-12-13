# What a font can compute

Fontlex compiles lexers, a learner's grammar and GitHub Flavored Markdown into
OpenType fonts. This note works out what that kind of compilation can reach
in principle, what actually limits it, and what follows from fonts being
programs. The claims marked *measured* come from the four scripts here and the
fonts in this repository; the theory is classical automata theory applied to
OpenType's lookups.

## The machine

A text engine cuts text into runs (one font, one script, one direction), maps
each run's characters to glyph ids, and applies the font's GSUB lookups in
order. Each lookup is one pass over the run:

- **Contextual lookups (types 5 and 6)** go left to right. At each position a
  rule can read what is behind (already rewritten by this pass), the input
  and what is ahead (not yet rewritten), then rewrite the input. That is a
  left-sequential transducer with a finite lookahead.
- **Reverse chaining (type 8)** goes right to left, reading the rewritten
  glyphs on its right: a right-sequential transducer.
- **Mark filtering sets** let a lookup see only some glyphs, skipping all
  others. The lookahead is then finite in the filtered view but unbounded in
  the text: matching `*` against the next `*` skips any number of letters.
  That is still a sequential transducer, with regular lookahead.
- **Multiple and ligature substitutions** change the run's length. Nested
  lookups apply other lookups at matched positions, up to a fixed depth.

Between passes, the only memory is the glyph at each position. A pass that
needs state *s* at a letter writes a variant of that letter recording *s*;
the next pass reads the variant.

**Upper bound.** Every lookup computes a rational (finite-state) function of
the run, and rational functions are closed under composition, so a font with
any number of lookups computes a rational function of each run. Engines
bound nesting (HarfBuzz at 64), so nested lookups add nothing beyond that.

**Lower bound.** By Elgot and Mezei's theorem (1965), every rational function
is a right-to-left sequential function followed by a left-to-right one. So
with enough glyphs, any finite-state transformation is a font with **one
change of direction**. A lexer, a transliterator, a finite-state
morphological analyzer, a regular-expression highlighter or GitHub's line
syntax within bounds all qualify.

So, as an idealization: **a font computes exactly the rational functions of
its runs.** It can't decide whether brackets balance, reverse a word, copy a
string or see another line. Everything else in this note is about how far
the real budgets let you get toward that class, and past it on bounded
inputs.

## The three budgets

| Resource | What it limits | Limit | Fontlex Markdown uses |
|---|---|---|---|
| Glyph ids | states: a pass with *s* states over *a* letters needs up to *s*·*a* variants | 65,535 | 38,781 (59%) |
| Lookup headers | passes: every lookup's header lies within 16-bit offsets of the LookupList | 4,681 lookups of one filtered subtable (*measured*) | 839 lookups, 17% of the window |
| Engine work | passes × run length | HarfBuzz: about 4,096 glyph operations per character | about 0.15 ms a line |

**Glyphs are the scarce resource, passes the cheap one.** The 65,535 glyph
ids are shared by every letter's variants, so a run carries about 16 bits
per position from one pass to the next, and fewer when many letters need
variants. Passes, by contrast, cost bytes of lookup data and time. A font
compiler's main job is therefore to trade states for passes. Fontlex
Markdown matches emphasis with a stack of three openers in six rounds of
O(1) states instead of one pass of about 14,000 states. It splits link
destinations into eight passes of 6 to 35 states instead of one of 364. In
automata terms this is a cascade decomposition (Krohn and Rhodes): a big
machine as a chain of small ones, each reading the previous one's output.
All of this assumes a pass keeps its state in variants of the characters.
[Cascades](#cascades-and-what-else-fits) moves the state onto glyphs of
its own, and then time becomes the scarce resource.

**OpenType says 65,535 lookups; the format allows about 4,700.** The lookup
count is 16-bit, but the LookupList reaches each lookup's header through a
16-bit offset. So all headers must fit in 64 KB, at 8 + 2 bytes per subtable
(+2 for a mark filtering set) plus 2 for the list entry. Identical lookups
can share a header, which is why `depth.py` packs 16,000 identical rounds
but only 4,681 distinct ones (*measured*; fontTools stops with "all lookups
are already Extension lookups"). The Sans edition of Fontlex Markdown uses
27% of the window. The 24-bit glyph ids and offsets proposed for a future
OpenType would lift both this budget and the glyph budget.

**Engines bound the work.** HarfBuzz charges about one operation per glyph
per pass, plus one per nested lookup call, and gives up when a run exceeds
max(4,096 × length, 65,536) operations (`hb-limits.hh`). It also bounds
nesting at 64, and a rule whose input is longer than 64 glyphs never applies. Core Text documents no
limits. *Measured*: its line API applies no GSUB at all to a line longer
than 10,240 characters, even for a font with two lookups. Safari isn't
affected: WebKit renders emphasis whose markers are 12,000 characters apart.

## Splitting a computation into passes

The budgets say what to trade, not where to cut. `split.py` finds the
cheapest cut exactly for one restricted family: lexers that ask *which of k
constructs starts here*. That is k recognizers read right to left, whose
answers combine at a trigger character. Fontlex Markdown asks two such
questions, and the script poses both over printable ASCII:

- **Link tails**: does a destination of one of 8 forms follow this `]`?
  (`markdown/tails.py`, 9 characters told apart)
- **Raw HTML**: which of 8 kinds of raw HTML or autolink starts at this `<`?
  (`markdown/htmlauto.py`, 95 characters)

A split puts each recognizer in one pass, and a pass runs its group's
product, minimized against the group's answer. The passes don't read each
other, and their states are temporary glyphs that the next pass reuses
(`markdown/passes.py`'s pool). So a split's glyph cost is, for each
character, the largest count any one of its passes needs, summed over the
characters. Three ways to split:

1. **Ordinary minimization**: one pass, the minimal machine for the whole
   question.
2. **By hand**: one pass per recognizer, as Fontlex Markdown does.
3. **Search**: for each number of passes, the cheapest of all 4,140
   partitions of the 8 recognizers (fewest glyphs, then fewest rules).

*Measured* (`split.py --build`). Every font that fits gives the automata's
answer on 2,000 random lines, in HarfBuzz and in Core Text. Glyphs are those
the built font adds. Times are HarfBuzz nanoseconds per character on lines
of about 2,000 characters, the fastest of nine interleaved runs. The machine
was loaded while they ran, so compare them only with each other.

| Link tails | Passes | States | Glyphs | GSUB | ns/char |
|---|---|---|---|---|---|
| One pass, minimized | 1 | 364 | 873 | 19 KB | 5,448 |
| Best of 2 | 2 | 236 | 379 | 13 KB | 4,495 |
| Best of 4 | 4 | 176 | 177 | 10 KB | 3,656 |
| Best of 5 | 5 | 167 | 141 | 9 KB | 3,377 |
| By hand | 8 | 172 | 121 | 9 KB | 3,479 |

| Raw HTML | Passes | States | Glyphs | GSUB | ns/char |
|---|---|---|---|---|---|
| One pass, minimized | 1 | 14,993 | 305,568 (counted) | doesn't fit | |
| Best of 2 | 2 | 520 | 6,347 | 143 KB | 3,884 |
| Best of 3 | 3 | 273 | 2,703 | 74 KB | 3,998 |
| Best of 4 | 4 | 178 | 2,489 | 49 KB | 3,408 |
| Best of 5 | 5 | 163 | 2,484 | 45 KB | 3,313 |
| By hand | 8 | 155 | 2,484 | 41 KB | 3,250 |

What it shows:

- **Minimizing isn't splitting.** The minimal one-pass machine for raw HTML
  has 14,993 states and would need 305,568 glyphs, nearly five times the
  glyph space. Minimization merges states that answer alike, but it can't
  undo a product. The link tails' single pass fits (364 states, the count in
  [markdown/README.md](../markdown/README.md)), but it costs 7 times the
  glyphs of eight passes.
- **The pool makes merging free up to the largest pass.** A split pays, per
  character, for its largest pass, so small recognizers can share a pass at
  no cost while their product stays smaller. Raw HTML needs the same 2,484
  glyphs in 5 passes as in 8. The URI autolink (65 states) and the open tag
  (52) set the cost, and the six small kinds fit in three passes beside
  them. Four passes cost 5
  glyphs more. The hand-made split missed this, and the search found it.
- **Time and file size follow states more than passes.** A right-to-left
  pass is a reverse chaining lookup with one subtable per state, and
  HarfBuzz tries the subtables in turn. The link tails' single pass of 364
  states is 1.6 times slower than eight passes of 172 states in all. Raw
  HTML's splits of 155 to 178 states cost about the same whatever their
  number of passes, and 520 states in two passes cost 20% more, and 3.5
  times the GSUB bytes. In this family, the split with the fewest glyphs is
  also about the fastest and the smallest.

Limits:

- **The family is parallel**: no pass reads another's result, so order
  doesn't matter and a split is a partition. In cascades a pass reads what
  earlier passes found (the emphasis rounds, the block prefix before bare
  URLs). [The next section](#cascades-and-what-else-fits) searches those.
- **The search is exhaustive.** Partitions grow as the Bell numbers: 4,140
  for 8 recognizers, 4.2 million for 12. Past that it needs a heuristic,
  such as greedy merging under the largest pass.
- **Glyphs are modeled, time is only measured.** The built fonts add 11 to
  139 glyphs more than the model counts: the marks themselves, the answer
  glyphs, and the trigger's variants for the answers found so far.

## Cascades, and what else fits

`split.py`'s passes don't read each other. In a cascade they do: a pass
reads what earlier passes wrote at each character. `cascade.py` takes two
steps that change the budgets above. Then it builds two things those
budgets had ruled out.

### A cascade found by search

A partition of a machine's states has the *substitution property*
(Hartmanis and Stearns, 1966) when the transitions respect its blocks:
states in one block go to one block on every character. Such a partition
runs the machine as two passes:

- The **front** runs the machine on blocks, and at each character writes
  the block of its right neighbor.
- The **back** reads that and follows the state within its block, so it
  needs only as many states as the largest block has.

Every such partition is a **join** of closures of pairs of states. Pair
closures alone do not enumerate every partition. The original experiment
found 423 non-universal pair closures in the one-pass link-tail machine;
the measurements below describe the best of those, not a proof of global
optimality.

`cascade.py serial` now also searches joins, with explicit limits, and
reports whether the search completed. Before compilation, a reachable-product
check proves that the selected cascade emits the same annotations as the
source machine on every finite input word. The [automated compiler](COMPILER.md)
accepts other machines as JSON, compares variants and slots against flat
baselines, and exports the selected font with a machine-readable report.

*Measured* (`cascade.py serial`; checked, counted and timed as in the
previous section):

| Link tails | Passes | States | Glyphs | GSUB | ns/char, HarfBuzz | Core Text |
|---|---|---|---|---|---|---|
| One pass, minimized | 1 | 364 | 873 | 19 KB | 5,877 | 7,607 |
| Best split of 2 | 2 | 236 | 379 | 13 KB | 4,819 | 7,857 |
| By hand | 8 | 172 | 121 | 9 KB | 3,660 | 6,731 |
| Cascade found by search | 2 | 35 + 24 | 519 | 12 KB | 1,642 | 2,942 |

What it shows:

- **The search needs only the machine.** It was given the minimal one-pass
  machine, not the eight recognizers it was built from. It found two
  passes of 59 states in all: a third of the hand split's states, and 2.2
  times as fast in HarfBuzz (2.3 in Core Text). No split into independent
  passes comes close: the best one of two passes has 236 states.
- **A cascade pays glyphs for its tape.** The front hands its 35 blocks to
  the back at every character, so the cascade needs four times the hand
  split's glyphs. An independent pass gives its glyphs back to the pool,
  but a cascade's tape has to last until the pass that reads it. What
  crosses between passes sets the glyphs; the states within them set the
  time.

### States on their own glyphs

A pass keeps its state in a variant of each character, so a pass of *s*
states over *a* characters needs up to *s*·*a* glyphs. A multiple
substitution can instead insert an empty glyph after each character, a
*slot*, and the pass writes its state there. A pass of *s* states then
needs *s* glyphs, shared by every character, plus one for each class of
characters it can't tell apart. Passes skip the characters themselves
(mark filtering) and see only the slots. `cascade.py slots` builds
`split.py`'s splits both ways, each pass with its own slot.

*Measured* (`cascade.py slots html`; checked in HarfBuzz and Core Text):

| Raw HTML | Passes | States | Glyphs | GSUB | ns/char, HarfBuzz | Core Text |
|---|---|---|---|---|---|---|
| One pass, on variants | 1 | 14,993 | 305,568 (counted) | doesn't fit | | |
| One pass, on slots | 1 | 14,993 | | doesn't fit | | |
| Best of 2, on variants | 2 | 520 | 6,347 | 143 KB | 4,319 | 4,789 |
| Best of 2, on slots | 2 | 520 | 605 | 34 KB | 6,634 | 13,437 |
| By hand, on variants | 8 | 155 | 2,484 | 41 KB | 3,608 | 4,929 |
| By hand, on slots | 8 | 155 | 233 | 10 KB | 6,848 | 25,232 |

On the link tails' nine characters, slots pay off only for the single
pass: 873 glyphs become 406, and it gets faster in HarfBuzz (5,529 ns per
character on variants, 3,741 on slots). The hand split's 121 glyphs
become 244.

What it shows:

- **Glyphs stop being scarce.** On slots, raw HTML's passes need a tenth of
  the glyphs and a quarter of the bytes. The variant model's cost is a
  product of states and characters; slots make it a sum.
- **Time pays for it.** Every slot lengthens the run, and every pass has
  its own. Eight passes on slots make nine glyphs of each character, and
  shaping takes twice as long in HarfBuzz and five times as long in Core
  Text. A cascade can share one slot instead: each pass reads the slot the
  previous one wrote (the ruler and the IBAN check below).
- **A new ceiling: subtables.** A right-to-left pass is a reverse chaining
  lookup with one subtable per state. A lookup reaches its subtables
  through 16-bit offsets, at 10 bytes each (an Extension subtable and its
  offset), so it can hold at most 6,552. *Measured*: a pass of 6,550
  states builds and shapes right in HarfBuzz and Core Text, and one of
  6,560 doesn't build. So raw HTML's single pass no longer runs out of
  glyphs, but it still doesn't fit. Left-to-right passes keep their states
  in a class definition and don't hit this limit.
- **WebKit widens slots after spaces.** It gives every glyph of a space
  character the width of a space, so a slot after a space shows as a
  second space. Instead, a space has to become its own slot, and turn back
  into a space at the end, as the ruler does. The split fonts above put
  slots after spaces, and were checked in HarfBuzz and Core Text only.

### What else fits: a ruler and a check digit

**A ruler.** `cascade.py ruler 80` puts a bar under every character past
column 80. That takes a pass that sees every character. On variants it
would cost its states times the font's characters: 81 × 1,363 = 110,403
glyphs for JetBrains Mono, more than a font can have. On slots, one pass
of 81 states does it. A cascade counts units mod 10 on the slot, and then
counts the carries: 19 states.

*Measured* (`cascade.py ruler`; every character of the base font, checked
in HarfBuzz and Core Text):

| Bar past column | Counters | Passes | States | Glyphs | GSUB | ns/char, HarfBuzz | Core Text |
|---|---|---|---|---|---|---|---|
| 80 | one, to 80 | 1 | 81 | 249 | 16 KB | 2,378 | 4,231 |
| 80 | mod 10, then to 8 | 2 | 19 | 66 | 13 KB | 1,401 | 2,918 |
| 80 | mod 2 four times, then to 5 | 5 | 14 | 36 | 12 KB | 1,504 | 3,393 |
| 280 | one, to 280 | 1 | 281 | 849 | 27 KB | 8,031 | 9,872 |
| 280 | mod 10, then to 28 | 2 | 39 | 126 | 15 KB | 1,753 | 3,273 |
| 280 | mod 4, mod 7, then to 10 | 3 | 22 | 78 | 13 KB | 1,621 | 3,180 |

A single counter gets slower as it counts further, because HarfBuzz tries
one rule per state in turn. The cascades stay near 1,600 ns per
character, and which radices they use matters less than splitting at all.

Chromium and WebKit draw the bars from column 81 in a `div` and in an
editable `textarea`. In a line that mixes Latin and Cyrillic, Chrome
starts a new run at the change of script, so the count starts over and
no bars appear. WebKit counts straight across. The same font would mark
PEP 8's 79 columns, a commit subject's 50, or an SMS's 160, in any text
field, with no script.

**A check digit.** An IBAN is valid when its BBAN followed by its first
four characters, with each letter read as two digits (A = 10, …, Z = 35),
leaves 1 mod 97. `cascade.py iban` underlines every character of an IBAN
whose check digits are wrong. It takes three passes that change direction
twice:

1. Left to right, the BBAN's remainder, by Horner's rule (102 states).
2. Right to left, that remainder carried to the front, where the first
   four characters are folded in (198 states).
3. Left to right, the verdict carried back over the whole number (2
   states).

It was checked on 2,000 IBANs. A third had one character changed and a
fifth had two neighbors swapped; some were in lowercase, and half were
printed in groups of four.

*Measured* (`cascade.py iban`; checked in HarfBuzz and Core Text, and
drawn in `input` fields in Chromium and WebKit):

| IBAN check | Passes | States | Glyphs | GSUB | ns/char, HarfBuzz | Core Text |
|---|---|---|---|---|---|---|
| On variants of 62 characters | 3 | 303 | 18,643 | 2,530 KB | 5,944 | 8,660 |
| On one slot | 3 | 303 | 406 | 121 KB | 3,037 | 7,203 |

Krohn and Rhodes's theorem says which parts of such a machine can be split
up. Every machine is a cascade of two kinds of parts:

- **Resets** remember a value: set it, then keep it.
- **Simple groups** count modulo a prime.

Resets split freely. The 97 values that pass 2 carries could be 7 passes
of one bit each (not built here). Groups don't. Appending a digit maps a
remainder *r* to 10*r* + *d* mod 97, so the check's machine contains the
cyclic group of order 97. That group is simple, so the theorem puts it,
whole, in one part of any cascade of left-to-right passes. That part has at
least 97 states, however the work is cut, and pass 1's 102 states are
close to the bound. Luhn's check and ISBN-13's work mod 10, the product of
the groups of order 2 and 5, so their remainders split into passes of 2
and 5 states.

## Counting: a font can't count, but it can count to 4,000

Balanced brackets aren't a regular language, so no font decides them. A
bounded version costs almost nothing, though. `depth.py` builds a font in
which each of *R* lookups is one round of peeling. Each round sees only the
unmatched brackets (a mark filtering set) and matches every `(` that comes
right before a `)` in that view. Matched brackets leave the view, so round
*k* matches the brackets nested *k* deep. The font needs eight extra glyphs
whatever *R* is.

*Measured* (`depth.py --distinct`; the time is to shape the deepest line,
`(` × *R*, a letter, `)` × *R*):

| Rounds *R* | Deepest matched, HarfBuzz | Core Text | ms, HarfBuzz | ms, Core Text |
|---|---|---|---|---|
| 10 | 10 | 10 | 0.0 | 0.1 |
| 100 | 100 | 100 | 0.2 | 0.6 |
| 1,000 | 1,000 | 1,000 | 13 | 40 |
| 2,000 | 2,000 | 2,000 | 52 | 153 |
| 4,000 | 4,000 | 4,000 | 201 | 610 |
| 4,678 | the most distinct rounds that fit the lookup list | | | |

Both engines match exactly *R* deep, every time. With identical rounds (one
shared header), HarfBuzz matches 6,000 deep. Core Text stops at 5,119,
because that line is 10,239 characters long and a longer one gets no GSUB.
At 12,000 rounds HarfBuzz runs out of its budget and stops shaping.

In both Chrome 155 and Safari's WebKit, a line of 1,001 `(`, a letter and
1,000 `)` renders with the 1,000 matched pairs as `[` `]` and the first `(`
alone left round. So matching across 2,000 characters at depth 1,000 works
in a text box.

The cost model is passes × run length: depth *d* in a run of *n* glyphs
costs about *d*·*n* glyph visits. For anything people write, the bound is
invisible: of a million lines of Python and JavaScript, one nests deeper
than 12 (*measured*), and Fontlex Python and JavaScript pair and color
brackets 16 deep ([specs/README.md](../specs/README.md#brackets-the-choices-measured)). The
impossibility theorem still holds; it just sits past the edge of a text box.

**Positions count without a bound.** The glyph channel can't count, but the
layout channel can. GPOS gives each glyph an advance, which can be negative,
chosen by the same rational machinery, and an engine places each glyph at
the sum of the advances before it. Give `(` an extra +*w* and `)` an extra
−*w*, and a glyph's position records the nesting depth exactly, for any
depth. A font can't *decide* that brackets balance, but it can *draw* the
depth, and the total width of the line encodes the balance. This follows
from the format and isn't built here. It matters below, because positions
are observable.

**Past rational, on bounded inputs.** Peeling is one instance of a general
trick: a non-regular function restricted to bounded inputs becomes a
composition of many small passes. Another would be odd-even transposition
sort, where *n* rounds of compare-and-swap on adjacent glyph pairs sort *n*
glyphs. Each round needs a position-parity bit and one rule per pair of
letters. That would give a font that displays each word's letters in
alphabetical order, up to the pass budget. It isn't built here; the
argument is the same as for peeling.

## Past the edge

- **Another run, another program.** The engine, not the font, decides
  where runs start. *Measured*:
  - Chrome restarts shaping at every script change and every tab.
  - Safari's WebKit restarts at soft line wraps, and keeps going across
    scripts.
  - Core Text's line API stops applying GSUB past 10,240 characters.
  - Fallback fonts cut runs everywhere.

  A font program's behaviour is therefore partly defined by the browser,
  much as undefined behaviour makes a C program's meaning depend on the
  compiler. Portable font programs must keep their context within a run.
- **No lines, no documents.** A font never sees the next line. Reference
  links, setext headings and fenced code are out of reach for Fontlex
  Markdown, and no budget changes that.
- **Turing completeness requires leaving OpenType.** HarfBuzz's
  experimental WebAssembly shaper runs arbitrary code from a font. llama.ttf
  (2024) runs a language model that way. Browsers don't enable it. Within
  OpenType's tables, the theory above is the whole story.

Prior work shows the range of what fonts have been made to do: Sans Bullshit
Sans (2015) replaces buzzwords with ligatures, AtF Spark (2017) draws
sparklines from numbers, Numderline groups digits, and Fontemon (2021) is a
game. Fontlex's contribution is compiling exact specifications (a lexer,
CommonMark) and checking the fonts against a reference model, which is what
surfaced the next point.

## Unexpected consequences

### 1. A font compiler is a shaping engine's test oracle

Fontlex's fonts come with an exact reference model (`cm_inline.py`, the
lexers), so every glyph can be checked in every engine. That makes each
compiled font a large differential test. The proportional edition of
Fontlex Markdown failed in HarfBuzz, and only there, on lines like `<a>x`.

*Measured*: HarfBuzz 12.3.1 (2026-01-20) to 14.6.0 never matches a glyph
with id **32,512 to 32,767** in a context or chain context subtable of
format 2; formats 1 and 3 are fine, and so is 12.3.0. Commit a78994395 had
enlarged that coverage cache to `hb_cache_t<14, 1, 8>`: 7 bits per byte,
each starting at 0xFF, with an empty-slot check only when the stored bits
fill the byte. So an id whose high byte is 127 reads an empty slot as a
cached "not covered". `hbcache.py` shows it with one-rule fonts: ids 32,511
and 32,768 work, 32,512 to 32,767 don't. Chrome 155, the current stable
release, draws "aaa" for "BBB" (Core Text gets all seven right).

Exposure: hand-made large fonts mostly escape. Noto Sans CJK (65,535
glyphs) writes all 281 of its chain contexts as format 3, and none of the
15 fonts on this Mac with more than 32,512 glyphs puts a context-covered
glyph in the window. Compiled fonts are exposed: class-based rules compile
to format 2, and a compiler's state variants fill the glyph space. The Sans
edition had six glyphs there, one of them the `>` that ends raw HTML.

`fontbuild.py` pads such glyphs past the window. Reported upstream as
[harfbuzz/harfbuzz#6418](https://github.com/harfbuzz/harfbuzz/issues/6418),
the bug was fixed in HarfBuzz main on 2026-10-20 by
[#6419](https://github.com/harfbuzz/harfbuzz/pull/6419) (commit b98ffb1,
which checks the key's range on reads as well as writes), released in 15.0.0
on 2026-10-22. *Measured*: built from 15.0.0, HarfBuzz draws "BBB" for all
seven; built from the fix's parent, "aaa" for the three in the window.
Before 14.6.0 the cache also stored ids of 32,768 and up unchecked, in the
slot and under the tag of the id 32,768 lower, whose glyph then reads the
other's answer while the face lives (#6320, fixed by #6321; `hbcache.py`'s
last two fonts). *Measured*: Fontlex Relaxed Math 0.5.0 drew 32 of 388 test
lines wrong in Chrome 158, and 1,565 of 5,087 `math/verify.py` lines in its
HarfBuzz. `fontbuild.py` now orders glyphs so no rule can mix up such a pair.
The padding and the order stay while browsers ship older releases.

The general point: an engine's fast paths are tuned on fonts that people
draw, and compiled fonts are far out of that distribution. They hit glyph-id
ranges, lookup counts, rule counts and pass depths that hand-made fonts
never reach. Checking them against a model, in several engines, finds
engine bugs as a by-product.

### 2. What you see is a computed function of what you have

The characters stay as typed. Copying, search, screen readers, diff and
language models see the source, and people see the rendering. For Fontlex
that is the point: Markdown stays Markdown, a German noun keeps its letters.

The same property cuts the other way, and the theory sharpens it. The
rendering can be **any rational function of the run**. So a font can draw
every string truthfully except ones matching a chosen pattern, such as one
account number or one clause, and only in a chosen context. No sample of
"normal" text would reveal it. Wherever people trust what a document *looks*
like more than what it *says* (contracts, code review, moderation), the
font is part of the trusted computing base. The defensive check is the one
Fontlex runs on itself: shape the text with the actual font and compare
what is drawn with what is encoded (`markdown/verify.py` does this glyph by
glyph). Or don't let untrusted fonts into contexts where text authenticity
matters.

### 3. Layout is observable, so a font can leak what it computes

Web pages can observe layout (widths, overflow, scrolling), and CSS can make
those observations trigger requests. A published technique (Michał
Bentkowski's "Stealing data in great style") injects a font whose ligatures make one fixed
string wide, then detects the width to learn whether a secret text contains
that string. The analysis above widens the class: a single injected font
can turn any **regular property** of a run, and integer sums such as a
count, into a width. That covers prefixes, character classes and
membership in a list, not only fixed strings. The defenses are the existing
ones, which this makes more pressing: restrict `font-src` in a Content
Security Policy, and keep secrets out of elements an attacker can style.

### 4. Computation where scripts can't run

A font runs wherever text is drawn: plain text boxes, document editors,
design tools, CMS fields, pages whose Content Security Policy forbids
script. `script-src 'none'` doesn't stop a font. That is what makes Fontlex
useful (syntax highlighting and Markdown in any textarea, with no
JavaScript), and also why consequences 2 and 3 apply in places that
consider themselves script-free. PDF export freezes the result: the PDF
stores the glyphs the font produced, so the computation happens once, when
the document is printed.

### 5. Cost scales with passes, not with what you write

Every pass visits the whole run, in every engine. Fontlex Markdown's 226
top-level lookups (839 in all) shape a line in about 0.15 ms in HarfBuzz,
half as long as before `rtl_keyed`. The depth font at depth 1,000 takes 12 ms in
HarfBuzz and 40 ms in Core Text. That is fine for a line, but it grows with
paragraph length, because the run is the paragraph. Font programs belong in
text that breaks into short runs: lines of code, list items, form fields.
Within a pass the work also grows with its states, at least in HarfBuzz's
right-to-left passes ([Splitting a computation into
passes](#splitting-a-computation-into-passes)). So many small passes can
beat one large one.

## Where to push next

- **Finite-state language tools, compiled directly.** Morphological
  analyzers built as transducers (HFST, Foma) are rational functions, so
  they compile in principle. The question is the glyph budget. A lexicon
  can avoid states altogether by matching whole words with literal context
  rules: that costs table bytes (a few per letter), not glyphs. By that
  estimate (not built), on the order of 100,000 words fits in a few
  megabytes of tables. That suits Russian
  stress marks, the next learner font proposed for this repository.
- **Structure checks at human depth**: quotes and HTML tags, paired the
  way the code fonts now pair brackets, with unmatched ones marked.
- **Bounded non-regular transformations by many small passes**: sorting
  letters, aligning digits for arithmetic on numbers of bounded length.
- **Positions as a second output**: drawing depth, indentation or bars from
  sums of advances, beyond what glyph states can count.
- **Engine conformance**: compiled fonts with reference models as a
  standing test suite for HarfBuzz, Core Text and DirectWrite.
- **Fontlex Markdown on slots.** It uses 97% of the glyph ids, nearly all
  of them for states in variants of characters. On slots most of them
  would be free, at a cost in time that the passes would need measuring
  for, and with spaces kept to one glyph for WebKit.
- **Cascade search at scale.** There are quadratically many pairs, and
  closing their congruences under joins can produce exponentially many
  candidates. The [bounded search](COMPILER.md) reports partial results
  honestly; it does not solve scaling. In the original pair-only experiment,
  364 states take a minute, and raw HTML's single pass of 14,993 would take
  1,700 times as many. Larger machines need closures computed from
  structure (the product they came from) or a heuristic. The back pass
  could be decomposed again.
- **A ruler in the code fonts**: Fontlex Python marking characters past
  PEP 8's column 79, at about 20 states and 70 glyphs.

## Reproducing

```sh
python theory/depth.py --distinct --rounds 10 100 1000 2000 4000 4678 --shaper harfbuzz --shaper coretext
python theory/depth.py --rounds 5119 6000 --shaper harfbuzz --shaper coretext   # identical rounds, shared
python theory/hbcache.py --page /tmp/hbcache.html                              # open in a browser
python theory/split.py tails --build --shaper harfbuzz --shaper coretext
python theory/split.py html --build --shaper harfbuzz --shaper coretext         # about two minutes
python theory/cascade.py --shaper harfbuzz --shaper coretext serial             # a minute or two
python theory/cascade.py --shaper harfbuzz --shaper coretext slots html
python theory/cascade.py --shaper harfbuzz --shaper coretext ruler 280 - 10 4x7 2x2x2x5
python theory/cascade.py --shaper harfbuzz --shaper coretext iban
python theory/synthesize.py compile theory/examples/reset-six.json --out /tmp/fontlex-reset-six
```

`./check.sh theory` runs them at small sizes (`split.py` on the link tails,
`cascade.py` on the link tails, a ruler at column 80 and the IBAN check).

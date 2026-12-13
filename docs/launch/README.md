# Launch drafts

Drafts for presenting Fontlex on Hacker News and similar sites. Claude
wrote them on 2026-12-12 from the repository's docs (main at 29ca3c9,
v0.5.5). Nothing here has been posted.

| File | What it is |
|---|---|
| [show-hn.md](show-hn.md) | title options and the Show HN text |
| [article.md](article.md) | the long article, about 2,000 words |
| [where-to-post.md](where-to-post.md) | four places, with each one's rules for posting your own work |

No `check.sh` corpus reads these files. The corpora are explicit lists of
READMEs plus the repository's `.py`, `.js` and `.mjs` files, and no CI
workflow runs on a push that touches only `docs/launch/`.

## Before posting

**Write it in your own words.** Hacker News's guidelines ask for no
generated text in posts, and no generated or AI-edited text in comments.
Lobsters counts content without meaningful human authorship as spam.
TypeDrawers asks for AI use in a post to be labeled. So use these drafts as
notes, for the structure, the figures and their sources, and write the
posts yourself.

**Fix the stale figures readers will click through to.**

- `README.md:166` says Fontlex Math runs 238 passes, and `README.md:184`
  says it has 1,635 lookups. Those are figures from earlier versions:
  `math/README.md:108` and `:170`, the demo page (`math/demo.html:98`) and
  the font itself say 245 passes and 1,653 substitution lookups. The drafts
  use 245 and 1,653.
- theory/README.md's "Where to push next" is partly out of date:
  - `theory/README.md:565` lists the column ruler as future work, at
    "about 20 states and 70 glyphs". It shipped, in 199 glyphs.
  - `theory/README.md:555` says Fontlex Markdown uses 97% of the glyph
    ids. It uses 38,781, or 59%.
  - `theory/README.md:546` names Russian stress marks as the next learner
    font proposed for the repository, which readers will take as a plan.

## Claims to double-check

1. **harfbuzz#6418.** The drafts say it was bisected, reported and "fixed
   within a day" (README: "in a day"). GitHub shows the issue opened at
   00:17 UTC on 2026-10-20 and closed by #6419 at 01:16 UTC.
2. **harfbuzz#6320 wasn't found by Fontlex.** Someone else reported it on
   2026-10-05, and #6321 fixed it the same day. Fontlex ran into it later,
   in Chrome 158. The drafts say only that the fonts hit it, though the
   brief counted it among the bugs Fontlex found.
3. **WebKit.** `engines/webkit-measure/bug-report.md` is a comment drafted
   "to post by hand" on WebKit bug 327579, so the drafts don't say it was
   reported. If you have posted it, link it.
4. **"Chrome 158 and Firefox 158 ship HarfBuzz 14.5"** comes from
   `math/README.md:396`. If current stable browsers ship 14.6 or later, put
   it in the past tense.
5. **Test counts are 0.5.5's:** 561 of 563 lines in browsers, 566 of 568
   and 327 of 345 in DirectWrite, 447 of 514 spec examples, 10,723 lines of
   documents.
6. **The novelty claim:** "As far as we've found, no earlier font renders
   Markdown, or lays out fractions and roots on its own" is the README's
   wording. It may be worth one more search before a large audience reads
   it.
7. **The rules** in where-to-post.md were read through a fetching tool, so
   they are paraphrased. Read the live pages before relying on or quoting
   them. Reddit's weren't read at all.
8. **Simplifications in the article:**
   - the HarfBuzz cache bug, as "missed every id from 32,512 to 32,767 in
     format 2 context rules";
   - "about 4,700 lookups";
   - "eleven fonts", which counts Markdown's two editions separately.

## Where the numbers come from

| Claim | Source |
|---|---|
| eleven fonts | `README.md:348` |
| 65,535 glyphs, about 4,700 lookups, 6,550 subtables, 4,096 operations per character | `README.md:107`–`112`, `theory/README.md:73`–`89` |
| a rational function; one change of direction (Elgot and Mezei, 1965) | `README.md:95`–`102` |
| ruler: 110,403 glyphs as variants, 199 on slots | `README.md:134`–`137` |
| Markdown: 43 passes right to left, then 22 left to right | `markdown/README.md:146`–`148` |
| Markdown: six more changes of direction, about 14,000 states, 226 lookups (839 with nested), 38,781 glyphs | `README.md:148`–`157` |
| Markdown: 447 of 514 one-line spec examples, 10,723 lines of documents | `markdown/README.md:48`, `:52` |
| Math: four tracks, 245 passes, base-16 digits, movers | `math/README.md:160`–`191` |
| Math: 178,000 subtables; 1,653 lookups and 40,944 glyphs now | `math/README.md:207`–`215`, `:108` |
| Relaxed Math: 124 passes; 461,327 lines, 311 constructs | `math/README.md:347`, `:334`–`337` |
| Relaxed Math: 113,000 glyphs at first, 53,187 now | `README.md:202`–`205`, `math/README.md:407` |
| reference models; HarfBuzz and Core Text; screenshots | `README.md:224`–`237` |
| 561 of 563 lines in Chromium and Firefox | `math/README.md:88`–`91` |
| CI rebuild byte for byte, WOFF2 by the fonts it holds | `.github/workflows/checks.yml:29`–`39` |
| English and French lists not yet reviewed | `README.md:239`–`243` |
| harfbuzz#6418 | `README.md:245`–`251`, `theory/README.md:444`–`466` |
| harfbuzz#6320; Chrome 158 drew 32 of 388 lines wrong | `theory/README.md:467`–`474`, `math/README.md:396`–`405` |
| WebKit measures in pieces; 1.5 KB test font | `math/README.md:279`–`287`, `engines/webkit-measure/README.md` |
| DirectWrite: 327 of 345, 566 of 568; 386 KB to 40 KB | `engines/README.md:28`–`40`, `:64`–`73` |
| limits: 30 characters, 3 deep; 32 doesn't pack | `math/README.md:51`–`53`, `:249`–`254` |
| limits: script runs, tabs, soft wraps | `math/README.md:442`–`444`, `theory/README.md:409`–`419` |
| 0.23 ms per character; 1.37 MB and 1.76 MB WOFF2 | `math/README.md:110`, `:121`–`123`, `:409` |
| prior art and the novelty claim | `README.md:256`–`315` |

# Launch drafts

Drafts for presenting Fontlex on Hacker News and similar sites. Claude
wrote them on 2026-12-12 from the repository's docs (main at 29ca3c9,
v0.5.5) and updated them on 2026-12-22 to main at `f4a55b0`, the commit of
the 0.5.6 release draft. Nothing here has been posted.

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

**Stale figures, fixed on main** by `1e7429f` and `e97ee3b`, pushed on
2026-12-13. HN readers will click through to these files.

- `README.md` said Fontlex Math runs 238 passes and has 1,635 lookups,
  figures from earlier versions. It now says 245 and 1,669, as
  `math/README.md`, the demo page and the font do (`e97ee3b`, and `c9bf190`
  for 0.5.6's font).
- theory/README.md's "Where to push next" (`1e7429f`) marks the column
  ruler done and no longer names a next learner font. It gives Fontlex
  Markdown's share of the glyph ids as 59%, not 97%: 24,692 styled forms,
  7,347 state variants and 4,536 temporaries. Its line counts are
  unchanged, so the English font's README corpus stays at 1,410 lines and
  `english/demo.html` as it was.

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
4. **"Chrome 158 and Firefox 158 shipped HarfBuzz 14.5"** comes from
   `math/README.md:450`. It is in the past tense because the stable versions
   are Chrome 159 and Firefox 162 now (2026-12-22).
5. **Test counts are 0.5.6's,** and the same as 0.5.5's: 561 of 563 lines in
   browsers, 566 of 568 and 327 of 345 in DirectWrite, 447 of 514 spec
   examples, 10,723 lines of documents.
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
   - "twelve fonts", which counts Markdown's two editions separately.
9. **Chrome 160 and 161.** Chrome 160 is due for everyone on 2027-01-05. The
   article's "Cost" says that a few deeply nested formulas stay as typed in
   both. Of 490 random ones nested up to 5 deep, 2 did, and all ten samples
   on the Relaxed Math demo page fit. HarfBuzz 15.2.0 allows far more work:
   once Chrome ships it, drop that sentence, and put the paragraph in "What
   the checking found" in the past tense.
10. **HarfBuzz fixed its work limit on its own** (#6664, merged on
    2026-11-19), before the weekly check first saw it in Chrome (2026-12-13).
    The article says only that the check caught it in Chrome 160's beta. The
    Chromium bug report isn't filed; if you file it, link it there.

## Where the numbers come from

Line numbers are main's at `f4a55b0`.

| Claim | Source |
|---|---|
| twelve fonts | `README.md:348` |
| 65,535 glyphs, about 4,700 lookups, 6,550 subtables, 4,096 operations per character | `README.md:107`–`112`, `theory/README.md:73`–`89` |
| a rational function; one change of direction (Elgot and Mezei, 1965) | `README.md:95`–`102` |
| ruler: 110,403 glyphs as variants, 199 on slots | `README.md:134`–`137` |
| Markdown: 43 passes right to left, then 22 left to right | `markdown/README.md:146`–`148` |
| Markdown: six more changes of direction, about 14,000 states, 226 lookups (839 with nested), 38,781 glyphs | `README.md:148`–`157` |
| Markdown: 447 of 514 one-line spec examples, 10,723 lines of documents | `markdown/README.md:48`, `:52` |
| Math: four tracks, 245 passes, base-16 digits, movers | `math/README.md:169`–`200` |
| Math: 178,000 subtables; 1,669 lookups and 40,944 glyphs now | `math/README.md:231`–`239`, `:115` |
| Relaxed Math: 124 passes; 461,327 lines, 311 constructs | `math/README.md:384`, `:371`–`374` |
| Relaxed Math: 113,000 glyphs at first, 53,187 now | `README.md:202`–`205`, `math/README.md:461` |
| reference models; HarfBuzz and Core Text; screenshots | `README.md:224`–`237` |
| 561 of 563 lines in Chromium and Firefox | `math/README.md:88`–`98` |
| CI rebuild byte for byte, WOFF2 by the fonts it holds | `.github/workflows/checks.yml:29`–`39` |
| English and French lists not yet reviewed | `README.md:239`–`242` |
| harfbuzz#6418 | `README.md:244`–`250`, `theory/README.md:444`–`466` |
| harfbuzz#6320; Chrome 158 drew 32 of 388 lines wrong | `theory/README.md:467`–`474`, `math/README.md:450`–`459` |
| WebKit measures in pieces; 1.5 KB test font | `math/README.md:316`–`324`, `engines/webkit-measure/README.md` |
| DirectWrite: 327 of 345, 566 of 568; 386 KB to 40 KB | `engines/README.md:28`–`40`, `:64`–`73` |
| limits: 30 characters, 3 deep; 32 doesn't pack | `math/README.md:51`–`53`, `:286`–`291` |
| limits: script runs, tabs, soft wraps | `math/README.md:498`–`500`, `theory/README.md:409`–`419` |
| 0.016 and 0.045 ms per character; 1.41 MB and 1.86 MB WOFF2 | `math/README.md:117`, `:128`–`131`, `:463`, `:481`–`483` |
| Chrome 160: 31 of 393 lines and 3 of 563; the weekly check; rules in order of use, 9 and 15 times faster | `math/README.md:93`–`98`, `:216`–`229`, `:271`–`276`, `:435`–`449` |
| Chrome 160 and 161: a few deeply nested formulas stay as typed | `math/README.md:435`–`449`, `:494`–`495` |
| prior art and the novelty claim | `README.md:255`–`314` |

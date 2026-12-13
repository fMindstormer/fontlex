# Draft: comment on WebKit bug 327579

To post by hand at https://bugs.webkit.org/show_bug.cgi?id=327579
("[IFC] Text shifts when inline links split CJK text (kerning lost across
InlineTextItems)", NEW, Layout and Rendering). It reports the same cause:
each InlineTextItem is measured alone and the line adds their widths up,
while painting shapes the whole run. Its fix is under way in bug 331311
(PR https://github.com/WebKit/WebKit/pull/80714), which adds the pair
kerning between neighboring items to the second item's width. This comment
adds the cases that leaves out.

Searched on 2026-11-28 (bugs.webkit.org quick search, all statuses):
"kerning line break", "InlineTextItem", "ligature width break",
"contextual alternates", "keep-all kerning", "boundary-shaping". Related but
not the same: bug 289997 (contextual substitutions don't apply across
inline elements at all), bug 213772 (intrinsic width without kerning,
resolved), bug 100050 (fast path, partial runs).

## Attachments

Add these first ("Add an attachment" on the bug), so the comment can refer
to them; Bugzilla posts a comment with each one, and the description can be
the text after the colon.

1. `test.html` (7 KB, text/html): "Test case: text measured in pieces
   across break opportunities (test font embedded)".
2. `safari-vs-chrome.png` (about 300 KB, image/png): "WebKit 22625.2.8.11.9
   (Safari 27.2) vs Chrome 158".
3. Optional: `build.py` (10 KB, text/plain): "Source of the test font and
   page (fontTools, uharfbuzz)".

## Comment

```text
The same summing also hits Latin text at ordinary line break opportunities, and not only through kerning: a GSUB contextual substitution (calt) across a break opportunity is mismeasured the same way. One case stays wrong even with per-pair adjustments as in bug 331311.

Test case (attached; one self-contained page with a 1.5 KB test font embedded): three lines, each one text node followed by a marker. Every glyph is 30px wide except an empty glyph with no advance that the rules swap in.

1. "x}{y": calt replaces } by the empty glyph when { follows.
   Shaped whole: 90px. WebKit: "x}" + "{y" = 60 + 60 = 120px.
2. "x)(y": a GPOS pair kern of -300 units on )(.
   Shaped whole: 105px. WebKit: "x)" + "(y" = 120px.
3. "x-y-y": calt replaces the first - by the empty glyph when "y-y" follows.
   Shaped whole: 120px. WebKit: "x-" + "y-" + "y" = 150px.
   The context reaches into the third item, so adding what shaping each pair of neighboring items together changes ("x-y-" and "y-y": nothing) still gives 150px.

Steps to reproduce:
1. Open test.html.
2. Compare each red marker with the green line, which marks where the text ends shaped whole.

Expected: each red marker starts at the green line; getBoundingClientRect().width of the three texts is 90, 105 and 120px. HarfBuzz and Core Text give these widths for the lines shaped whole.

Actual: the widths are 120, 120 and 150px, the sums of the pieces between break opportunities, each shaped alone. The text is still drawn shaped whole (line 1 draws as "x{y"), so each text box ends 30, 15 and 30px past its ink, and the marker follows the box. The page prints FAIL for these lines.

Also:
- With word-break: keep-all the widths are right (90, 105, 120px). A space still splits a line, though: a rule that reads across a space is mismeasured with keep-all too.
- white-space: nowrap, pre and break-spaces give the same wrong widths.
- font-kerning: none leaves lines 1 and 3 wrong (120 and 150px).
- The caret at the end of line 1's text, in a contenteditable or a textarea, is drawn 90px from its start, where the text ends as drawn, and a collapsed Range there says the same; only the box is wrong.
- Chrome 158 (Chrome for Testing 158.0.8127.18) gives 90, 105 and 120px.

So a per-item adjustment fixes line 2, and line 1 if it is taken from shaping the two items together rather than from the kerning pairs; line 3 needs the run measured as it is shaped for painting.

Where this matters: fonts that lay text out with contextual substitutions, such as a math font that typesets \frac{a}{b} from plain text in an ordinary text box. WebKit splits that formula between } and {, and lays \frac{a}{b} out about 9 characters wide, at another width than it draws it, so what follows on the line moves. Such pages set word-break: keep-all as a workaround for now.

Seen in:
- WebKit 22625.2.8.11.9 (Safari 27.2's framework, in a WKWebView), macOS 27.2.1 (26B131), Apple M4
- Playwright's WebKit 27.2 (build 2370), same numbers
```

## If a separate bug is wanted

If the WebKit folks ask for a bug of its own (bug 327579 is about CJK and
kerning), the same text works as its description, with these fields:

- Product: WebKit; Component: Layout and Rendering; Version: Safari 27;
  Hardware: Mac (Apple Silicon); OS: macOS 27.
- Title: "[IFC] Text laid out at the sum of its pieces' widths when a font's
  contextual substitutions act across a line break opportunity"
- First line instead of the comment's first paragraph: "WebKit lays a line
  out at the sum of the widths of the pieces between its line break
  opportunities, each shaped alone, but draws it shaped whole. When a font's
  rules act across a break opportunity, the line is laid out at another
  width than it is drawn. See also bug 327579 (the same for CJK kerning) and
  bug 331311."
- Attachments: the same three.

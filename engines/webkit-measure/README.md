# WebKit measures text in pieces

WebKit draws a line of text shaped whole, but lays it out at the sum of the
widths of its pieces, each shaped alone, split at line break opportunities
(between `}` and `{`, after `-`, between `)` and `(`, at a space). When a
font's rules act across such an opportunity, the line is laid out at another
width than it is drawn, and whatever follows on the line is placed by that
width. Fontlex Math hits this: WebKit lays `\frac{a}{b}` out about 9
characters wide (see Known limits in `math/README.md`).

This folder holds a small test case for it, for WebKit's bug tracker:

- `build.py` builds `measure-test.ttf`, a 1.5 KB font of box-like glyphs
  with three rules, and `test.html`, a page with that font embedded, so the
  page is the whole test case. It prints the widths HarfBuzz gives:

  | Line | Rule | Shaped whole | Pieces, each shaped alone | Pairs of pieces |
  |---|---|---|---|---|
  | `x}{y` | calt: `}` becomes an empty glyph with no advance before `{` | 90px | `x}` + `{y` = 120px | 90px |
  | `x)(y` | kern: `)(` by −300 units | 105px | `x)` + `(y` = 120px | 105px |
  | `x-y-y` | calt: the first `-` becomes that glyph before `y-y` | 120px | `x-` + `y-` + `y` = 150px | 150px |

  "Pairs of pieces" adds, for each two neighboring pieces, what shaping
  them together changes. The third line's context reaches past the next
  piece, so only measuring the line whole gets it right.
- `test.html` shows each line twice, with `word-break: normal` and
  `keep-all`, followed by a red marker, with a green line where the text
  ends shaped whole. It prints `getBoundingClientRect().width` beside the
  expected width.
- `check.py` loads the page in the system's WebKit, the one Safari uses
  (an offscreen WKWebView, through `demo/check_webkit.py`), checks the
  expected widths with Core Text, and can save a snapshot (`--shot`).
- `check.mjs` does the same in Playwright's WebKit or in Chrome.
- `side_by_side.py` puts the two snapshots into `safari-vs-chrome.png`.
- `bug-report.md` is the comment drafted for WebKit's bug 327579, with what
  to attach.

```sh
python engines/webkit-measure/build.py
python engines/webkit-measure/check.py --shot safari-webkit.png
NODE_PATH=.../node_modules CHROMIUM=".../Google Chrome for Testing" \
    node engines/webkit-measure/check.mjs chromium chrome.png    # or webkit
python engines/webkit-measure/side_by_side.py safari-vs-chrome.png \
    safari-webkit.png "WebKit ..." chrome.png "Chrome ..."
```

## Results

Measured on 2026-11-28 on macOS 27.2.1, Apple M4:

| Engine | `word-break: normal` | `word-break: keep-all` |
|---|---|---|
| WebKit 22625.2.8.11.9, Safari 27.2's (WKWebView) | 120, 120, 150px: wrong | 90, 105, 120px: right |
| Playwright's WebKit 27.2 (build 2370) | 120, 120, 150px: wrong | 90, 105, 120px: right |
| Chrome for Testing 158.0.8127.18 | 90, 105, 120px: right | 90, 105, 120px: right |

HarfBuzz and Core Text both give 90, 105 and 120px for the lines shaped
whole. In both WebKits:

- The text is drawn shaped whole: the first line draws as `x{y`.
- `white-space: nowrap`, `pre` and `break-spaces` give the same wrong
  widths, so the pieces are measured as such where the line can't wrap.
- `font-kerning: none`, the workaround in bug 327579, leaves the first and
  third lines wrong (120 and 150px).
- The caret at the end of the first line's text, in a contenteditable or
  a textarea, is drawn 90px from its start, where the text ends as drawn,
  and a collapsed range there says the same; only the box is wrong.
- `keep-all` measures whole words, but a space still splits a line: a rule
  that reads across a space (`x` hidden before ` y`, in a probe font) is
  mismeasured with `keep-all` too.

Firefox wasn't checked here: Playwright's cached Firefox build doesn't
launch with playwright-core 1.64.1.

## In WebKit's tracker

Bug 327579, "[IFC] Text shifts when inline links split CJK text (kerning
lost across InlineTextItems)", reports the same cause for CJK text and pair
kerning: each InlineTextItem is measured alone, and the line sums their
widths while painting shapes the whole run. Bug 331311 (PR 80714) is the
first step of a fix, which adds the pair kerning between neighboring items
to the second item's width. This test adds what that leaves out: GSUB
substitutions across a break opportunity, and a context that reaches past
the next item.

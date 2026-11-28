#!/usr/bin/env python3
"""Build the test font and the test page for the WebKit measuring bug.

    python engines/webkit-measure/build.py

Writes measure-test.ttf, a font of a few box-like glyphs and three rules, and
test.html, a page with the font embedded, next to this script. WebKit lays a
line out at the sum of the widths of its pieces, each shaped alone, split at
line break opportunities, while it draws the line shaped whole. Each rule
makes the whole differ from the pieces:

1. calt: `}` becomes an empty glyph with no advance when `{` follows.
2. kern: the pair `)(` is kerned by half an advance.
3. calt: `-` becomes that empty glyph when `y-y` follows, a context that
   reaches past the next piece.

The page's expected widths come from HarfBuzz, shaping each line whole.
"""

import base64
import html
import json
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.misc.timeTools import timestampFromString

HERE = Path(__file__).resolve().parent
UPEM, ADVANCE, SIZE = 1000, 600, 50     # 50px text: every glyph is 30px wide

FEATURES = """
languagesystem DFLT dflt;
lookup HIDE { sub [braceright hyphen] by hidden; } HIDE;
feature calt {
    sub braceright' lookup HIDE braceleft;
    sub hyphen' lookup HIDE y hyphen y;
} calt;
feature kern {
    pos parenright parenleft -300;
} kern;
"""

# (text, what the font does to it, the pieces WebKit measures, split where
# the line could break: after `}` before `{`, after `)` before `(`, after `-`)
CASES = [
    ("x}{y", "calt: <code>}</code> becomes an empty glyph with no advance when "
     "<code>{</code> follows, so the line draws as <code>x{y</code>.", ["x}", "{y"]),
    ("x)(y", "kern: the pair <code>)(</code> is kerned by &minus;300 units "
     "(&minus;15px).", ["x)", "(y"]),
    ("x-y-y", "calt: the first <code>-</code> becomes an empty glyph with no advance, "
     "because <code>y-y</code> follows it. The context reaches past the next piece: "
     "adding what shaping each pair of neighboring pieces together changes would "
     "still give 150px.", ["x-", "y-", "y"]),
]


def outline(*contours):
    pen = TTGlyphPen(None)
    for points in contours:
        pen.moveTo(points[0])
        for p in points[1:]:
            pen.lineTo(p)
        pen.closePath()
    return pen.glyph()


def box(x0, y0, x1, y1, hole=False):
    points = [(x0, y0), (x0, y1), (x1, y1), (x1, y0)]   # clockwise: filled
    return points[::-1] if hole else points


def build_font(path):
    glyphs = {
        ".notdef": outline(box(50, 0, 550, 700), box(100, 50, 500, 650, hole=True)),
        "space": outline(),
        "x": outline(box(50, 0, 550, 500)),                                   # a filled box
        "y": outline(box(50, 0, 550, 500), box(120, 70, 480, 430, hole=True)),  # a hollow box
        "hyphen": outline(box(80, 220, 520, 300)),
        "braceleft": outline(box(250, -100, 330, 700), box(330, 620, 500, 700),
                             box(330, -100, 500, -20), box(150, 260, 250, 340)),
        "braceright": outline(box(270, -100, 350, 700), box(100, 620, 270, 700),
                              box(100, -100, 270, -20), box(350, 260, 450, 340)),
        "parenleft": outline(box(250, -100, 330, 700), box(330, 620, 480, 700), box(330, -100, 480, -20)),
        "parenright": outline(box(270, -100, 350, 700), box(120, 620, 270, 700), box(120, -100, 270, -20)),
        "hidden": outline(),
    }
    fb = FontBuilder(UPEM, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap({ord(c): g for c, g in {" ": "space", "x": "x", "y": "y", "-": "hyphen",
                                                  "{": "braceleft", "}": "braceright",
                                                  "(": "parenleft", ")": "parenright"}.items()})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({g: (0 if g == "hidden" else ADVANCE, 0) for g in glyphs})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "WebKit Measure Test", "styleName": "Regular",
                       "uniqueFontIdentifier": "WebKitMeasureTest-Regular",
                       "psName": "WebKitMeasureTest-Regular", "version": "Version 1.000"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, sTypoLineGap=0, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    addOpenTypeFeaturesFromString(fb.font, FEATURES)
    # fixed dates, so the same source gives the same bytes
    fb.font["head"].created = fb.font["head"].modified = timestampFromString("Sat Nov 28 00:00:00 2026")
    fb.font.recalcTimestamp = False
    fb.save(path)


def width(font, text):
    """Advance of text shaped whole, in px at SIZE."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": True, "calt": True})
    return sum(p.x_advance for p in buf.glyph_positions) * SIZE / UPEM


def measures(font, text, pieces):
    assert "".join(pieces) == text
    whole = width(font, text)
    summed = sum(width(font, p) for p in pieces)
    # what adding each pair of neighboring pieces' shaping difference gives
    paired = summed + sum(width(font, a + b) - width(font, a) - width(font, b)
                          for a, b in zip(pieces, pieces[1:]))
    return {"text": text, "pieces": pieces, "widths": [width(font, p) for p in pieces],
            "whole": whole, "summed": summed, "paired": paired}


PAGE = """<!doctype html>
<meta charset="utf-8">
<title>Text width across line break opportunities</title>
<style>
@font-face {{ font-family: "WebKit Measure Test"; src: url(data:font/ttf;base64,{font}); }}
body {{ font: 15px/1.4 -apple-system, system-ui, sans-serif; margin: 20px; max-width: 46em; }}
h1 {{ font-size: 18px; }} h2 {{ font-size: 15px; margin: 22px 0 4px; }}
p {{ margin: 4px 0; }}
.line {{ position: relative; margin: 10px 0 10px 150px; font: 50px/1 "WebKit Measure Test"; }}
.line::before {{ content: attr(data-label); position: absolute; right: 100%; margin-right: 12px;
  top: 16px; font: 13px -apple-system, system-ui, sans-serif; white-space: nowrap; }}
.text {{ background: #cfe3ff; }}
.marker {{ display: inline-block; width: 4px; height: 50px; background: #e00; vertical-align: top; }}
.expected {{ position: absolute; top: -6px; height: 62px; width: 2px; background: #080; }}
.keep-all .text {{ word-break: keep-all; }}
output {{ font: 13px -apple-system, system-ui, sans-serif; margin-left: 12px; vertical-align: 18px; white-space: nowrap; }}
.wrong {{ color: #c00; font-weight: 600; }}
#summary {{ font-weight: 600; }} #results {{ white-space: pre-wrap; }}
</style>
<h1>Text width across line break opportunities</h1>
<p>Each line below is one text node in a small test font, followed by a red marker.
The blue background is the text&rsquo;s layout box. The green line is where the text
ends when shaped whole (HarfBuzz and Core Text agree), so the red marker should start
at the green line. The font&rsquo;s rules apply across line break opportunities, so a
browser that measures each piece between them alone, and adds the widths up, lays the
line out wider than it draws it.</p>
<p>In the font, <code>x</code> is a filled box, <code>y</code> a hollow one; every glyph
is 30px wide except the empty one the rules swap in.</p>
<p id="summary"></p>
{cases}
<h2>Results</h2>
<pre id="results"></pre>
<script>
const CASES = {data};
function measure() {{
  const out = [];
  for (const [i, c] of CASES.entries()) {{
    for (const mode of ["normal", "keep-all"]) {{
      const line = document.getElementById(`c${{i}}-${{mode}}`);
      const w = line.querySelector(".text").getBoundingClientRect().width;
      const ok = Math.abs(w - c.whole) < 0.5;
      const pieces = c.pieces.map((p, j) => `${{p}} ${{c.widths[j]}}`).join(" + ");
      line.querySelector("output").innerHTML = `width ${{w}}px, expected ${{c.whole}}px` +
        (ok ? "" : ` <span class="wrong">&#x2717; pieces: ${{pieces}}</span>`);
      out.push({{text: c.text, mode, width: w, expected: c.whole, summed: c.summed, paired: c.paired, ok}});
    }}
  }}
  const bad = out.filter(r => !r.ok).length;
  document.getElementById("summary").textContent = bad ?
    `FAIL: ${{bad}} of ${{out.length}} lines are laid out at another width than they are drawn.` :
    `PASS: all ${{out.length}} lines are laid out at the width they are drawn.`;
  document.getElementById("results").textContent = navigator.userAgent + "\\n" +
    out.map(r => `${{r.ok ? "ok  " : "FAIL"}} ${{r.mode.padEnd(8)}} ${{r.text.padEnd(6)}} width ${{r.width}}, expected ${{r.expected}}`).join("\\n");
  return out;
}}
document.fonts.ready.then(measure);
</script>
"""

CASE = """<h2>{n}. <code>{text}</code></h2>
<p>{what}</p>
<div class="line" id="c{i}-normal" data-label="word-break: normal"><span class="text">{text}</span><span class="marker"></span><span class="expected" style="left: {whole}px"></span><output></output></div>
<div class="line keep-all" id="c{i}-keep-all" data-label="word-break: keep-all"><span class="text">{text}</span><span class="marker"></span><span class="expected" style="left: {whole}px"></span><output></output></div>
"""


def main():
    ttf = HERE / "measure-test.ttf"
    build_font(ttf)
    data = ttf.read_bytes()
    font = hb.Font(hb.Face(hb.Blob(data)))
    rows = [measures(font, text, pieces) for text, _, pieces in CASES]
    cases = "".join(CASE.format(n=i + 1, i=i, text=html.escape(r["text"]), what=what, whole=r["whole"])
                    for i, (r, (_, what, _)) in enumerate(zip(rows, CASES)))
    page = PAGE.format(font=base64.b64encode(data).decode(), cases=cases, data=json.dumps(rows))
    (HERE / "test.html").write_text(page)
    print(f"{ttf.name}: {len(data)} bytes; test.html: {len(page)} bytes")
    print(f"{'text':8} {'whole':>6} {'pieces':>7} {'pairs':>6}   (px at {SIZE}px, HarfBuzz {hb.__version__})")
    for r in rows:
        print(f"{r['text']:8} {r['whole']:6g} {r['summed']:7g} {r['paired']:6g}   {' + '.join(r['pieces'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

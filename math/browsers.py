#!/usr/bin/env python3
"""Check a math font in real browsers, by screenshot.

    python math/browsers.py pages OUT [--relaxed] [--n 300]
    node math/browsers.mjs OUT chromium|firefox|webkit    # SLICE=4000: wide pages in slices (Chromium)
    python math/browsers.py compare OUT chromium|firefox|webkit [--summary FILE]

`pages` writes pages that draw each line twice in one place: as text in the
font, and as the font's outlines placed where HarfBuzz places them (an SVG).
browsers.mjs screenshots each page showing one, then the other, and types
lines into the demo page key by key and sets the same lines at once.
`compare` then finds, for each line, pixels that differ by more than 2 px (at
100 px per em; the layout's smallest step is 3 px), whether the browser laid
the line out as wide as HarfBuzz's advances (whatever follows on the line
goes by that width), and whether typing ended where setting the text did. It
exits with status 1 on a difference, apart from lines that mix Greek and
Latin letters: Chrome and Firefox shape those in separate runs, so a
construct across them stays as its characters (a known limit). Nor does a
line at HarfBuzz's width with at most 2 pixels off count: where two outlines
nearly touch, a browser's antialiasing can fill the pixel between them that
the outlines leave white, while a glyph out of place by the layout's
smallest step differs along each of its edges.
`--summary` appends a Markdown report to FILE (CI's job summary): every line
that differs, known or not, and how.
The fonts come from build/; the outlines need only HarfBuzz, so the check
runs wherever a browser does.
"""

import argparse
import base64
import json
import re
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import samples  # noqa: E402

PX, ROW, TOP = 100, 480, 280        # px per em, row height, baseline in a row
PER_PAGE = 25
R = 2                               # px of tolerance
SPECK = 2                           # at most this many pixels off, at the right width: antialiasing

TYPED = {
    False: ["x=\\frac{a+b}{c}", "\\sqrt{x^2+1}", "e^{i\\pi}+1=0", "\\frac{1}{1+\\frac{1}{x}}",
            "\\left(\\frac{1}{2}\\right)^n\\le\\sin\\,x"],
    True: ["(a+b)/(c+d)", "x^2", "sqrt(x^2+1)", "x=(-b+-sqrt(b^2-4ac))/(2a)", "1/(1+1/x)"],
}


def lines(relaxed, n):
    if relaxed:
        extra = ["a b", "x^2 + y^2 = z^2", "(a+b)/(c+d)", "αβγ x", "1/2 c d", "e^(iπ) + 1 = 0",
                 "x=(-b+-sqrt(b^2-4ac))/(2a)", "sqrt(a b_x", "x_(a b)^2 c", "and/or w/o 10/23/2026"]
        return [x for x in samples.RELAXED_EDGES + samples.relaxed_lines(n, seed=21) + extra if x]
    extra = ["a b", "x^2 + y^2 = z^2", "\\alpha + \\beta", "αβγ x", "\\frac{a}{b} c d", "e^{i\\pi} + 1 = 0",
             "\\sqrt{a b_x", "x_{a b}^2 c"]
    return [x for x in samples.EDGES + samples.lines(n, seed=21) + extra if x]


def pages(args):
    name = "Fontlex-RelaxedMath" if args.relaxed else "Fontlex-Math"
    ttf = HERE.parent / "build" / f"{name}.ttf"
    data = ttf.read_bytes()
    font = TTFont(ttf)
    glyphs, order = font.getGlyphSet(), font.getGlyphOrder()
    shaper = hb.Font(hb.Face(hb.Blob(data)))
    woff2 = base64.b64encode(ttf.with_suffix(".woff2").read_bytes()).decode()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    todo = lines(args.relaxed, args.n)
    index = {"font": "Fontlex Relaxed Math" if args.relaxed else "Fontlex Math",
             "row": ROW, "px": PX, "pages": [], "typed": TYPED[args.relaxed],
             "demo": str(HERE / ("relaxed.html" if args.relaxed else "demo.html"))}
    for p in range(0, len(todo), PER_PAGE):
        rows, meta = [], []
        for i, line in enumerate(todo[p:p + PER_PAGE]):
            buf = hb.Buffer()
            buf.add_str(line)
            buf.guess_segment_properties()
            hb.shape(shaper, buf, {"calt": True})
            pen = SVGPathPen(glyphs)
            x = 0
            for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
                glyphs[order[info.codepoint]].draw(
                    TransformPen(pen, (1, 0, 0, -1, x + pos.x_offset, -pos.y_offset)))
                x += pos.x_advance
            y = i * ROW + TOP
            text = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            rows.append(f'<div class=t style="top:{y}px"><i class=b></i>{text}</div>'
                        f'<svg class=r style="top:{y - 1000}px" width="{x * PX / 1000 + 40}" height="2000">'
                        f'<path transform="translate(20 1000) scale({PX / 1000})" d="{pen.getCommands()}"/></svg>')
            meta.append({"line": line, "top": i * ROW, "width": x})
        page = out / f"page{len(index['pages'])}.html"
        page.write_text(f"""<!doctype html><meta charset=utf-8><style>
@font-face{{font-family:M;src:url(data:font/woff2;base64,{woff2})}}
body{{margin:0;background:#fff;position:relative;height:{len(meta) * ROW}px}}
.t{{position:absolute;left:20px;font:{PX}px M;white-space:pre;word-break:keep-all;color:#000}}
.b{{display:inline-block;width:0;height:0}}
.r{{position:absolute;left:0;overflow:visible}}
body.text .r, body.ref .t{{visibility:hidden}}</style><body>{''.join(rows)}
<script>function align(){{const ts=document.querySelectorAll('.t'),rs=document.querySelectorAll('.r');
ts.forEach((t,i)=>{{const b=t.querySelector('.b').getBoundingClientRect().top+scrollY;rs[i].style.top=(b-1000)+'px'}})}}
</script></body>""", encoding="utf-8")
        index["pages"].append({"page": str(page.resolve()), "rows": meta})
    (out / "index.json").write_text(json.dumps(index), encoding="utf-8")
    print(f"{len(todo)} lines on {len(index['pages'])} pages in {out}")


def compare(args):
    from PIL import Image, ImageChops
    Image.MAX_IMAGE_PIXELS = None
    out = Path(args.out)
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))

    def spread(im, pick):
        """Each pixel's lightest (pick = lighter) or darkest (darker) within R px, by shifting."""
        for dx, dy in ((1, 0), (0, 1)):
            base = im
            for d in range(1, R + 1):
                im = pick(pick(im, ImageChops.offset(base, d * dx, d * dy)),
                          ImageChops.offset(base, -d * dx, -d * dy))
        return im

    def missing(a, b):
        """Pixels of a with no pixel of b within R px that is within 128 levels of it. For a
        light pixel that means none as light as a - 128, for a dark one none as dark as a + 128."""
        too_dark = ImageChops.subtract(a, spread(b, ImageChops.lighter), 1.0, -128)
        too_light = ImageChops.subtract(spread(b, ImageChops.darker), a, 1.0, -128)
        return ImageChops.lighter(too_dark, too_light).point(lambda v: 255 if v else 0)

    def shot(page, c):
        """The page's screenshot, stitched from slices if browsers.mjs took it in slices (SLICE)."""
        path = Path(page.replace(".html", f".{args.browser}.{c}.png"))
        parts = path.with_suffix(".slices.json")
        if parts.exists():
            meta = json.loads(parts.read_text(encoding="utf-8"))
            slices = [Image.open(s).convert("L") for s in meta["slices"]]
            scale = slices[0].height / meta["height"]          # device pixels per CSS pixel
            whole = Image.new("L", (round(meta["width"] * scale), slices[0].height), 255)
            x = 0
            for s in slices:
                whole.paste(s, (x, 0))
                x += s.width
            return whole
        return Image.open(path).convert("L")

    path = out / f"widths.{args.browser}.json"
    widths = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    total, bad, wide = 0, [], []
    for pn, pg in enumerate(index["pages"]):
        text, ref = (shot(pg["page"], c) for c in ("text", "ref"))
        w, h = min(text.width, ref.width), min(text.height, ref.height)
        text, ref = text.crop((0, 0, w, h)), ref.crop((0, 0, w, h))
        diff = ImageChops.lighter(missing(text, ref), missing(ref, text))
        for rn, row in enumerate(pg["rows"]):
            if widths and abs(off := widths[pn][rn] - row["width"] * index["px"] / 1000) >= 1:
                wide.append((round(off), row["line"]))
            box = (0, row["top"], min(w, int(row["width"] * index["px"] / 1000) + 80), row["top"] + index["row"])
            n = diff.crop(box).histogram()[255]
            total += 1
            if n:
                bad.append((n, row["line"]))
                # the text above HarfBuzz's outlines, for a look at what went wrong
                pair = Image.new("L", (box[2], 2 * index["row"]), 255)
                pair.paste(text.crop(box), (0, 0))
                pair.paste(ref.crop(box), (0, index["row"]))
                (out / "diffs").mkdir(exist_ok=True)
                pair.save(out / "diffs" / f"{args.browser}-{len(bad)}.png")
    def greek(line):
        return any("Ͱ" <= ch <= "Ͽ" for ch in line)

    known = [b for b in bad if greek(b[1])]
    specks = [b for b in bad if b not in known and b[0] <= SPECK and b[1] not in {w[1] for w in wide}]
    unknown = [b for b in bad if b not in known and b not in specks]
    print(f"{args.browser}: {total} lines, {total - len(bad)} the same as HarfBuzz's layout; "
          f"{len(known)} differ that mix Greek and Latin (a known limit in Chrome and Firefox), "
          + (f"{len(specks)} by {SPECK} pixels or fewer (antialiasing where outlines nearly touch), " if specks else "")
          + f"{len(unknown)} other")
    for diff, line in sorted(bad, reverse=True)[:15]:
        print(f"   {diff:7} px  {line!r}")
    spaced = []
    if widths:
        # WebKit measures a line word by word (even with word-break: keep-all), so where the
        # font reads across a space, the width it lays the line out at isn't what it draws
        spaced = [w for w in wide if not greek(w[1]) and args.browser == "webkit" and " " in w[1].strip()]
        odd = [w for w in wide if not greek(w[1]) and w not in spaced]
        unknown += odd
        print(f"{args.browser}: {total - len(wide)} lines laid out as wide as HarfBuzz's advances; "
              f"of the others, {len(wide) - len(spaced) - len(odd)} mix Greek and Latin, "
              + (f"{len(spaced)} have a space inside (WebKit measures words apart), " if args.browser == "webkit" else "")
              + f"{len(odd)} other")
        for off, line in sorted(odd, key=lambda w: -abs(w[0]))[:15]:
            print(f"   {off:+7} px  {line!r}")
    # the text box without its outer 16 px: the frame's rounded corners and the resize grip are
    # repainted now and then (as on Windows when the demo flips font-kerning); the text starts inside
    shots = {}
    for m in ("typed", "fresh", "kerning"):
        im = Image.open(out / f"type.{args.browser}.{m}.png").convert("RGB")
        shots[m] = im.crop((16, 16, im.width - 16, im.height - 16))

    def differ(a, b):
        if shots[a].size != shots[b].size:
            return f"sizes {shots[a].size} and {shots[b].size}"
        d = ImageChops.difference(shots[a], shots[b])
        return d.getbbox() and f"{sum(d.convert('L').point(lambda v: 255 if v else 0).histogram()[255:])} px in {d.getbbox()}"

    same = not differ("typed", "fresh")
    print(f"{args.browser}: typing key by key {'ends with the same pixels as' if same else 'DIFFERS from'} "
          f"setting the text at once {'' if same else '(' + differ('typed', 'fresh') + ')'}")
    if not same:
        print(f"   typed vs set at once with font-kerning: normal: {differ('typed', 'kerning') or 'the same'}; "
              f"set at once, font-kerning normal vs auto: {differ('kerning', 'fresh') or 'the same'}")
    if args.summary:
        version = out / f"version.{args.browser}.txt"       # browsers.mjs writes it
        name = {"chromium": "Chromium", "firefox": "Firefox", "webkit": "WebKit"}.get(args.browser, args.browser)
        title = f"{index.get('font', out.name)} in {name}"
        if version.exists():                                # "160.0.8195.19", "firefox/163.0b3"
            title += " " + version.read_text(encoding="utf-8").strip().removeprefix(f"{args.browser}/")
        typing = ("typing key by key ends with the same pixels as setting the text at once" if same else
                  f"**typing key by key differs from setting the text at once** ({differ('typed', 'fresh')})")
        summary(args.summary, title, total, bad, wide, spaced, greek, typing)
    sys.exit(0 if same and not unknown else 1)


def code(s):
    """s as a Markdown code span that a table cell can hold."""
    fence = "`" * (1 + max(map(len, re.findall("`+", s)), default=0))
    pad = " " if s[:1] == "`" or s[-1:] == "`" else ""
    return fence + pad + s.replace("|", "\\|") + pad + fence


def summary(path, title, total, bad, wide, spaced, greek, typing):
    """Append a Markdown report to path: each line that differs, by its pixels or its
    width, and whether that is a known difference (as compare's exit status has it)."""
    rows = {}
    for n, line in bad:
        rows.setdefault(line, {})["px"] = n
    for off, line in wide:
        rows.setdefault(line, {})["width"] = off
    for line, r in rows.items():
        r["known"] = ("mixes Greek and Latin (two runs in Chrome and Firefox)" if greek(line) else
                      "antialiasing where outlines nearly touch" if "width" not in r and r["px"] <= SPECK else
                      "a space inside (WebKit measures words apart)" if "px" not in r and (r["width"], line) in spaced
                      else "")
    new = [line for line, r in rows.items() if not r["known"]]
    known = [line for line, r in rows.items() if r["known"]]

    def table(lines):
        out = ["| Pixels off | Width off | Line | Known difference |", "|---:|---:|---|---|"]
        for line in sorted(lines, key=lambda x: (-rows[x].get("px", 0), -abs(rows[x].get("width", 0)))):
            r = rows[line]
            out.append(f"| {r.get('px', '')} | {format(r['width'], '+') + ' px' if 'width' in r else ''} "
                       f"| {code(line)} | {r['known'] or '**no**'} |")
        return "\n".join(out) + "\n\n"

    text = (f"### {title}\n\n{total} lines: {total - len(rows)} drawn and laid out as HarfBuzz has them, "
            f"{len(known)} differ in known ways, {len(new)} otherwise; {typing}. Pixels off: pixels with none "
            f"like them within {R} px in the other drawing; width off: the browser's width less HarfBuzz's "
            f"advances.\n\n")
    if new:
        text += "Lines that differ beyond the known differences (math/README.md):\n\n" + table(new)
    if known:
        text += (f"<details><summary>{len(known)} known differences (math/README.md)</summary>\n\n"
                 + table(known) + "</details>\n\n")
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)


def main():
    sys.stdout.reconfigure(encoding="utf-8")    # lines with Greek letters, on Windows too
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pages")
    p.add_argument("out")
    p.add_argument("--relaxed", action="store_true")
    p.add_argument("--n", type=int, default=300, help="random lines besides the edge cases")
    c = sub.add_parser("compare")
    c.add_argument("out")
    c.add_argument("browser")
    c.add_argument("--summary", help="append a Markdown report of the lines that differ to this file")
    args = ap.parse_args()
    pages(args) if args.cmd == "pages" else compare(args)


if __name__ == "__main__":
    main()

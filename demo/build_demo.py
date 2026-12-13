#!/usr/bin/env python3
"""Build the self-contained demo page from a spec and its compiled font.

    python demo/build_demo.py specs/python.yaml --base Font.ttf --out demo/fontlex-demo.html

The page's sample code comes from demo/samples/<spec name>.yaml (`file`,
`sample`, `oneliner`); everything else comes from the spec and the compiled
font. Compiler options (--unicodes, --unify-scripts) are passed through.
"""

import argparse
import base64
import html
import io
import json
import re
import sys
from pathlib import Path

import yaml
from fontTools import subset

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fontlex import BRACKET_SETS, START_SUFFIX, SUFFIX, compile_font, load_spec  # noqa: E402
from test_fontlex import verify  # noqa: E402


def fea_excerpts(spec, res, cmap):
    """Real rules from the generated feature file, for the "how" section."""
    lines = res.fea.splitlines()
    body = lines[lines.index("lookup LEX {") + 1:lines.index("} LEX;")]
    # One context rule per source state, for variety, then the fallbacks.
    context, seen = [], set()
    for line in body:
        if line.startswith("  sub @S_"):
            state = line.split()[1]
            if state not in seen:
                seen.add(state)
                context.append(line)
    fallbacks = [line for line in body if line.startswith("  sub @C_")]
    lex = ("lookup LEX {\n  …\n" + "\n".join(context[:5]) + "\n  …\n  # fallbacks: the start state's row\n"
           + "\n".join(fallbacks[:3]) + "\n  …\n} LEX;")

    if "lookup WORDS {" not in lines:
        return lex, None, None
    usable = {}
    for sname, words in spec.word_sets:
        for w in words:
            if w not in res.stats["skipped_words"]:
                usable.setdefault(w, sname)
    ws = spec.word_state

    def word_line(word):
        glyphs = [f"\\{cmap[ord(word[0])]}{START_SUFFIX}{ws}"]
        glyphs += [f"\\{cmap[ord(c)]}{SUFFIX}{ws}" for c in word[1:]]
        line = "  sub " + " ".join(glyphs) + f"' lookup W_{usable[word]};"
        assert "# " + line in lines, word
        return line

    # A short word that starts a longer one shows why longer words go first.
    pairs = [(long, short) for long in usable for short in usable
             if long != short and long.startswith(short)]
    long, short = max(pairs, key=lambda p: (len(p[0]), p)) if pairs else (max(usable, key=len), None)

    def shorten(line):
        return re.sub(r"\[[^\]]{40,}\]", "[…]", line)

    start = lines.index("lookup START {")
    words = lines.index("lookup WORDS {")
    shown = lines[start:start + 4] + [lines[words], shorten(lines[words + 1]), "  …", word_line(long)]
    if short:
        shown += ["  …", word_line(short)]
    return lex, "\n".join(shown + ["} WORDS;"]), (long, short)


def bracket_parts(spec, checks):
    """The page's bracket switches and text, if the spec has brackets."""
    b = spec.brackets
    if not b:
        return {k: "" for k in ("{{BRACKET_SWITCHES}}", "{{BRACKET_OFF_NOTE}}", "{{BRACKET_NOTE}}",
                                "{{BRACKET_CHECKED}}", "{{BRACKET_STEP}}", "{{BRACKET_LIMIT}}")} | {
            "{{BRACKET_SETS_JSON}}": "{}"}
    (depth, depth_name), (unmatched, unmatched_name) = BRACKET_SETS["depth"], BRACKET_SETS["unmatched"]
    pairs = " ".join(f"<code>{html.escape(o + c)}</code>" for o, c in b.pairs)
    nested_pass, nested_total = checks["harfbuzz: brackets, nested lines"]
    return {
        "{{BRACKET_SWITCHES}}": (
            f'\n        <label for="bk-depth"><input type="checkbox" id="bk-depth" checked> {depth_name}</label>'
            f'\n        <label for="bk-unmatched"><input type="checkbox" id="bk-unmatched"> {unmatched_name}</label>'),
        "{{BRACKET_OFF_NOTE}}": " (and the bracket sets, which run on what the lexer drew)",
        "{{BRACKET_NOTE}}": (
            f" <b>{depth_name}</b> is the font's stylistic set <code>{depth}</code>: brackets ({pairs}) take "
            f"{len(b.depth)} colors in turn by how deeply they nest on the line. <b>{unmatched_name}</b> is "
            f"<code>{unmatched}</code>: a bracket with no partner on its line turns red. It's off at first, "
            "since a block that spans lines leaves an opener and a closer unpaired on their own lines; "
            "try it in the one-line input. Brackets in strings and comments don't count."),
        "{{BRACKET_CHECKED}}": (
            f" With both bracket sets on, {nested_total:,} random lines of nested brackets, some with a "
            f"bracket dropped, added or of the wrong kind, were checked the same way: {nested_pass:,} "
            "matched."),
        "{{BRACKET_STEP}}": f"""
      <div class="step"><b>5</b><div>
        <p>Brackets need no new state in the lexer. Where it drew a bracket as code, a substitution swaps
        in a temporary mark, and the next lookups see only those marks, skipping every other glyph.
        Each of {b.rounds} identical lookups pairs every opener with the closer of its kind right after
        it among the brackets not yet paired. Paired brackets leave the view, so round <i>k</i> pairs
        brackets with <i>k</i> - 1 levels of pairs inside them. Whatever is left unpaired has no partner on
        the line, opener or closer, and <code>(</code> next to <code>]</code> never pairs, so kinds come
        free. One more left-to-right pass over the paired brackets counts their depth modulo
        {len(b.depth)}, which is all the colors need: each bracket's copy records the count after
        it.</p>
      </div></div>""",
        "{{BRACKET_LIMIT}}": (
            f"\n      <li>Brackets pair up within one shaping run too, so within a line. Pairs nested more "
            f"than {b.rounds} deep on one line count as unpaired.</li>"),
        "{{BRACKET_SETS_JSON}}": json.dumps({"bk-depth": depth, "bk-unmatched": unmatched}),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--sample", help="page content (default: demo/samples/<spec name>.yaml)")
    ap.add_argument("--fuzz", type=int, default=20000, help="number of random cases to verify")
    ap.add_argument("--unicodes", help="passed to the compiler")
    ap.add_argument("--unify-scripts", action="store_true", help="passed to the compiler")
    args = ap.parse_args()

    spec = load_spec(args.spec)
    content = yaml.safe_load(Path(args.sample or ROOT / "demo" / "samples" / f"{Path(args.spec).stem}.yaml")
                             .read_text())
    unicodes = subset.parse_unicodes(args.unicodes) if args.unicodes else None
    res = compile_font(spec, args.base, unify_scripts=args.unify_scripts, unicodes=unicodes)
    buf = io.BytesIO()
    res.font.save(buf)
    # The page reports these numbers, so they come from checking this font.
    checks = verify(spec, buf.getvalue(), args.base, n=args.fuzz, unify_scripts=args.unify_scripts)
    fuzz_pass, fuzz_total = checks["harfbuzz: random cases"]
    res.font.flavor = "woff2"
    buf = io.BytesIO()
    res.font.save(buf)
    woff2 = buf.getvalue()

    theme_names = [t for t, _ in spec.themes]
    themes = dict(spec.themes)
    light, dark = themes.get("light", {}), themes.get("dark", {})
    toks = res.stats["tokens"]

    def tok_css(theme):
        return " ".join(f"--t-{t}: {theme.get(t, '#888888')};" for t in toks)

    # Transition table: rows = previous state, cols = class.
    delta = spec.table()
    cols = spec.class_names
    order = [spec.start] + [s for s in spec.states if s != spec.start]
    rows = []
    head = "<tr><th>after \\ next</th>" + "".join(f"<th>{html.escape(c)}</th>" for c in cols) + "</tr>"
    for s in order:
        cells = []
        for c in cols:
            t = delta[s][c]
            tok = spec.token(t)
            style = f' style="--c: var(--t-{tok})"' if tok in toks else ""
            same = s != spec.start and t == delta[spec.start][c]
            cls = ' class="same"' if same else ""
            cells.append(f"<td{cls}><span class=\"t\"{style}>{html.escape(t)}</span></td>")
        label = f"{s} (start)" if s == spec.start else s
        rows.append(f"<tr{' class=\"start\"' if s == spec.start else ''}><th>{html.escape(label)}</th>{''.join(cells)}</tr>")
    table = f"<table><thead>{head}</thead><tbody>{''.join(rows)}</tbody></table>"

    cmap = res.font.getBestCmap()
    fea_lex, fea_words, word_pair = fea_excerpts(spec, res, cmap)
    if word_pair and word_pair[1]:
        long, short = (html.escape(w) for w in word_pair)
        words_note = ("The first letter of every identifier is marked, and a word's rule runs from that "
                      f"letter to the identifier's last, so <code>{short}</code> can't match inside "
                      f"<code>{short}land</code>; a last pass spreads the color back over the word. "
                      f"Longer words go first, so <code>{long}</code> isn't read as <code>{short}</code>:")
    else:
        words_note = ("The first letter of every identifier is marked, and a word's rule runs from that "
                      "letter to the identifier's last, so a word can't match inside a longer one:")
    # A colored copy of a non-letter glyph, to name in the text.
    example = next(name for name, info in res.glyphmap.items()
                   if not info["set"] and spec.token(info["state"]) in toks and len(info["base"]) > 1)

    legend = " ".join(f'<span style="--c: var(--t-{t})">{t}</span>' for t in toks)
    tokens_json = json.dumps([{"name": t, "light": light.get(t, "#888888"), "dark": dark.get(t, "#888888")}
                              for t in toks])
    lang = spec.name.removeprefix("Fontlex ").strip() or spec.name

    st = res.stats
    bk = bracket_parts(spec, checks)
    page = (ROOT / "demo" / "template.html").read_text()
    repl = {
        "{{FONT_B64}}": base64.b64encode(woff2).decode(),
        "{{FAMILY}}": html.escape(spec.name),
        "{{LANG}}": html.escape(lang),
        "{{FILE}}": html.escape(content["file"]),
        "{{ONELINER}}": html.escape(content["oneliner"]),
        "{{PALETTE_LIGHT}}": str(theme_names.index("light") if "light" in theme_names else 0),
        "{{PALETTE_DARK}}": str(theme_names.index("dark") if "dark" in theme_names else 0),
        "{{TOKENS_LIGHT}}": tok_css(light),
        "{{TOKENS_DARK}}": tok_css(dark),
        "{{SAMPLE}}": html.escape(content["sample"]),
        "{{LEGEND}}": legend,
        "{{N_STATES}}": str(st["states"]),
        "{{N_CLASSES}}": str(st["classes"]),
        "{{N_RULES}}": str(st["lex_rules"]),
        "{{N_DROPPED}}": str(st["lex_rules_dropped"]),
        "{{N_WORDS}}": str(st["words"]),
        "{{N_GLYPHS}}": f"{st['variant_glyphs']:,}",
        "{{WOFF2_KB}}": str(round(len(woff2) / 1024)),
        "{{N_FUZZ}}": f"{fuzz_total:,}",
        "{{N_FUZZ_PASS}}": f"{fuzz_pass:,}",
        "{{TABLE}}": table,
        "{{VARIANT_EXAMPLE}}": html.escape(example),
        "{{FEA_LEX}}": html.escape(fea_lex),
        "{{WORDS_NOTE}}": words_note,
        "{{FEA_WORDS}}": html.escape(fea_words or ""),
        "{{TOKENS_JSON}}": tokens_json,
        **bk,
    }
    for k, v in repl.items():
        page = page.replace(k, v)
    assert "{{" not in page, "unfilled placeholder"
    Path(args.out).write_text(page)
    print(f"wrote {args.out} ({len(page) // 1024} KB)")
    failed = [label for label, (passed, total) in checks.items() if passed != total]
    if failed:
        print("checks failed: " + ", ".join(failed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

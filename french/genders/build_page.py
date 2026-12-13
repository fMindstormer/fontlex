#!/usr/bin/env python3
"""Build the Fontlex French Genders demo page: a text box in the font, a
legend, how it decides, and how accurate it is.

    python french/genders/build_page.py --font build/Fontlex-French-Genders.ttf --out french/genders/demo.html

The accuracy table comes from scores.tsv, which evaluate.py --out writes
from the treebanks, so the page builds without downloading anything.
"""

import argparse
import html
import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate  # noqa: E402  (first: it imports verify before gfont puts other verify.py files on the path)
import gfont  # noqa: E402
from demo import pages  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402

SAMPLE = (HERE / "sample.txt").read_text(encoding="utf-8").strip()

PAGE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fontlex French Genders: noun genders in any text box</title>
<style>
{{STYLE}}
textarea#code { min-height: 21rem; font-family: "Fontlex French Genders", system-ui, sans-serif; font-size: 1.2rem;
  line-height: 1.8; white-space: pre-wrap; }
.legend { display: flex; gap: 1.25rem; margin: .75rem 0 0; font-size: .9rem; color: var(--muted); flex-wrap: wrap; }
.legend b { font-weight: 600; }
.masc { color: var(--masc); } .fem { color: var(--fem); }
</style>
<main>
  <h1>Fontlex French Genders</h1>
  <p class="lede">The box below is a plain text box. The font colors each French noun by its gender,
  <b class="masc">le</b> blue and <b class="fem">la</b> red, so you see it where the text hides it:
  <i>l'arbre</i>, <i>l'eau</i>, <i>les maisons</i>. Edit the text, or paste your own.</p>

  {{EDITOR}}
  <p class="legend"><span><b class="masc">blue</b> masculine (le, un)</span>
  <span><b class="fem">red</b> feminine (la, une)</span>
  <span>uncolored: not a noun, or the font isn't sure</span></p>

  <h2>How it decides</h2>
  <ul>
    <li>It colors words written in lowercase letters only: in French a capital usually starts a name
    (<i>Paris</i>, <i>Pierre</i>), and many names are also nouns.</li>
    <li>{{N_WORDS}} words that are nearly always nouns of one gender, and {{N_COMPOUNDS}} compounds such as
    <i>week-end</i>, are colored wherever they stand.</li>
    <li>{{N_CONTEXT}} words that are often something else (<i>la porte</i>, <i>il porte</i>; <i>l'été</i>,
    <i>il a été</i>) or have two genders (<i>le tour</i>, <i>la tour</i>; <i>un élève</i>, <i>une élève</i>)
    take their color from a determiner right before them: <i>le</i>, <i>un</i>, <i>ce</i>, <i>du</i>,
    <i>au</i> make them blue, <i>la</i>, <i>une</i>, <i>cette</i>, <i>sa</i> red. After <i>l'</i>,
    <i>les</i>, <i>des</i> or <i>ses</i>, which hide the gender, only a word of one gender is colored. Not
    after <i>il la</i> (<i>la</i> is a pronoun there), and not before a noun the font knows (<i>la première
    fois</i>: <i>première</i> is an adjective).</li>
    <li>The lists are learned from Lexique 3.83, a French lexicon with each word's gender and frequency,
    and from a treebank of French sentences labeled by hand (Universal Dependencies GSD).</li>
    <li>An invisible character right after a word can settle it, as in Fontlex French: U+FE00 says it is a
    noun, U+FE01 that it is a verb.</li>
    <li>Everything happens inside the font, as OpenType rules the browser's text engine runs. There is no
    script on this page doing the coloring.</li>
  </ul>

  <h2>How accurate it is</h2>
  <table>
    <tr><th>Text</th><th class="n">Nouns colored</th><th class="n">Colored correctly</th>
    <th class="n">All colored words right</th></tr>
    {{ROWS}}
  </table>
  <p class="note">"Colored correctly" compares each colored noun with the treebank's label; the last column also
  counts words that aren't nouns there but were colored, such as nouns used as adjectives (<i>des villes
  fantômes</i>). Neither test text was used to learn the lists. Measured with the font embedded in this
  page.</p>

  <h2>Limits</h2>
  <ul>
    <li>A noun of two genders (<i>la tour</i>, <i>le tour</i>), or for a person of either (<i>élève</i>,
    <i>journaliste</i>), stays uncolored unless a determiner shows which.</li>
    <li>A capitalized word is never colored, so neither is a noun that starts a sentence or a name
    (<i>l'État</i>).</li>
    <li>It colors words, not sentences: a word that is almost always a noun is colored even where it is a
    verb (<i>le canton groupe trois communes</i>).</li>
    <li>Needs an app that renders color fonts with OpenType features: current Chrome, Firefox and Safari do.</li>
  </ul>
  <p class="note">Data: Lexique 3.83 (New, Pallier et al., CC BY-SA 4.0) and Universal Dependencies French GSD
  (CC BY-SA 4.0); scored on GSD's test set and French PUD (CC BY-SA 3.0). Base font: Noto Sans (SIL Open Font
  License).</p>
</main>
{{SCRIPT}}
"""


def score_rows(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        name, sentences, nouns, colored, right, spurious = line.split("\t")
        nouns, colored, right, spurious = int(nouns), int(colored), int(right), int(spurious)
        label = f"{evaluate.NAMES.get(name, name)}, {nouns:,} nouns"
        rows.append(f"<tr><td>{html.escape(label)}</td><td class=\"n\">{colored / nouns:.1%}</td>"
                    f"<td class=\"n\">{right / colored:.2%}</td><td class=\"n\">{right / (colored + spurious):.2%}"
                    f"</td></tr>")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--font", required=True)
    ap.add_argument("--lexicon", default=str(HERE / "lexicon"))
    ap.add_argument("--scores", default=str(HERE / "scores.tsv"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    lex = gfont.Lexicon(args.lexicon)
    font = TTFont(io.BytesIO(Path(args.font).read_bytes()), recalcTimestamp=False)
    colors = {k: (gfont.PALETTES["light"][k], gfont.PALETTES["dark"][k]) for k in ("masc", "fem")}
    box = ("Gender colors", SAMPLE, 'lang="fr" aria-label="French text, colored by noun gender"')
    page = pages.page(PAGE, pages.woff2(font), gfont.FAMILY, colors, box, {
        "ROWS": "\n    ".join(score_rows(args.scores)),
        "N_WORDS": f"{len(lex.words) - len(lex.compounds):,}",
        "N_COMPOUNDS": f"{len(lex.compounds):,}",
        "N_CONTEXT": f"{len(lex.context):,}",
    })
    pages.write(args.out, page)


if __name__ == "__main__":
    main()

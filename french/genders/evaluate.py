#!/usr/bin/env python3
"""Score Fontlex French Genders against gender-annotated treebanks.

    python french/genders/evaluate.py build/Fontlex-French-Genders.ttf \\
        french/data/gsd/fr_gsd-ud-test.conllu french/data/pud/fr_pud-ud-test.conllu \\
        [--shaper coretext] [--errors 20] [--out french/genders/scores.tsv]

Shapes every sentence through the font and reads the color of each token's
last letter (for l'été that is été, for week-end the end of the compound),
then compares it with the treebank's noun gender, as german/evaluate.py
does. Every sentence is also checked against verify.expected(), the font's
reference model. --shaper model scores the model alone, without a font
(for tuning learn.py). --out writes the counts demo/build_page.py shows.
"""

import argparse
import collections
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify  # noqa: E402  (first: gfont puts markdown/ and english/, with their own verify.py, on the path)
import gfont  # noqa: E402
import test_fontlex  # noqa: E402

GENDERS = {"Masc": "m", "Fem": "f"}
NAMES = {"fr_gsd-ud-test.conllu": "GSD test: news, blogs, reviews, Wikipedia (same source as the training data)",
         "fr_gsd-ud-dev.conllu": "GSD dev: the same source, used to choose the thresholds",
         "fr_pud-ud-test.conllu": "PUD: news and Wikipedia sentences (a different source)"}


def sentences(path):
    """(text, [(form, upos, feats)]) per sentence; surface tokens only, so a
    contraction like "du" is one token without features."""
    text, toks, covered = None, [], set()
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if line.startswith("# text = "):
            text = line[len("# text = "):]
        elif not line:
            if text is not None:
                yield text, toks
            text, toks, covered = None, [], set()
        elif not line.startswith("#"):
            cols = line.split("\t")
            if "." in cols[0]:
                continue
            if "-" in cols[0]:
                a, b = map(int, cols[0].split("-"))
                covered.update(range(a, b + 1))
                toks.append((cols[1], "MWT", {}))
            elif int(cols[0]) not in covered:
                feats = dict(f.split("=", 1) for f in cols[5].split("|")) if cols[5] != "_" else {}
                toks.append((cols[1], cols[3], feats))
    if text is not None:
        yield text, toks


def evaluate(font_data, lex, path, shaper="harfbuzz", max_errors=0):
    """Counts for one treebank file: nouns, colored, right, non-nouns colored,
    sentences where the font and the model differ; and examples."""
    if shaper == "model":
        colors = lambda text: verify.expected(text, lex)  # noqa: E731
    else:
        view = verify.View(font_data, test_fontlex.SHAPERS[shaper](font_data))
        colors = view.colors
    n = collections.Counter()
    confusion = collections.Counter()
    spurious = collections.Counter()
    errors = collections.defaultdict(list)
    for text, toks in sentences(path):
        spans, pos = [], 0
        for form, upos, feats in toks:
            i = text.find(form, pos)
            if i < 0:
                break
            spans.append((i, i + len(form)))
            pos = i + len(form)
        else:
            got = colors(text)
            n["sentences"] += 1
            if shaper != "model" and got != verify.expected(text, lex):
                n["differ"] += 1
                errors["differ"].append(text)
            for (form, upos, feats), (a, b) in zip(toks, spans):
                last = max((k for k in range(a, b) if text[k] in verify.LETTERSET), default=None)
                pred = got[last] if last is not None and got[last] in "mf" else None
                gold = GENDERS.get(feats.get("Gender")) if upos == "NOUN" else None
                if upos == "NOUN" and not gold:
                    continue
                if gold:
                    n["nouns"] += 1
                    confusion[(gold, pred)] += 1
                    if pred and pred != gold and len(errors["wrong"]) < max_errors:
                        errors["wrong"].append(f"{form} ({gold}, colored {pred}): {text}")
                elif pred:
                    spurious[upos] += 1
                    if len(errors["spurious"]) < max_errors:
                        errors["spurious"].append(f"{form} ({upos}, colored {pred}): {text}")
            continue
        n["skipped"] += 1
    colored = sum(k for (g, p), k in confusion.items() if p)
    right = sum(k for (g, p), k in confusion.items() if p == g)
    return {"sentences": n["sentences"], "skipped": n["skipped"], "nouns": n["nouns"], "colored": colored,
            "right": right, "spurious": sum(spurious.values()), "differ": n["differ"], "confusion": confusion,
            "by_upos": spurious, "errors": errors}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("font", help="the compiled font (ignored with --shaper model)")
    ap.add_argument("conllu", nargs="+")
    ap.add_argument("--lexicon", default=str(HERE / "lexicon"))
    ap.add_argument("--shaper", default="harfbuzz", choices=sorted(test_fontlex.SHAPERS) + ["model"])
    ap.add_argument("--errors", type=int, default=0, help="print this many errors of each kind")
    ap.add_argument("--out", help="write the counts here, for the demo page")
    args = ap.parse_args()
    lex = gfont.Lexicon(args.lexicon)
    data = Path(args.font).read_bytes() if args.shaper != "model" else None
    rows, differ = [], 0
    for path in args.conllu:
        r = evaluate(data, lex, path, args.shaper, args.errors)
        nouns, colored, right, spurious = r["nouns"], r["colored"], r["right"], r["spurious"]
        print(f"{Path(path).name} ({args.shaper}): {r['sentences']:,} sentences ({r['skipped']} skipped), "
              f"{nouns:,} nouns")
        print(f"  nouns colored:           {colored / nouns:6.1%} ({colored:,})")
        print(f"  colored nouns right:     {right / colored:6.2%} ({colored - right} wrong)")
        print(f"  all colored words right: {right / (colored + spurious):6.2%} ({spurious} non-nouns colored: "
              + ", ".join(f"{u} {k}" for u, k in r["by_upos"].most_common(6)) + ")")
        if args.shaper != "model":
            print(f"  sentences where the font and verify.expected() differ: {r['differ']}")
            differ += r["differ"]
        for kind, items in r["errors"].items():
            for item in items:
                print(f"  {kind}: {item}")
        rows.append(f"{Path(path).name}\t{r['sentences']}\t{nouns}\t{colored}\t{right}\t{spurious}")
    if args.out:
        Path(args.out).write_text("# file\tsentences\tnouns\tcolored\tright\tnon-nouns colored\n"
                                  + "\n".join(rows) + "\n", encoding="utf-8")
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())

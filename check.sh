#!/bin/sh
# Build everything and run every check this machine can run.
#   ./check.sh                    # every section
#   ./check.sh markdown german    # some: unit python javascript german syllables markdown math english
#                                 #       english-syllables french french-genders extension theory
#   PYTHON=... to pick the interpreter, N=... random cases
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
N=${N:-20000}
BASE=fonts/JetBrainsMono-Regular.ttf
SECTIONS="unit python javascript german syllables markdown math english english-syllables french french-genders extension theory"
want=${*:-$SECTIONS}
for s in $want; do
    case " $SECTIONS " in *" $s "*) ;; *) echo "unknown section: $s (sections: $SECTIONS)" >&2; exit 2 ;; esac
done
wants() { case " $want " in *" $1 "*) return 0 ;; esac; return 1; }

shapers="--shaper harfbuzz"
macos=no
if "$PY" -c "import CoreText, WebKit" 2>/dev/null; then
    shapers="--shaper harfbuzz --shaper coretext"
    macos=yes
fi

if wants unit; then
    echo "== unit tests"
    "$PY" -m unittest discover -s tests
fi

for lang in python javascript; do
    wants $lang || continue
    # This repository's own code, line by line, for the bracket checks.
    case $lang in
        python) font=build/Fontlex-Python code=$(git ls-files '*.py') ;;
        javascript) font=build/Fontlex-JavaScript code=$(git ls-files '*.js' '*.mjs') ;;
    esac
    echo "== $lang: compile"
    "$PY" fontlex.py specs/$lang.yaml --base $BASE --out build > /dev/null
    echo "== $lang: test ($shapers)"
    "$PY" test_fontlex.py specs/$lang.yaml "$font.ttf" --base $BASE $shapers --n "$N" --corpus $code
    page=demo/fontlex-demo.html
    [ $lang = python ] || page=demo/fontlex-demo-$lang.html
    echo "== $lang: demo page"
    "$PY" demo/build_demo.py specs/$lang.yaml --base $BASE --out $page --fuzz "$N" > /dev/null
    if [ $macos = yes ]; then
        echo "== $lang: demo palettes in WebKit"
        "$PY" demo/check_webkit.py specs/$lang.yaml $page
    fi
done

if wants german; then
    echo "== german: compile"
    "$PY" fontlex.py specs/german.yaml --base $BASE --out build > /dev/null
    echo "== german: test ($shapers)"
    "$PY" test_fontlex.py specs/german.yaml build/Fontlex-German.ttf --base $BASE $shapers --n "$N"
    echo "== german: everyday nouns"
    "$PY" german/evaluate.py specs/german.yaml build/Fontlex-German.ttf german/core_nouns.tsv | sed -n 2,4p
    hdt=german/data/hdt/de_hdt-ud-test.conllu pud=german/data/pud/de_pud-ud-test.conllu
    if [ -f $hdt ] && [ -f $pud ]; then
        echo "== german: treebanks and demo page"
        "$PY" german/build_page.py --out german/demo.html --test $hdt --test $pud
        if [ $macos = yes ]; then
            echo "== german: demo palettes in WebKit"
            "$PY" demo/check_webkit.py specs/german.yaml german/demo.html
        fi
    else
        echo "(German treebank scores and demo page skipped: run german/fetch_ud.sh german/data)"
    fi
fi

if wants syllables; then
    echo "== german syllables: compile"
    "$PY" fontlex.py specs/german-syllables.yaml --base $BASE --out build > /dev/null
    echo "== german syllables: test ($shapers)"
    "$PY" test_fontlex.py specs/german-syllables.yaml build/Fontlex-German-Syllables.ttf --base $BASE $shapers --n "$N"
    echo "== german syllables: hand-labeled words"
    "$PY" german/syllables/evaluate.py build/Fontlex-German-Syllables.ttf german/syllables/words-heldout.txt
    echo "== german syllables: demo page"
    "$PY" german/syllables/build_page.py --out german/syllables/demo.html > /dev/null
    if [ $macos = yes ]; then
        echo "== german syllables: demo palettes in WebKit"
        "$PY" demo/check_webkit.py specs/german-syllables.yaml german/syllables/demo.html
    fi
fi

if wants markdown; then
    mono="fonts/JetBrainsMono-Regular.ttf fonts/JetBrainsMono-Bold.ttf fonts/JetBrainsMono-Italic.ttf fonts/JetBrainsMono-BoldItalic.ttf"
    echo "== markdown: compile"
    "$PY" markdown/mdfont.py --base $BASE --bold fonts/JetBrainsMono-Bold.ttf --italic fonts/JetBrainsMono-Italic.ttf \
        --bold-italic fonts/JetBrainsMono-BoldItalic.ttf --out build > /dev/null
    echo "== markdown: compile the proportional edition"
    "$PY" markdown/mdfont.py --base fonts/NotoSans-Regular.ttf --bold fonts/NotoSans-Bold.ttf \
        --italic fonts/NotoSans-Italic.ttf --bold-italic fonts/NotoSans-BoldItalic.ttf --mono $mono \
        --family "Fontlex Markdown Sans" --out build > /dev/null
    for font in build/Fontlex-Markdown.ttf build/Fontlex-MarkdownSans.ttf; do
        echo "== markdown: test $font ($shapers)"
        "$PY" markdown/verify.py $font $shapers --n "$N" \
            --corpus README.md specs/README.md german/README.md german/syllables/README.md markdown/README.md
    done
    echo "== markdown: demo page"
    "$PY" markdown/build_page.py --font build/Fontlex-Markdown.ttf --sans build/Fontlex-MarkdownSans.ttf \
        --out markdown/demo.html --n "$N" > /dev/null
    if [ $macos = yes ]; then
        echo "== markdown: demo page in WebKit"
        "$PY" markdown/check_webkit.py markdown/demo.html
    fi
fi

if wants math; then
    echo "== math: the passes, run in Python, against the layout model"
    "$PY" math/verify.py --simulate --n "$N"
    echo "== math: compile (some minutes)"
    "$PY" math/mathfont.py build/Fontlex-Math.ttf > /dev/null
    echo "== math: test build/Fontlex-Math.ttf ($shapers)"
    "$PY" math/verify.py build/Fontlex-Math.ttf $shapers --n "$N"
    echo "== math: demo page"
    "$PY" math/build_page.py --font build/Fontlex-Math.ttf --out math/demo.html --n 2000 > /dev/null
    echo "== math, relaxed notation: the passes, run in Python, against relaxed.py"
    "$PY" math/verify.py --simulate --relaxed --n "$N"
    echo "== math, relaxed notation: compile (some minutes)"
    "$PY" math/mathfont.py build/Fontlex-RelaxedMath.ttf --relaxed > /dev/null
    echo "== math, relaxed notation: test build/Fontlex-RelaxedMath.ttf ($shapers)"
    "$PY" math/verify.py build/Fontlex-RelaxedMath.ttf --relaxed $shapers --n "$N"
    echo "== math, relaxed notation: demo page"
    "$PY" math/build_page.py --relaxed --font build/Fontlex-RelaxedMath.ttf --out math/relaxed.html --n 2000 > /dev/null
fi

if wants english; then
    echo "== english: compile"
    "$PY" english/enfont.py --base fonts/NotoSans-Regular.ttf --bold fonts/NotoSans-Bold.ttf --out build > /dev/null
    echo "== english: test ($shapers)"
    "$PY" english/verify.py build/Fontlex-English.ttf $shapers --corpus README.md specs/README.md markdown/README.md theory/README.md
    echo "== english: demo page"
    "$PY" english/build_page.py --font build/Fontlex-English.ttf --out english/demo.html > /dev/null
    if [ $macos = yes ]; then
        echo "== english: demo hint switches in WebKit"
        "$PY" demo/check_switches.py english/demo.html
    fi
fi

if wants english-syllables; then
    echo "== english syllables: compile"
    "$PY" fontlex.py specs/english-syllables.yaml --base fonts/NotoSans-Regular.ttf --out build > /dev/null
    echo "== english syllables: test ($shapers)"
    "$PY" test_fontlex.py specs/english-syllables.yaml build/Fontlex-English-Syllables.ttf \
        --base fonts/NotoSans-Regular.ttf $shapers --n "$N"
    echo "== english syllables: demo page"
    "$PY" english/syllables/build_page.py --out english/syllables/demo.html > /dev/null
    if [ $macos = yes ]; then
        echo "== english syllables: demo palettes in WebKit"
        "$PY" demo/check_webkit.py specs/english-syllables.yaml english/syllables/demo.html
    fi
fi

if wants french; then
    echo "== french: compile"
    "$PY" french/frfont.py --base fonts/NotoSans-Regular.ttf --bold fonts/NotoSans-Bold.ttf --out build > /dev/null
    echo "== french: test ($shapers)"
    "$PY" french/verify.py build/Fontlex-French.ttf $shapers --corpus french/sample.txt
    echo "== french: demo page"
    "$PY" french/build_page.py --font build/Fontlex-French.ttf --out french/demo.html > /dev/null
    if [ $macos = yes ]; then
        echo "== french: demo hint switches in WebKit"
        "$PY" demo/check_switches.py french/demo.html
    fi
fi

if wants french-genders; then
    echo "== french genders: compile"
    "$PY" french/genders/gfont.py --base fonts/NotoSans-Regular.ttf --out build > /dev/null
    echo "== french genders: test ($shapers)"
    "$PY" french/genders/verify.py build/Fontlex-French-Genders.ttf $shapers --corpus french/genders/sample.txt
    data=french/data
    if [ -f $data/lexique/Lexique383.tsv ] && [ -f $data/gsd/fr_gsd-ud-test.conllu ] && [ -f $data/pud/fr_pud-ud-test.conllu ]; then
        echo "== french genders: the lists, learned again"
        tmp=$(mktemp -d)
        "$PY" -I french/genders/learn.py $data/lexique/Lexique383.tsv $data/gsd/fr_gsd-ud-train.conllu --out "$tmp"
        diff -q "$tmp/words.tsv" french/genders/lexicon/words.tsv
        diff -q "$tmp/context.tsv" french/genders/lexicon/context.tsv
        rm -r "$tmp"
        for shaper in $shapers; do
            [ $shaper = --shaper ] && continue
            echo "== french genders: treebank scores ($shaper)"
            out=; [ $shaper = harfbuzz ] && out="--out french/genders/scores.tsv"
            "$PY" french/genders/evaluate.py build/Fontlex-French-Genders.ttf $data/gsd/fr_gsd-ud-test.conllu \
                $data/pud/fr_pud-ud-test.conllu --shaper $shaper $out
        done
    else
        echo "(French gender lists and treebank scores skipped: run french/genders/fetch_data.sh french/data)"
    fi
    echo "== french genders: demo page"
    "$PY" french/genders/build_page.py --font build/Fontlex-French-Genders.ttf --out french/genders/demo.html > /dev/null
    if [ $macos = yes ]; then
        echo "== french genders: demo palettes in WebKit"
        "$PY" demo/check_webkit.py french/genders/palette.yaml french/genders/demo.html
    fi
fi

if wants extension; then
    echo "== extension: package"
    "$PY" extension/package.py > /dev/null
    if [ -n "$CHROMIUM" ] && node -e 'require("playwright-core")' 2>/dev/null; then
        echo "== extension: test in Chromium"
        node extension/test_extension.mjs
    else
        echo "(extension test skipped: needs node, playwright-core and CHROMIUM=/path/to/Chromium)"
    fi
    if [ -n "$FIREFOX" ] && node -e 'require("puppeteer-core")' 2>/dev/null; then
        echo "== extension: test in Firefox"
        node extension/test_extension.mjs firefox
    else
        echo "(Firefox extension test skipped: needs node, puppeteer-core and FIREFOX=/path/to/firefox)"
    fi
fi

if wants theory; then
    echo "== theory: checked synthesis from JSON, both font encodings ($shapers)"
    synthesis_dir=$(mktemp -d)
    trap 'rm -rf "$synthesis_dir"' 0
    "$PY" theory/synthesize.py compile theory/examples/reset-six.json --out "$synthesis_dir/run" $shapers
    echo "== theory: bracket matching as deep as the rounds ($shapers)"
    "$PY" theory/depth.py --distinct --rounds 10 300 $shapers
    echo "== theory: splitting the link-tail recognizers into passes, every split built and checked ($shapers)"
    "$PY" theory/split.py tails --build --lines 300 $shapers
    echo "== theory: cascades: the link-tail machine split by search, a ruler, an IBAN check ($shapers)"
    "$PY" theory/cascade.py --lines 300 $shapers serial
    "$PY" theory/cascade.py --lines 300 $shapers ruler 80 - 10
    "$PY" theory/cascade.py --lines 300 $shapers iban
    echo "== theory: HarfBuzz's coverage cache (ids 32512-32767 read aaa in HarfBuzz 12.3.1 to 14.6.0, ids 32768 apart ba before 14.6.0)"
    "$PY" theory/hbcache.py
fi

[ $macos = yes ] || echo "(Core Text and WebKit checks skipped: needs macOS and requirements-macos.txt)"
echo "all checks passed"

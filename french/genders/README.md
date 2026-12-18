# Fontlex French Genders: noun genders in a font

A font that colors French nouns by grammatical gender in any text box:
masculine nouns **blue**, feminine ones **red**, as in Fontlex German. It shows
the gender where the text hides it: *l'arbre*, *l'eau*, *les maisons*, *des
cartables*. Words it isn't sure about stay in the text color.
`french/genders/demo.html` is a page with the font and its measured accuracy,
and the browser extension ([extension/](../../extension/README.md)) draws any
web page in it.

The font is compiled by `gfont.py` from two word lists that `learn.py` learns
from Lexique 3.83 and a gender-annotated treebank, Universal Dependencies
French GSD.

## Results

Scored by shaping each treebank sentence through the font (HarfBuzz and Core
Text give identical results), reading the color of each token's last letter,
and comparing it with the treebank's gender label. Neither test set was used
to learn the lists.

| Text | Nouns colored | Colored nouns right | All colored words right |
|---|---|---|---|
| GSD test: news, blogs, reviews, Wikipedia, same source as training (1,867 nouns) | 82.6% | 99.87% | 99.23% |
| PUD: news and Wikipedia (4,669 nouns) | 85.7% | 99.98% | 99.33% |

The last column also counts words that aren't nouns in the treebank but were
colored. Checking all 39 wrong colors of both sets by hand:

| | Count |
|---|---|
| Font right, label wrong or odd: *milliard(s)* tagged a numeral (7), *la lune* (2), *le christ*, *en pluviôse* tagged names, *la mi-temps* (half-time) labeled masculine, *son habilité*, a misspelled *habileté*, labeled masculine, and *un peu* (3) tagged an adverb, where GSD's training text tags it a noun 54 times in 60 | 16 |
| A noun used as an adjective, colored with its own gender (*logements étudiants*, *femme présidente*, *antenne dipôle*) | 6 |
| Typos in the text (*étonnement* for *étonnamment*, *sar* for *sa*, *au dessus*) | 5 |
| Foreign words (*story arc*, *mos maiorum*) | 2 |
| Font wrong | 10 |

So the font is wrong on 10 of the 5,580 words it colors, 18 if nouns used as
adjectives and foreign words count, not 39. The 10: verbs that are almost
always nouns (*personne ne place*, *une association qui œuvre*, *la police
enquête*), adjectives that are almost always nouns (*un état vassal*, *sujet
à controverse*, *le vote latino-américain*) or follow a determiner (*son
soixantième anniversaire*), adverbs after one (*du pas grand chose*, *les
deux ensemble*), and *tapas*, masculine in Lexique and feminine in the text.

On GSD's dev set, where the thresholds were chosen, the font colors 82.5% of
6,781 nouns, 99.96% of them right. The rule for nouns of either gender (below)
was tightened after seeing two of its errors in the test sets (*Rachel
Winham, architecte*), and checked on dev: it colored 82.7% before, 99.96%
right either way.

## Why French is harder than German

German capitalizes nouns, so Fontlex German only has to look at capitalized
words. French gives no such sign. *Measured* on GSD train and dev (73,312
nouns):

- **Forms that are only ever nouns of one gender** are 67.5% of noun tokens
  by Lexique (where Lexique gives a gender, the treebank agrees 99.9% of the
  time), 66.4% by the treebank itself.
- **Forms shared with verbs or adjectives** are the rest: 15.3% are also
  verbs in Lexique (*porte*, *part*, *forme*), 7.7% adjectives (*commune*,
  *droit*). *fait* is a noun 125 times and a verb 428. A fifth of all words
  (20.6%) aren't nouns but have a noun reading in Lexique (*la*, *un*, *été*,
  *est*), so a form must be a noun most of the time.
- **Two genders**: GSD labels 105 forms with both, 2.7% of nouns, words of
  two meanings (*le/la tour*, *poste*, *livre*, *mode*, *mémoire*) and nouns
  for a person of either gender (*ministre*, *journaliste*, *élève*). Lexique
  leaves the gender empty on 2,618 noun entries, on such words but also on
  many of one gender (*maison*, *fin*, *chance*).
- **The word before**: a determiner that shows the gender (*le*, *la*, *un*,
  *une*, *ce*, *cette*, *mon*, *du*, *au*...) comes right before 40.3% of
  nouns and agrees with the label 99.85% of the time; one that hides it
  (*l'*, *les*, *des*, *de*, *aux*, *ses*, numbers) before 37.7%; an
  adjective, a preposition or nothing before 21.3%, and *mon*, *ton* or *son*
  before a vowel (*mon amie*) 0.7%. So 60% of nouns have no determiner that
  shows their gender right before them, which is where the colors help.
- **Capitals**: in French a capital usually starts a name, and many names are
  also nouns (*Paris*, *Pierre*, *Jean*). Coloring capitalized words too took
  the words colored right from 99.3% to 92.9% in a first simulation.

## How it decides

- **Only lowercase words.** A word is letters, and only one written all in
  lowercase is colored. An apostrophe ends a word (*l'été*). A word next to a
  hyphen is colored only as part of a listed compound (*week-end*,
  *chef-d'œuvre*, colored whole) or before *-là* and *-ci* (*ce jour-là*);
  one right after a dot, slash, @, underscore or digit isn't (*papa66.com*).
- **Anywhere** (`lexicon/words.tsv`, 35,317 words and 3,035 compounds):
  nouns of one gender that are nouns at least 90% of the time, both by
  Lexique's frequencies and in the treebank.
- **After a determiner** (`lexicon/context.tsv`, 7,378 words): nouns that are
  often something else (*la porte*, *il porte*; *l'été*, *il a été*) or have
  two genders (*le tour*, *la tour*). Right after a determiner that shows the
  gender and one space, a word takes the determiner's color if it can have
  that gender: *le*, *un*, *ce*, *cet*, *du*, *au*, *aucun*, *certains*, and
  *mon*, *ton*, *son* before a consonant, blue; *la*, *une*, *cette*, *ma*,
  *ta*, *sa*, *aucune*, *certaines* red. After one that hides it (*l'*,
  *les*, *des*, *aux*, *ces*, *mes*, *ses*, *nos*, *leurs*, *chaque*,
  *plusieurs*, *quelques*, numbers), only a word of one gender is colored:
  *les portes*, but not *les tours*. The list of these cues is
  `lexicon/cues.tsv`.
- **Not a determiner**: *le*, *la*, *les*, *l'* and *leur* after a subject
  (*je*, *il*, *elle*, *on*, *nous*, *vous*, *ils*, *elles*, *ne*, *qui*) are
  pronouns: *il la porte*. *un* in *l'un* and *quelqu'un* is too. *quel* and
  *quelle* aren't cues, or *quel est* would color *est* (a noun in *l'est*).
- **Not before a listed noun**: a word colored by a determiner goes back to
  plain if the next word is colored by the lists: *la première fois*,
  *première* is an adjective there.
- **Reading markers**, as in Fontlex French ([markers/](../../markers/README.md)):
  U+FE00 right after a word of `context.tsv` with one gender makes it a noun
  and colors it; U+FE01 right after any colored word makes it plain.
  `markers/annotate.py fr-genders` puts them in with a tagger.

## How the lists are learned

`learn.py` reads Lexique 3.83 and GSD's training split (14,450 sentences):

- **Genders.** Lexique's, where it gives one; the treebank can add the other
  gender if it sees it in a fifth of a form's tokens (*architectes*,
  feminine in Lexique, is masculine in all 6 of the treebank's). Where
  Lexique's is empty, the same noun in the other number gives it (*maison*
  from *maisons*), unless the treebank has seen the other gender (*la mort*,
  though *les morts* is masculine). Where neither has one, the treebank
  decides if it saw the form at least 30 times, all of one gender (*la fin*,
  *mai*); otherwise the form has two genders (*élèves*, *page*).
- **Noun shares.** Lexique counts each reading's frequency in films and
  books; the treebank counts tokens, those starting with a lowercase letter.
  A form goes in `words.tsv` if both shares are at least 0.9 (the treebank's
  counted only from 5 tokens). It goes in `context.tsv` if, among the
  treebank's tokens of it right after a determiner (at least 3), 70% are
  nouns: so *un peu* and *l'est* are in, *la première* and *au moins* out.
  With fewer, at least a fifth of its readings other than verbs and adverbs
  must be nouns in both sources, and 2% of all its readings in one.
- Lexique writes *oe* for *œ*; both spellings are listed.

The thresholds hardly matter on GSD dev: from 0.85 to 0.95, the share for
`words.tsv` colors 83.0% to 81.7% of the nouns, 99.96% of them right, and the
other thresholds move the share of nouns colored by less than 0.3 points.

## How the font does it

Twelve GSUB lookups in a row, built by `gfont.py` on Noto Sans (its docstring
lists them), in short:

1. A letter and a reading marker, which cmap 14 maps to one glyph so
   DirectWrite keeps the marker, are split back into two.
2. Right to left, each word's last letter becomes a "final" variant; left to
   right, its first letter an "initial" one keyed by the second letter, as in
   the pronunciation fonts.
3. Words joined by a hyphen, or after a dot or a digit, get "joined"
   variants that word rules don't match.
4. Cue words, case ignored, turn their last letter into a masculine,
   feminine, hiding or possessive cue; *mon*, *ton*, *son* then become
   masculine or hiding by the next letter.
5. One rule per listed word and compound, lowercase only, from the initial to
   the final: a word of `words.tsv` gets its color on its first letter, a word
   of `context.tsv` a mark of the genders it can have.
6. A marked word right after a cue and a space, or after *l'*, gets the cue's
   color.
7. Left to right, the color spreads to the end of the word; right to left, a
   word colored by a cue goes back to plain before a word colored by the
   lists, and any colored word before U+FE01.
8. Variants go back to plain letters, colored ones to their color.

The font has 5,271 glyphs, 50,975 word rules and 118 cue rules, and is 340
KB as WOFF2; it compiles in about 12 seconds of CPU time. On PUD's sentences
(127 characters on average) it shapes in 0.47 ms a line in HarfBuzz and 0.36
ms in Core Text, against 0.05 and 0.09 ms for plain Noto Sans (best of five,
on a busy machine). The lists alone color 72% of GSD test's nouns and 75% of
PUD's; the determiners add 11 points, and 8 colors the labels call wrong.

## As the lists say

`verify.py` compares every character's color with `expected()`, a model of
the rules above written apart from the passes. *Measured*: 491,934 texts
come out exactly as the model says in HarfBuzz and Core Text: every listed
word alone, capitalized, in capitals, in punctuation, in a sentence and after
*l'*, and every tenth before each marker, with *-là*, *-ci* or another hyphen
and inside a longer word; every word of `context.tsv` after each kind of cue,
after a subject and an article, after two spaces and before a listed noun;
every determiner before 40 of them; every compound alone, capitalized, in a
sentence, with a curly apostrophe and joined to another word; and made-up
words. So do the demo's sample and every sentence of GSD dev and test and
PUD (`evaluate.py` checks each one), and a marker adds no width (1,122
texts). In WebKit, the demo page's colors follow the palette menu
(`demo/check_webkit.py`).

## Limits

- **Two genders or either gender**: *la tour* and *le tour*, *un élève* and
  *une élève*, stay uncolored unless a determiner shows which.
- **Capitals**: a noun starting a sentence, or in a name (*l'État*,
  *l'Université de Lyon*), stays plain.
- **Words, not sentences**: a word almost always a noun is colored where it
  is a verb (*il place*), and a word colored by a determiner can be an
  adjective (*son soixantième anniversaire*). A noun used as an adjective
  keeps its own gender (*des villes fantômes*). Reading markers can settle
  such words, by hand or from a tagger, which is less often right than the
  lists ([markers/](../../markers/README.md#french-genders)).
- **Gender changes in use**: Lexique's gender for professions is the
  traditional one (*le professeur*); the font draws *la professeur* blue.
- **Line breaks**: where a line wraps between a determiner and its noun, a
  browser shapes the new line on its own, so a noun colored by the
  determiner (*la* | *date*) is drawn plain; nouns of `words.tsv` keep
  their color. *Measured* in Chromium.
- **Typing in Chrome**: in a text box, a noun colored by the determiner
  before it stays plain when it is typed key by key (*la porte*), though
  the same text set at once is colored; resizing the box doesn't fix it.
  Nouns of `words.tsv` keep their color, and WebKit colors the typed text
  too. *Measured* in Chrome for Testing 156 and WebKit 27.2; not yet
  checked in Firefox.

## Reproducing

```sh
pip install -r requirements.txt
french/genders/fetch_data.sh french/data       # Lexique 3.83, UD French GSD and PUD
python -I french/genders/learn.py french/data/lexique/Lexique383.tsv \
    french/data/gsd/fr_gsd-ud-train.conllu --out french/genders/lexicon      # checked in
python french/genders/gfont.py --base fonts/NotoSans-Regular.ttf --out build
python french/genders/verify.py build/Fontlex-French-Genders.ttf --shaper harfbuzz --shaper coretext \
    --corpus french/genders/sample.txt
python french/genders/evaluate.py build/Fontlex-French-Genders.ttf french/data/gsd/fr_gsd-ud-test.conllu \
    french/data/pud/fr_pud-ud-test.conllu --out french/genders/scores.tsv --errors 50
python french/genders/build_page.py --font build/Fontlex-French-Genders.ttf --out french/genders/demo.html
```

`./check.sh french-genders` runs these but the download, and the learning and
scoring only where the data is there. `lexicon/` and `scores.tsv` are checked
in, so the font and the page build without downloading anything.

## Data and licenses

- Lexique 3.83 (New, Pallier et al., www.lexique.org), CC BY-SA 4.0.
- Universal Dependencies French GSD (CC BY-SA 4.0) for learning, French PUD
  (CC BY-SA 3.0) for scoring only.

`lexicon/words.tsv` and `lexicon/context.tsv` are derived from Lexique and
GSD, so they, and fonts built from them, need attribution and the same
license when shared. `cues.tsv`, `sample.txt` and `palette.yaml` are this
project's. The base font is Noto Sans under the SIL Open Font License
(`../../fonts/OFL-NotoSans.txt`).

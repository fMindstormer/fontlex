# Reading markers

A hint font can't know whether *record* is a noun or a verb. It only sees
the word before it, so *the record* and *to record* work but *a new
record* doesn't. Something that reads the whole sentence can decide, such
as a tagger, an editor or a teacher. That tool puts an invisible character
right after the word, and the English and French fonts turn it into that
reading's hints:

| Character | Reading | Example |
|---|---|---|
| U+FE00 (variation selector 1) | noun (in French, also adjective) | *a new record*`U+FE00` is REcord |
| U+FE01 (variation selector 2) | verb | *they record*`U+FE01` is reCORD |

- **A marker beats a cue.** *the record*`U+FE01` is reCORD.
- **Put one only right after a pair word,** as `annotate.py` does. After
  another word, it changes nothing in that word, but a rule that reads
  past the word stops at it: *les*`U+FE00` *amis* loses its liaison, in
  HarfBuzz (Chrome, Firefox), Core Text (Safari) and DirectWrite (Windows
  apps) alike. After a space, HarfBuzz looks past it and the others drop
  it, so *les* `U+FE00`*amis* keeps its liaison.
- **Other fonts don't show them.** Variation selectors are
  default-ignorable characters: they have no width and draw nothing.
  They survive copy and paste.
- **How the font reads them.** The fonts map both characters to empty,
  zero-width glyphs, and pass 4 (pairs) tries a rule for the marker before
  the rules for cue words. Each letter followed by a marker is also a
  variation sequence in the cmap (format 14), for a glyph of its own that
  the first lookup splits back into the letter and the marker's glyph:
  DirectWrite drops a variation selector the font has no sequence for
  before the lookups run, so without them it never saw a marker
  ([engines/](../engines/README.md)).

The meaning of the first and second selector is this project's own
convention, not a Unicode standard. Unicode registers variation sequences
only for particular base characters, and a letter followed by U+FE00 isn't
one of them, though the fonts list it. Text marked this way is meant for these fonts.

## In Fontlex French Genders

[Fontlex French Genders](../french/genders/README.md) colors nouns by
gender, and reads the two characters as "a noun" and "not a noun":

| Character | Right after | The word is drawn | Example |
|---|---|---|---|
| U+FE00 | a word of its context list with one gender | in its gender's color | *en partie*`U+FE00`: *partie* red |
| U+FE01 | any word the font colors | plain | *la police enquête*`U+FE01`: *enquête* plain |

On a pair word that French Genders lists too, the two French fonts read a
marker alike: in *ils président*`U+FE01`, *président* is a verb in one and
plain in the other. But the genders font takes markers after other words
too, and its U+FE00 doesn't stand for an adjective, so mark a text for the
font that will show it.

## Marking text with a tagger

`annotate.py` marks a text with spaCy's tagger:

```sh
pip install spacy
python -m spacy download en_core_web_sm      # French: fr_core_news_lg
python markers/annotate.py en < text.txt > marked.txt
python markers/annotate.py fr-genders < texte.txt > marque.txt    # French Genders; --nouns: more nouns
python markers/annotate.py en --strip < marked.txt    # remove the markers
```

Nouns and proper nouns take the noun reading, and so do adjectives in
French (*un homme content*). Verbs and auxiliaries take the verb reading.

For French Genders, the script asks the font's reference model
(`french/genders/verify.py`, which the font matches in HarfBuzz and Core
Text) what the font draws, and puts a marker in only where the tagger
disagrees and the marker settles it. By default a word stays colored only
if the tagger calls it a noun too: U+FE01 after a colored word tagged a
verb, an adjective, an adverb, a pronoun or another word that isn't a noun
(*personne ne place*). With `--nouns`, U+FE00 also colors a plain word
tagged a noun, where the font can (*son soixantième anniversaire*). A word
tagged a number (*deux milliards*), a symbol or a foreign word keeps the
font's color.

## How often it's right

`annotate.py --score` compares the font's cue rule, the tagger and the
script's choice with the gold parts of speech of two Universal Dependencies
treebanks: English EWT and French GSD, train and test files together. spaCy's
models were trained on other corpora (OntoNotes 5; UD French Sequoia and
WikiNER).

| | Pair words | Cue words decide | right | Tagger decides | right | `annotate.py` decides | right |
|---|---|---|---|---|---|---|---|
| English (en_core_web_sm) | 528 | 37.5% | 96.5% | 99.2% | 98.7% | 99.6% | 98.7% |
| French (fr_core_news_lg) | 296 | 59.5% | 100% | 100% | 97.0% | 100% | 98.6% |

So the script uses the two sources differently:
- **English:** the tagger is right more often than the cue words, so the
  script marks every pair word, and a marker beats a cue.
- **French:** the cue words are never wrong in GSD, so the script leaves a
  word with a cue before it unmarked and tags only the rest.

French's small model (fr_core_news_sm) is right only 93.3% of the time. It
reads adjectives such as *violent* and *influent* as verbs.

The treebanks have few verb readings: 113 in English, 7 in French. GSD is
mostly encyclopedia text, so the French verb scores rest on very few words.

### French Genders

`annotate.py fr-genders --score` counts as
[french/genders/](../french/genders/README.md) does: the color of each
word's last letter against the treebank's gender, the sentence drawn as the
font's model says. *Measured* with fr_core_news_lg 3.8.0 (spaCy 3.8.21) on
UD French GSD and PUD r2.19. The rows "markers from the treebank's tags"
put both markers in from the treebank's own parts of speech, as a tagger
that is never wrong would.

| | Nouns colored | Colored nouns right | All colored words right |
|---|---|---|---|
| GSD test (1,867 nouns), no markers | 82.6% | 99.87% | 99.23% |
| `annotate.py fr-genders` | 81.1% | 99.87% | 99.60% |
| `annotate.py fr-genders --nouns` | 84.6% | 99.81% | 98.56% |
| markers from the treebank's tags | 86.7% | 99.81% | 99.63% |
| PUD (4,669 nouns), no markers | 85.7% | 99.98% | 99.33% |
| `annotate.py fr-genders` | 85.1% | 99.97% | 99.55% |
| `annotate.py fr-genders --nouns` | 88.3% | 99.93% | 98.75% |
| markers from the treebank's tags | 89.3% | 99.93% | 99.67% |

The tagger is a weaker judge of nouns than the font's lists. On the words
of the lists in GSD dev, where the default was chosen before the test sets
were scored, it agrees with the treebank on noun or not 97.4% of the time,
while 0.6% of the words the font colors aren't nouns. So:
- **By default** the tagger only takes colors away (*un état vassal*`U+FE01`).
  On GSD dev that leaves 20 colored words that aren't nouns instead of 36,
  but takes the color off 55 nouns: *un peu*, and nouns the tagger reads as
  adjectives (*en zone euro*, *l'homme singe*).
- **With `--nouns`** U+FE00 colors 3 to 4 points more nouns than the
  default, where no determiner shows the gender, and twice as many words
  that aren't nouns as the font alone: the tagger reads *du village date de
  1361* and *et compte y retourner* as nouns.

The default keeps the font's own rule, to leave a word plain when it isn't
sure; `--nouns` is for a reader who would rather see more nouns colored.

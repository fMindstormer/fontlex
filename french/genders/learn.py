#!/usr/bin/env python3
"""Learn the French gender font's word lists from Lexique 3.83 and a treebank.

    python french/genders/learn.py french/data/lexique/Lexique383.tsv \\
        french/data/gsd/fr_gsd-ud-train.conllu --out french/genders/lexicon

Writes two lists for gfont.py:

- words.tsv: forms colored wherever they stand (form, m or f): nouns of one
  gender that are nouns at least --anywhere of the time, both by Lexique's
  frequencies (films and books) and in the treebank. Hyphen and apostrophe
  compounds Lexique lists (week-end, chef-d'oeuvre) are among them.
- context.tsv: forms colored only right after a determiner (form, m, f or
  mf): nouns that are often something else (la porte, il porte), or have two
  genders (le/la tour, un/une élève). A determiner whose gender shows picks
  the color; one that hides it (l', les) only a form of one gender.

**Genders.** Lexique gives a noun form's gender, and where it does, the
treebank's labels agree 99.9% of the time. But it leaves the gender empty on
2,618 noun entries, both on nouns of two genders (tour, poste, élève) and on
many of one (maison, fin). Where it is empty, the same noun in the other
number decides (maisons), unless the treebank saw the other gender (la mort,
though les morts is masculine); where neither has one, the treebank decides
if it saw the form --strong times, all with one gender (la fin); else the
form has two genders. A gender the treebank sees often enough is added to
Lexique's (architectes, feminine in Lexique, is masculine in all 6 of the
treebank's tokens).

**Noun shares.** Lexique counts each reading's frequency (été: the summer,
or the past participle of être); the treebank counts tokens. Only tokens
starting with a lowercase letter count, as the font colors only those.
A context form must be a noun at least --after of the times the treebank
sees it right after a determiner (not after un peu, au moins, la première).
Where it saw that fewer than --after-tokens times, Lexique and the
treebank's counts decide: a verb or adverb reading hardly matters after a
determiner (le fait, il le fait is a pronoun; l'ensemble), so --context of
the form's other readings must be nouns in both, which keeps out adjectives,
and --floor of all its readings in one.

Lexique writes oe for œ: both spellings are listed (coeur, cœur). The cue
words (cues.tsv: le, la, les, son) are never colored themselves.
"""

import argparse
import collections
import csv
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LETTERS = "abcdefghijklmnopqrstuvwxyzàâæçéèêëîïôœùûüÿ"
# A form the font can color: letters, and in a compound hyphens and
# apostrophes between them.
FORM = re.compile(f"[{LETTERS}]+(?:[-'][{LETTERS}]+)*")
GENDERS = {"Masc": "m", "Fem": "f"}
VERBS = {"VER", "AUX", "VERB"}
# Readings a determiner rarely comes before: verbs (le fait, il le fait is a
# pronoun) and adverbs (l'ensemble).
NOT_AFTER_DETERMINERS = VERBS | {"ADV"}


def read_lexique(path):
    """form -> [(cgram, genre, frequency, lemma)]."""
    out = collections.defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            freq = float(r["freqfilms2"] or 0) + float(r["freqlivres"] or 0)
            out[r["ortho"]].append((r["cgram"], r["genre"], freq, r["lemme"]))
    return out


def ligatures(form):
    """The spelling with œ where Lexique writes oe (coeur, oedème, foetus)."""
    s = re.sub(r"oe(?=[ui])", "œ", form)
    s = re.sub(r"(^|[-'])oe", r"\1œ", s)
    return s.replace("foet", "fœt").replace("coel", "cœl")


def read_treebank(paths, cues):
    """Two tables, keyed by form as Lexique spells it (oe for œ), over words
    that start with a lowercase letter: counts of m and f (nouns of that
    gender) and of each other part of speech; and the same counts for the
    words right after a determiner of cues.tsv (le, la, l', les; not after
    a subject: il la porte)."""
    counts = collections.defaultdict(collections.Counter)
    after = collections.defaultdict(collections.Counter)
    determiners = {w for w, k in cues.items() if k in ("m", "f", "poss", "hide")}
    subjects = {w for w, k in cues.items() if k == "subject"}
    for path in paths:
        surface, end = [], 0
        for line in open(path, encoding="utf-8"):
            if line[:1] in ("#", ""):
                continue
            if line == "\n":
                surface, end = [], 0
                continue
            cols = line.rstrip("\n").split("\t")
            if "." in cols[0]:
                continue
            if "-" in cols[0]:            # a contraction (du = de le): its words come next
                surface.append(cols[1].lower())
                end = int(cols[0].split("-")[1])
                continue
            if int(cols[0]) <= end:
                continue                  # inside a contraction: neither a noun nor a cue
            form, word = cols[1], cols[1].replace("œ", "oe")
            prev = surface[-1] if surface else ""
            prev2 = surface[-2] if len(surface) > 1 else ""
            surface.append(form.lower())
            if not form[:1].islower():
                continue
            feats = dict(f.split("=", 1) for f in cols[5].split("|")) if cols[5] != "_" else {}
            key = GENDERS.get(feats.get("Gender")) if cols[3] == "NOUN" else cols[3]
            if key:
                counts[word][key] += 1
                if prev in determiners and not (prev in ("le", "la", "les", "leur", "l'") and prev2 in subjects):
                    after[word][key] += 1
    return counts, after


def read_cues(path):
    return {r[0]: r[1] for r in (l.rstrip("\n").split("\t") for l in open(path, encoding="utf-8")
                                 if l.strip() and not l.startswith("#"))}


class Learner:
    def __init__(self, lexique, treebank, after, args):
        self.lex, self.tb, self.after, self.a = lexique, treebank, after, args

    def number_genders(self, form, lemmas):
        """The genders Lexique gives the same noun in the other number: its
        plural (form + s or x) or its singular. Not its other forms, which
        can be the other gender's (amatrice is in amateur's lemma)."""
        stem = form.replace("œ", "oe")
        others = [stem + "s", stem + "x"] + ([stem[:-1]] if stem[-1:] in "sx" else [])
        return {e[1] for o in others for e in self.lex.get(o, []) if e[0] == "NOM" and e[1] and e[3] in lemmas}

    def entries(self, form):
        return self.lex.get(form.replace("œ", "oe"), [])

    def shares(self, form):
        """(Lexique's noun share, its noun share leaving verbs and adverbs out, the
        treebank's two, the treebank's token count); a share is None where
        there is nothing to count."""
        es = self.entries(form)
        out = []
        for weights in ([(e[0], e[2]) for e in es], [(e[0], 1.0) for e in es]):
            total = sum(w for _, w in weights)
            if total:
                noun = sum(w for c, w in weights if c == "NOM")
                other = sum(w for c, w in weights if c != "NOM" and c not in NOT_AFTER_DETERMINERS)
                out = [noun / total, noun / (noun + other) if noun + other else None]
                break
        else:
            out = [None, None]
        c = self.tb.get(form.replace("œ", "oe"), collections.Counter())
        total = sum(c.values())
        noun = c["m"] + c["f"]
        other = sum(v for k, v in c.items() if k not in ("m", "f") and k not in NOT_AFTER_DETERMINERS)
        if total >= self.a.min_tokens:
            out += [noun / total, noun / (noun + other) if noun + other else None]
        else:
            out += [None, None]
        return (*out, total)

    def genders(self, form):
        """The genders the form has as a noun: a set of m and f, empty if it
        isn't known as one."""
        a = self.a
        nouns = [e for e in self.entries(form) if e[0] == "NOM"]
        c = self.tb.get(form.replace("œ", "oe"), collections.Counter())
        n = c["m"] + c["f"]
        seen = {g for g in "mf" if c[g]}
        if not nouns:
            return seen if n >= a.min_tokens else set()
        given = {e[1] for e in nouns if e[1]}
        if all(e[1] for e in nouns):
            # Lexique says; the treebank can add the other gender.
            return given | {g for g in "mf" if n >= 3 and c[g] >= a.add * n}
        # Lexique leaves the gender empty on some of the form's entries. The same
        # noun in the other number can give it (maisons), unless the treebank
        # saw the other gender (la mort, though les morts is masculine). Where
        # neither has one, the treebank must have seen the form often, and only
        # with one gender (la fin): else it is a noun of two genders (le/la
        # tour), or for a person of either (élèves, journalistes).
        siblings = self.number_genders(form, {e[3] for e in nouns}) | given
        if len(siblings) == 1:
            return siblings if not seen - siblings else {"m", "f"}
        if not siblings and n >= a.strong and len(seen) == 1:
            return seen
        return {"m", "f"}

    def decide(self, form):
        """("words", gender), ("context", genders) or None."""
        a = self.a
        gs = self.genders(form)
        if not gs:
            return None
        lex, lex_nv, tb, tb_nv, tokens = self.shares(form)
        if lex is None and tb is None:
            return None
        if len(gs) == 1 and min(s for s in (lex, tb) if s is not None) >= a.anywhere:
            return "words", next(iter(gs))
        if "-" in form or "'" in form:
            return None                     # compounds are colored anywhere or not at all
        context = "context", "".join(g for g in "mf" if g in gs)
        after = self.after.get(form.replace("œ", "oe"), collections.Counter())
        n = sum(after.values())
        if n >= a.after_tokens:             # the treebank shows what follows a determiner
            return context if (after["m"] + after["f"]) / n >= a.after else None
        nv = [s for s in (lex_nv, tb_nv) if s is not None]
        if nv and min(nv) >= a.context and max(s for s in (lex, tb) if s is not None) >= a.floor:
            return context
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("lexique", help="Lexique383.tsv")
    ap.add_argument("treebank", nargs="+", help="training CoNLL-U files")
    ap.add_argument("--out", required=True, help="directory for words.tsv and context.tsv")
    ap.add_argument("--cues", default=str(HERE / "lexicon" / "cues.tsv"))
    # Chosen on GSD dev, where they hardly matter: from 0.85 to 0.95, --anywhere
    # colors 83.0% to 81.7% of the nouns, 99.96% of them right, and the
    # others move the share of nouns colored by under 0.3 points.
    ap.add_argument("--anywhere", type=float, default=0.9, help="noun share to be colored anywhere")
    ap.add_argument("--context", type=float, default=0.2, help="noun share, verbs left out, after a determiner")
    ap.add_argument("--floor", type=float, default=0.02, help="noun share of all readings after a determiner")
    ap.add_argument("--min-tokens", type=int, default=5, help="treebank tokens before its shares count")
    ap.add_argument("--strong", type=int, default=30, help="treebank nouns, all of one gender, to decide a "
                    "gender no form of the noun has in Lexique")
    ap.add_argument("--add", type=float, default=0.2, help="share of the other gender added to Lexique's")
    ap.add_argument("--after", type=float, default=0.7, help="share of nouns among a form's treebank tokens "
                    "right after a determiner, to be colored there")
    ap.add_argument("--after-tokens", type=int, default=3, help="such tokens before that share counts")
    args = ap.parse_args()

    lexique = read_lexique(args.lexique)
    cue_table = read_cues(args.cues)
    treebank, after = read_treebank(args.treebank, cue_table)
    cues = {w.rstrip("'") for w in cue_table}
    learner = Learner(lexique, treebank, after, args)
    candidates = {f for f, es in lexique.items() if any(e[0] == "NOM" for e in es)}
    candidates |= {f for f, c in treebank.items() if c["m"] + c["f"]}
    tables = {"words": {}, "context": {}}
    for form in sorted(candidates):
        for spelling in {form, ligatures(form)}:
            if not FORM.fullmatch(spelling) or len(spelling) < 2 or spelling in cues \
                    or re.search(r"-(là|ci)\b", spelling):    # -là and -ci don't join (gfont.py)
                continue
            got = learner.decide(spelling)
            if got:
                tables[got[0]][spelling] = got[1]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    header = (f"# Generated by french/genders/learn.py from {Path(args.lexique).name} and "
              + ", ".join(Path(p).name for p in args.treebank)
              + f"\n# anywhere {args.anywhere}, context {args.context}, floor {args.floor}, min-tokens "
              f"{args.min_tokens}, strong {args.strong}, add {args.add}, after {args.after}/{args.after_tokens}\n"
              "# Derived from Lexique 3.83 (New, Pallier et al., www.lexique.org) and Universal Dependencies "
              "French GSD, both CC BY-SA 4.0.\n")
    for name, table in tables.items():
        rows = "".join(f"{k}\t{v}\n" for k, v in sorted(table.items()))
        (out / f"{name}.tsv").write_text(header + rows, encoding="utf-8")
    by = {name: dict(collections.Counter(t.values())) for name, t in tables.items()}
    print(f"{len(candidates):,} candidate forms; words.tsv {len(tables['words']):,} {by['words']}, "
          f"context.tsv {len(tables['context']):,} {by['context']}", file=sys.stderr)


if __name__ == "__main__":
    main()

"""Order the rules of the font's lookups by how often lines use them.

A shaper tries a glyph's rules in order, and for each it walks to the
glyph the rule's context names, over every glyph the lookup skips: the
other tracks of a token, or whole tokens. A transducer's rule set has a
rule per state, up to several hundred, so finding the rule was most of the
work: HarfBuzz tried 64 rules (Fontlex Math: 106) for each one it applied.
HarfBuzz counts those steps too, and a version that allows few of them
stops applying lookups partway through a line (README.md, Chrome 160).

order() runs the lookups on some lines, counts the steps to each rule, and
moves the rules that take most of them to the front. The font does the same
as before:

- Rules change places only where at most one of them can match, since they
  look at the same places for different classes (in reverse chaining, for
  sets of glyphs with none in common).
- A context that no rule names, so that the lines reach the default rule
  after all the others (or none), gets a rule of its own that does what the
  default does.
- A line's first glyph has nothing before it, which no rule can say, so it
  fails every rule on its way to the default. Where that takes many steps,
  a small lookup before does it (first_glyphs): a glyph with any glyph
  before it is left alone, and any other gets the default.
- HarfBuzz looks two glyphs ahead before it tries a set of more than four
  rules, so a set's four most used go in a subtable of their own (few).

The lookups run here, in Python, and not in HarfBuzz, so building needs no
shaper and gives the same font everywhere.
"""

import copy
from collections import Counter, defaultdict

from fontTools.ttLib.tables import otTables as ot

IGNORE = {1: 0x0002, 2: 0x0004, 3: 0x0008}      # the lookup flag that skips a glyph class
FILTER = 0x0010
LEAST = 40      # steps a line that a lookup or subtable of its own has to save
FEW = 4         # rules in a set that HarfBuzz tries without looking ahead


def subtables(lk):
    return [getattr(st, "ExtSubTable", st) for st in lk.SubTable]


# Running the lookups ------------------------------------------------------------


class Runner:
    """Applies lookups to lines of glyph names. classes: a glyph's GDEF
    class; mark_sets: the mark filtering sets, by index."""

    def __init__(self, lookups, classes, mark_sets):
        self.lookups, self.classes, self.mark_sets = lookups, classes, mark_sets
        self.compiled = {}

    def visible(self, lk):
        """A predicate: whether the lookup sees a glyph."""
        flag, classes = lk.LookupFlag, self.classes
        marks = self.mark_sets[lk.MarkFilteringSet] if flag & FILTER else None
        cache = {}

        def see(g):
            r = cache.get(g)
            if r is None:
                c = classes(g)
                r = cache[g] = not flag & IGNORE.get(c, 0) and (c != 3 or marks is None or g in marks)
            return r
        return see

    def compile(self, i):
        """The lookup's kind, what apply() needs of it, visible(), and the
        glyphs it could change."""
        if i not in self.compiled:
            lk = self.lookups[i]
            data = subtables(lk)
            kind = type(data[0]).__name__
            if kind in ("SingleSubst", "MultipleSubst"):
                # (a glyph's first subtable is the one that counts)
                cover = data = {g: to for st in reversed(data) for g, to in st.mapping.items()}
            elif kind == "ChainContextSubst":
                data = [Format2(st) if st.Format == 2 else Format3(st) for st in data]
                cover = set().union(*(st.cover for st in data))
            elif kind == "ReverseChainSingleSubst":
                data = Reverse(data)
                cover = set().union(*(to for to, _, _ in data.subs))
            else:
                assert kind == "LigatureSubst", kind
                cover = set().union(*(st.ligatures for st in data))
            self.compiled[i] = kind, data, self.visible(lk), cover
        return self.compiled[i]

    def apply(self, i, line):
        """The line after the lookup (it may change `line`)."""
        kind, data, see, cover = self.compile(i)
        if not any(map(cover.__contains__, line)):
            return line
        if kind == "SingleSubst":
            return [data[g] if g in data and see(g) else g for g in line]
        if kind == "MultipleSubst":
            return [x for g in line for x in (data[g] if g in data and see(g) else (g,))]
        if kind == "LigatureSubst":
            return self.ligate(data, see, line)
        seen = [k for k, g in enumerate(line) if see(g)]
        if kind == "ReverseChainSingleSubst":
            data.apply(line, seen, see)
            return line
        return self.chain(data, see, line, seen)

    def ligate(self, subs, see, line):
        out, k = [], 0
        while k < len(line):
            g, hit = line[k], None
            for lig in [lig for st in subs for lig in st.ligatures.get(g, ())] if see(g) else []:
                at, p = [], k
                for want in lig.Component:
                    p += 1
                    while p < len(line) and not see(line[p]):
                        p += 1
                    if p >= len(line) or line[p] != want:
                        break
                    at.append(p)
                else:
                    hit = lig.LigGlyph, at
                    break
            end = k + 1
            if hit:
                g, at = hit
                end = max(at, default=k) + 1
            out.append(g)
            out += [line[p] for p in range(k + 1, end) if p not in at]
            k = end
        return out

    def chain(self, data, see, line, seen):
        j = 0
        while j < len(seen):
            r = None
            for st in data:
                r = st.match(line, seen, j)
                if r is not None:
                    break
            if r is None:
                j += 1
                continue
            records, length = r
            end, grown = seen[j + length - 1] + 1, False
            for at, i in records:
                k = seen[j + at]
                kind, to, sees, _ = self.compile(i)
                assert kind in ("SingleSubst", "MultipleSubst") and sees(line[k])
                if line[k] not in to:
                    continue
                new = to[line[k]]
                if kind == "SingleSubst":
                    line[k] = new
                else:
                    assert len(records) == 1            # (the others' places would move)
                    line[k:k + 1] = new
                    end, grown = end + len(new) - 1, True
            if grown:
                seen = [k for k, g in enumerate(line) if see(g)]
                j = next((n for n, k in enumerate(seen) if k >= end), len(seen))
            else:                       # (the lookup may not see what it put there)
                seen[j:j + length] = still = [k for k in seen[j:j + length] if see(line[k])]
                j += len(still)
        return line


class Format3:
    """A chaining rule with coverage tables."""

    def __init__(self, st):
        self.back, self.inp, self.ahead = ([set(c.glyphs) for c in cs] for cs in (
            st.BacktrackCoverage, st.InputCoverage, st.LookAheadCoverage))
        self.cover = self.inp[0]
        self.records = [(r.SequenceIndex, r.LookupListIndex) for r in st.SubstLookupRecord]

    def match(self, line, seen, j):
        n = len(self.inp)
        if line[seen[j]] not in self.inp[0] or j < len(self.back) or j + n + len(self.ahead) > len(seen):
            return None
        if all(line[seen[j + k]] in c for k, c in enumerate(self.inp + self.ahead)) and \
                all(line[seen[j - 1 - k]] in c for k, c in enumerate(self.back)):
            return self.records, n
        return None


class Format2:
    """A subtable of class-based chaining rules. steps[c]: the steps that one
    failed rule of class c's set costs, summed over the glyphs that tried the
    set, as {(classes before, classes after, the rule that matched, by index,
    or None): steps}. looks[c]: the same for looking two glyphs ahead."""

    def __init__(self, st):
        self.st, self.cover = st, set(st.Coverage.glyphs)
        self.back, self.inp, self.ahead = (cd.classDefs for cd in (st.BacktrackClassDef, st.InputClassDef,
                                                                   st.LookAheadClassDef))
        self.steps, self.looks = defaultdict(Counter), defaultdict(Counter)
        self.sets = {}          # class -> its rules, how far they look back and ahead, and what matched
        for c, cs in enumerate(st.ChainSubClassSet):
            if cs and cs.ChainSubClassRule:
                rules = cs.ChainSubClassRule
                self.sets[c] = (rules, max(len(r.Backtrack) for r in rules),
                                max(len(r.Input) + len(r.LookAhead) for r in rules), {})

    def match(self, line, seen, j):
        g = line[seen[j]]
        c = self.inp.get(g, 0)
        if g not in self.cover or c not in self.sets:
            return None
        rules, nb, na, cache = self.sets[c]
        before = [line[seen[j - 1 - k]] if k < j else None for k in range(nb)]
        after = [line[seen[j + 1 + k]] if j + 1 + k < len(seen) else None for k in range(na)]
        # the classes before, and after (as input and as lookahead); None past the line's ends
        key = tuple(tuple(None if x is None else cd.get(x, 0) for x in xs)
                    for xs, cd in ((before, self.back), (after, self.inp), (after, self.ahead)))
        if key not in cache:
            cache[key] = next((i for i, r in enumerate(rules) if matches(r, *key)), None)
        i = cache[key]
        self.steps[c][key[0], key[2], i] += seen[j] - (seen[j - 1] if j else -1)
        self.looks[c][key[0], key[2], i] += (seen[j + 2] if j + 2 < len(seen) else len(line)) - seen[j]
        if i is None:
            return None
        return [(x.SequenceIndex, x.LookupListIndex) for x in rules[i].SubstLookupRecord], 1 + len(rules[i].Input)


def matches(r, before, inputs, after):
    n, b, a = len(r.Input), len(r.Backtrack), len(r.LookAhead)
    return before[:b] == tuple(r.Backtrack) and inputs[:n] == tuple(r.Input) and after[n:n + a] == tuple(r.LookAhead)


class Reverse:
    """A reverse chaining lookup. steps: {(glyph, the one its context looks
    at, the subtable that matched): steps to that one}."""

    def __init__(self, subs):
        self.subs = [(dict(zip(st.Coverage.glyphs, st.Substitute)), [set(c.glyphs) for c in st.BacktrackCoverage],
                      [set(c.glyphs) for c in st.LookAheadCoverage]) for st in subs]
        self.side = -1 if self.subs[0][1] else 1
        self.steps = Counter()

    def apply(self, line, seen, see):
        for j in range(len(seen) - 1, -1, -1):
            g = line[seen[j]]
            for n, (to, back, ahead) in enumerate(self.subs):
                if g in to and len(back) <= j < len(seen) - len(ahead) and \
                        all(line[seen[j - 1 - k]] in c for k, c in enumerate(back)) and \
                        all(line[seen[j + 1 + k]] in c for k, c in enumerate(ahead)):
                    k = j + self.side
                    if 0 <= k < len(seen):
                        self.steps[g, line[seen[k]], n] += abs(seen[k] - seen[j])
                    line[seen[j]] = to[g]
                    if not see(to[g]):
                        del seen[j]
                    break


# Writing rules ------------------------------------------------------------------


def rule(back, ahead, records):
    """A rule for a glyph after and before these classes (nearest first)."""
    r = ot.ChainSubClassRule()
    r.Backtrack, r.BacktrackGlyphCount = list(back), len(back)
    r.Input, r.InputGlyphCount = [], 1
    r.LookAhead, r.LookAheadGlyphCount = list(ahead), len(ahead)
    r.SubstLookupRecord = []
    for x in records:
        rec = ot.SubstLookupRecord()
        rec.SequenceIndex, rec.LookupListIndex = x.SequenceIndex, x.LookupListIndex
        r.SubstLookupRecord.append(rec)
    r.SubstCount = len(r.SubstLookupRecord)
    return r


def class_def(classes):
    cd = ot.ClassDef()
    cd.classDefs = classes
    return cd


def with_sets(st, sets, n):
    """The subtable `st` with the rules `sets` ({class: rules}, of n
    classes); it shares everything else with it. (Lookups may share rule
    sets, so none is changed in place.)"""
    st = copy.copy(st)
    st.ChainSubClassSet = []
    for c in range(n):
        cs = None
        if sets.get(c):
            cs = ot.ChainSubClassSet()
            cs.ChainSubClassRule, cs.ChainSubClassRuleCount = sets[c], len(sets[c])
        st.ChainSubClassSet.append(cs)
    st.ChainSubClassSetCount = n
    return st


# What order() does to a lookup --------------------------------------------------


def shape(rules):
    """How many of a set's rules look farthest back and ahead, all of them
    before the others (the default); 0 if the set isn't like that. At most
    one of them can match: of two at the same classes, the first, which
    ranking them leaves first."""
    far = max(len(r.Backtrack) for r in rules), max(len(r.LookAhead) for r in rules)
    n = next((i for i, r in enumerate(rules) if (len(r.Backtrack), len(r.LookAhead)) != far), len(rules))
    return n if any(far) and not any(r.Input for r in rules) else 0


def order_rules(rules, steps, looks, last):
    """A set's rules, those that take most steps first. `last`: no later
    subtable has the set's glyphs (it gets its turn where this one has no
    rule, and one that does nothing would stop it). Returns the rules, how
    many are new, and what looking ahead cost those that lines used."""
    n = shape(rules)
    if n < 2:
        return rules, 0, {}
    taken, ahead_of, new = Counter(), Counter(), []
    for (back, ahead, i), k in steps.items():
        if i is not None and i < n:
            taken[i] += k
            ahead_of[i] += looks[back, ahead, i]
        elif None not in back + ahead and (last or i is not None):
            new.append((k, looks[back, ahead, i],
                        rule(back, ahead, rules[i].SubstLookupRecord if i is not None else [])))
    ranked = [(taken[i], ahead_of[i], r) for i, r in enumerate(rules[:n])] + new
    ranked.sort(key=lambda x: -x[0])            # (stable: rules no line used keep their order)
    return [r for *_, r in ranked] + rules[n:], len(new), {id(r): look for k, look, r in ranked if k}


def few(sets, looks, least):
    """Takes the rules that lines use most, up to FEW a set, out of the sets
    ({class: ordered rules}) that have more than that. Returns them, as sets
    for a subtable of their own; none if that saves fewer than `least` steps."""
    first = {c: [r for r in rules[:FEW] if id(r) in looks] for c, rules in sets.items() if len(rules) > FEW}
    if sum(looks[id(r)] for rules in first.values() for r in rules) < least or not any(first.values()):
        return {}
    for c, rules in first.items():
        sets[c] = sets[c][len(rules):]
    return first


def first_glyphs(lk, data, run, coverage, least):
    """A lookup to go before `lk` that gives a line's first glyph (the first
    `lk` sees) the default rule, where `lk` would try all the others first;
    None where that saves fewer than `least` steps, or `lk` would change
    the glyph again."""
    kinds, decided, made, saved = {}, set(), set(), 0       # kinds: what a default does -> its records and glyphs
    for st in data:
        for c, (rules, nb, na, _) in st.sets.items():
            default = next((r for r in rules if not r.Backtrack), None)
            if default is None:
                continue                        # nothing for a first glyph: a later subtable's turn
            glyphs = [g for g in st.cover if st.inp.get(g, 0) == c and g not in decided]
            decided.update(glyphs)
            records = default.SubstLookupRecord
            if (nb, na) != (1, 0) or not records:
                continue
            for (back, _, _), k in st.steps[c].items():
                # what it saves on a first glyph, less what the lookup costs on the others
                saved += k * (len(rules) - 2) if back == (None,) else -2 * k
            kinds.setdefault(tuple((r.SequenceIndex, r.LookupListIndex) for r in records),
                             (records, []))[1].extend(glyphs)
            for r in records:
                kind, to, *_ = run.compile(r.LookupListIndex)
                for g in glyphs:
                    if g in to:
                        made.update([to[g]] if kind == "SingleSubst" else to[g])
    if not kinds or saved < least or any(made & st.cover for st in data):
        return None
    st = ot.ChainContextSubst()
    st.Format = 2
    # (no glyph has a class here, so class 0 before means any glyph)
    st.BacktrackClassDef, st.LookAheadClassDef = class_def({}), class_def({})
    st.InputClassDef = class_def({g: c + 1 for c, (_, gs) in enumerate(kinds.values()) for g in gs})
    st.Coverage = coverage(st.InputClassDef.classDefs)
    new = ot.Lookup()
    new.LookupType, new.LookupFlag, new.SubTableCount = 6, lk.LookupFlag, 1
    new.SubTable = [with_sets(st, {c + 1: [rule((0,), (), []), rule((), (), records)]
                                   for c, (records, _) in enumerate(kinds.values())}, len(kinds) + 1)]
    if lk.LookupFlag & FILTER:
        new.MarkFilteringSet = lk.MarkFilteringSet
    return new


def order_reverse(subs, steps, coverage, least):
    """A reverse chaining lookup's subtables, those that take most steps
    first, and before them, where that saves `least` steps, one that does
    what the default does next to the glyphs no other subtable names."""
    n = next((i for i, st in enumerate(subs) if not st.BacktrackCoverage and not st.LookAheadCoverage), len(subs))
    sides = {(len(st.BacktrackCoverage), len(st.LookAheadCoverage)) for st in subs[:n]}
    if n < 2 or sides not in ({(1, 0)}, {(0, 1)}):
        return subs
    side = "BacktrackCoverage" if sides == {(1, 0)} else "LookAheadCoverage"
    near = [getattr(st, side)[0].glyphs for st in subs[:n]]
    named = set().union(*near)
    if len(named) != sum(map(len, near)):
        return subs
    covers = [set(st.Coverage.glyphs) for st in subs[:n]]
    taken, free, saved = Counter(), set(), 0
    for (g, x, i), k in steps.items():
        if i < n:
            taken[i] += k
        elif i == n and x not in named:
            free.add(x)
            saved += k * sum(g in c for c in covers)
    ranked = [subs[i] for i in sorted(range(n), key=lambda i: -taken[i])] + subs[n:]
    if free and saved >= least:
        st = copy.copy(subs[n])
        setattr(st, side, [coverage(free)])
        st.BacktrackGlyphCount, st.LookAheadGlyphCount = len(st.BacktrackCoverage), len(st.LookAheadCoverage)
        ranked.insert(0, st)
    return ranked


def insert(lookups, top, before):
    """The lookups with the new ones ({index: the lookup to put before it}),
    and the feature's list: rules call lookups by index, so every rule's
    records change."""
    at, out, first = {}, [], {}
    for i, lk in enumerate(lookups):
        if i in before:
            first[i] = len(out)
            out.append(before[i])
        at[i] = len(out)
        out.append(lk)
    records = {}                # (by id: subtables may share rules)
    for lk in out:
        for st in subtables(lk):
            if type(st).__name__ == "ChainContextSubst":
                for r in [st] if st.Format == 3 else [r for cs in st.ChainSubClassSet if cs
                                                      for r in cs.ChainSubClassRule]:
                    records.update((id(rec), rec) for rec in r.SubstLookupRecord)
    for rec in records.values():
        rec.LookupListIndex = at[rec.LookupListIndex]
    return out, [x for i in top for x in ([first[i]] if i in first else []) + [at[i]]]


def order(lookups, top, classes, mark_sets, coverage, lines):
    """Orders the rules of `lookups`, of which the feature's list `top` runs,
    for `lines` (lists of glyph names). coverage: glyphs -> a coverage table.
    Returns the lookups and the list, the lines as the lookups leave them,
    and counts of what it added."""
    run = Runner(lookups, classes, mark_sets)
    lines = [list(x) for x in lines]
    added, before, least = Counter(), {}, LEAST * len(lines)
    for i in top:
        lines = [run.apply(i, x) for x in lines]
        lk, (kind, data, *_) = lookups[i], run.compile(i)
        if kind == "ReverseChainSingleSubst":
            subs = order_reverse(subtables(lk), data.steps, coverage, least)
            added["subtables for the default"] += len(subs) - len(lk.SubTable)
        elif kind == "ChainContextSubst" and all(isinstance(st, Format2) for st in data):
            new = first_glyphs(lk, data, run, coverage, least)
            if new:
                before[i] = new
            subs = []
            for n, st in enumerate(data):
                later = set().union(*(x.cover for x in data[n + 1:])) & st.cover
                sets, looks, size = {}, {}, len(st.st.ChainSubClassSet)
                for c, (rules, *_) in st.sets.items():
                    last = not any(st.inp.get(g, 0) == c for g in later)
                    sets[c], rules_added, used = order_rules(rules, st.steps[c], st.looks[c], last)
                    added["rules"] += rules_added
                    looks.update(used)
                first = few(sets, looks, least)
                if first:
                    added["subtables of few rules"] += 1
                    subs.append(with_sets(st.st, first, size))
                subs.append(with_sets(st.st, sets, size))
        else:
            continue
        lk.SubTable, lk.SubTableCount = subs, len(subs)
    added["lookups for first glyphs"] = len(before)
    return *insert(lookups, top, before), lines, added

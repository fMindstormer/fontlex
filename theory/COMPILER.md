# Checked cascade synthesis

The first compiler milestone turns the cascade experiment into a reusable
pipeline: machine → bounded congruence search → equivalence check → font
encodings → real-engine checks → measured selection.

## Run it

From the repository root, after installing `requirements.txt`:

```sh
python theory/synthesize.py compile theory/examples/reset-six.json --out /tmp/fontlex-reset-six
python theory/synthesize.py compile theory/examples/reset-six.json --out /tmp/fontlex-reset-bytes \
  --objective font_bytes --shaper harfbuzz --shaper coretext
python theory/synthesize.py check source.json candidate.json
python -m unittest discover -s tests -p test_cascade.py
```

Core Text needs macOS and `requirements-macos.txt`. HarfBuzz is the default.
The output directory must be new. It contains `machine.ttf`,
`annotations.json` (glyph → original character and output label), and
`report.json` with the input machine, selected candidate, partitions,
search limits, completeness, equivalence results, engine checks and costs.
The font colors each character according to its output label; `null` leaves
its appearance unchanged. The example labels `q0` through `q5` encode the
state before consuming a character, which is determined by the character
to its right.

## Input and scope

Input is a deterministic synchronous transducer: exactly one output label
per input symbol, including `null`. State indices are zero-based. For example:

```json
{
  "alphabet": ["a", "b"],
  "start": 0,
  "transitions": [[1, 0], [0, 0]],
  "outputs": [[null, "even"], [null, "odd"]]
}
```

`transitions[state][symbol_index]` gives the next state;
`outputs[state][symbol_index]` gives the current character's label. This
machine marks `b` according to the parity of the `a`s immediately to its
right. The font consumes the displayed text **right to left**. A counterexample
from `check` is in **consumption order**, so reverse it to display it.

The pure machine model supports arbitrary distinct string symbols. The
font backend supports single printable ASCII characters in **one
left-to-right shaping run**, using the included JetBrains Mono base. Only
strings over the declared alphabet are covered. Run boundaries reset the
machine. There are no epsilon transitions, initial/final outputs, string
replacement, Unicode segmentation model, or positioning outputs in this
milestone. Supplied states are not minimized or trimmed; their count is the
basis of search costs, including unreachable states.

## The search gap and its regression

A transition-compatible partition is an equivalence relation preserved by
every input transition. Merging a single pair of states and propagating
that merge gives a **principal congruence**. There can be other congruences:
take the equivalence closure of the union of two or more principal ones.

`machines.search_partitions` seeds identity and universal partitions, computes
pair closures, then closes the pair closures under joins with each other,
cheapest partition first, so a search stopped by a limit has spent its joins
near the best candidates. Identity and universal partitions are never joined:
joining with them changes nothing or gives the universal partition back.
Every congruence is a join of the pair closures it contains. Thus completing
this enumeration covers all compatible partitions. It does not impose
equal outputs within a block: the back component preserves those distinctions.

`examples/reset-six.json` is a regression for the old search: all six states
are reachable, each symbol resets to a fixed state, and the states have
distinct outputs. Every one of the **203** set partitions is compatible.
The **15** principal partitions have best front-plus-back cost **7**. A
partition into two blocks of three has cost **5**, which the joined search
finds. Its cost meets the lower bound
`min(k + ceil(n/k), k=1..n)`, proving the optimum in this architecture.

Tests independently enumerate set partitions, rather than reusing the search
algorithm. They compare against every two-symbol transition table with up
to three states, plus 50 seeded random tables up to six states, and check
every cascade of the reset example for equivalence.

Defaults bound search to 100,000 pair closures, 20,000 joins and 2,000
partitions. Change these with `--max-pairs`, `--max-joins` and
`--max-partitions`; `--workers` parallelizes pair closures. A stopped search
always reports `complete: false`. It may still prove the minimum state sum
if a candidate meets the counting lower bound. Neither result proves a
minimum font size or an optimum among arbitrary multi-stage decompositions.

## What the checks establish

`machines.equivalent` traverses the reachable synchronized product of two
machines and compares their output labels on each transition. Completion
proves equal output traces on **all finite words**, not just sampled inputs.
A mismatch returns a shortest distinguishing word. Reordered alphabets and
nonzero initial states are supported; unreachable differences do not matter.
A product-state cap returns `equivalent: null` with a reason, never success.
The `check` command exits 0 for equivalence, 1 for a mismatch, and 2 for an
inconclusive result or invalid input.

Compilation requires successful equivalence checking. Tests deliberately
corrupt cascade transitions and labels and verify that the checker rejects
them. This is an exact check implemented in Python, not a proof-assistant
certificate, and it proves the **abstract cascade**, not the generated GSUB
binary or an engine's implementation.

The font check is separate: for every reachable source transition it tests
a word reaching that transition, then adds seeded random words of up to
160 characters. It compares every output character and label in the chosen
shapers, and checks the total advance against the same font with GSUB removed.
Unit tests also exhaust short words and cover spaces, shared input
classes, null labels and nonzero starts. Native engine limits still apply
to longer runs. DirectWrite can be requested on Windows; it has not been
validated for this backend in the initial milestone.

## Measure the target, not just the state sum

The compiler builds flat baselines and the best `--candidates` partitions
(default 3), each with both character variants and separate state slots.
It records total/added glyphs, font bytes, GSUB bytes and lookup count.
`--objective glyphs|font_bytes|gsub_bytes` chooses the best measured candidate;
it does not claim an exhaustive search over font implementations. Ties are
resolved by font bytes and candidate name. No shaping-speed claim is made.

With the pinned dependencies and bundled base font, the reset example gives:

| Construction | Machine state sum | Added glyphs | GSUB bytes | Font bytes |
|---|---:|---:|---:|---:|
| Flat, variants | 6 | 78 | 444 | 168,924 |
| Flat, slots | 6 | 78 | 2,452 | 170,904 |
| Cascade 2 + 3, variants | 5 | 90 | 458 | 169,184 |
| Cascade 2 + 3, slots | 5 | 72 | 2,442 | 170,796 |

All eight default candidates (two baselines and three partitions in two
encodings) passed 236 distinct words each in HarfBuzz and Core Text. Slots
win by glyph count; flat variants win by bytes. Fewer component states alone
do not imply a smaller font.

The existing `cascade.py serial` workload also uses the corrected search
and equivalence gate, while retaining its specialized link-tail emitter and
independent grammar oracle. The old pair-only search chose 35 + 24 (59
states), and so did this search while it joined in label order: its 20,000
joins expanded only the first 47 of 425 partitions. Joining cheapest first,
at the default limits it finds 1,185 partitions on that 364-state workload,
stops at the join limit, and selects 23 + 26 (49 states), which measures
smaller and faster too: 420 glyphs instead of 519, and about 16% less time
per character in HarfBuzz and Core Text. Equivalence checks all 364
reachable product states. The run reports **best found**, with a counting
lower bound of 39, not a global optimum.

## Exact state-sum search

Run the link-tail proof from the repository root with Python alone.

```sh
python theory/cascade.py serial --exact --no-font
```

Drop `--no-font` to build the selected cascade and run the usual shaping
checks. The default `serial` search stays bounded. Its three `--max-*`
options cannot be combined with `--exact`. Use `--workers` before `serial`
to parallelize pair closures in either mode.

`exact_cascade.exact_partitions(table)` returns every minimizing partition,
up to block names, in `machines.rank` order. It uses only the transitions.
Each worker uses quadratic space for its pair cache. The solver keeps
all optimal partitions in memory. Even the output size can be exponential.
Use the bounded search when a fixed work budget matters.

### A lower bound for each back size

For states x and y, let d(x,y) be the largest block in the least congruence
that identifies them. Every compatible partition putting them together
contains that congruence. At back capacity b, pairs with d(x,y) > b are
therefore incompatible. A clique of such pairs needs one front state per
vertex. A greedy clique suffices for a valid lower bound.

For a cutoff C we only need min(d(x,y), C) to decide every edge for
b < C. Propagation stops as soon as a block reaches C or a forced pair
has already been shown to reach C. Each worker records those pairs locally.

Connect the pairs with d(x,y) ≤ b. Each block stays
within a connected component of this graph. A component of size s needs
at least ceil(s/b) blocks. Sum over components and take the larger of
this bound and the clique size.

| Back capacity | Front states required, at least | State sum, at least |
|---|---:|---:|
| 1–23 | 53 | 54 |
| 24–25 | 24 | 48 |
| 26–29 | 23 | 49 |
| 30–39 | 20 | 50 |
| 40–364 | ceil(364/b) | 50 |

Only **24 + 24** can attain 48. At b = 24 the components have sizes
8 (eight times), 22 (four), 24 (four), 26 (once) and 30 (three).
Sixteen must each form one block. Each of the four larger components
must split into two.

### Finding all ties

The initial cutoff is twice the integer square root of the state count
plus two, capped at n + 1. The search tries increasing state sums strictly
below the smallest b + ceil(n/b) for omitted capacities b ≥ C. If no
solution appears, double C up to n + 1 and resume at the first untested
sum. Widening before equality preserves ties. For link tails, C = 40
already excludes every omitted capacity at cost 48.

For each budget pair that survives the graph bounds, the solver reserves the minimum
number of blocks needed by later components. When there is no slack, it
first closes every forced one-block component under transitions.

In a fixed order, take the first state whose class has no representative.
It either starts a block or belongs to exactly one existing block in its
component. In the latter case join in the principal congruence of that
pair. Reject a branch if a block overflows or two representatives become
equal. These choices cover every feasible partition once. All remaining
equalities are forced by transitions. The first feasible sum gives the
optimum, after checking every budget pair at that sum for ties.

The link-tail machine has **16** minimizing partitions. For the font demo
we break ties by the smallest sum of squared block sizes. The resulting
front tracks the five title states T1, Tdq, Tsq, Tpar and T2 of the forward
grammar. Their backward subsets take 24 values. This interpretation is
independent of the search, which never reads the grammar.

The default tests rebuild the machine, check all 364 reachable product
states for each optimum and independently reconstruct the five-bit
partition from the grammar. To run just the exact search tests, use

```sh
python -m unittest discover -s tests -p test_cascade.py -k ExactSearchTests
```

The proof covers the state sum for two-component partition cascades.
The font emitter, shaping checks and timing measurements are separate.

Next work can add better candidate ranking, recursive decompositions and
larger benchmark families on top of this checked baseline. Binary-level
equivalence, full Unicode runs, engine-speed optimization and an experiment
comparing agent-assisted development with hand development remain separate
research tasks.

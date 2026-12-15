"""Exact state-sum search for two-component partition cascades.

Unlike machines.search_partitions, this enumerates all minimum-cost ties
only. There is no work limit. Even the output can be exponential.
"""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from machines import closure, join, rank, validate_table


def _sizes(table, i):
    return [max(Counter(closure(table, i, j)).values()) for j in range(i)]


def _thresholds(table, workers):
    """Smallest back capacity allowing each pair to share a front state."""
    rows = range(len(table))
    if workers == 1:
        return [_sizes(table, i) for i in rows]
    with ProcessPoolExecutor(workers) as pool:
        return list(pool.map(_sizes, [table] * len(table), rows))


def _bound(sizes, capacity):
    """Return a lower bound on the front size and the possible-merge components."""
    # Components of the complement of the incompatibility graph. No block
    # can span components. Within one, pairs can still be incompatible.
    neighbors = [set() for _ in sizes]
    clique = []
    for i, row in enumerate(sizes):
        for j, size in enumerate(row):
            if size <= capacity:
                neighbors[i].add(j)
                neighbors[j].add(i)
        if neighbors[i].isdisjoint(clique):
            clique.append(i)

    groups = []
    seen = set()
    for i in range(len(sizes)):
        if i in seen:
            continue
        group = {i}
        todo = [i]
        while todo:
            new = neighbors[todo.pop()] - group
            group.update(new)
            todo.extend(new)
        seen.update(group)
        groups.append(sorted(group))
    need = sum((len(g) + capacity - 1) // capacity for g in groups)
    return max(need, len(clique)), groups


def _partitions(table, groups, capacity, budget):
    """Enumerate feasible partitions with at most budget blocks.

    A node records forced equalities (a congruence) and one representative
    per block already opened. Representatives must stay pairwise distinct.
    """
    minimum = [(len(g) + capacity - 1) // capacity for g in groups]
    limit = budget - sum(minimum)
    labels = tuple(range(len(table)))
    if limit == 0:
        # Every component must use exactly its minimum. Propagate all
        # forced one-block components before branching on the others.
        for g, count in zip(groups, minimum):
            if count == 1:
                for x in g[1:]:
                    if labels[x] != labels[g[0]]:
                        labels = join(labels, closure(table, x, g[0]))

    # Process components consecutively. Reserve space for later components.
    order = []
    for g, count in zip(groups, minimum):
        limit += count
        members = set(g)
        for x in g:
            order.append((x, members, limit))
    stack = [(labels, (), 0)]
    while stack:
        labels, reps, pos = stack.pop()
        used = {labels[r] for r in reps}
        if len(used) != len(reps) or max(Counter(labels).values()) > capacity:
            continue
        while pos < len(order) and labels[order[pos][0]] in used:
            pos += 1
        if pos == len(order):
            yield labels
            continue
        x, members, limit = order[pos]
        if len(reps) < limit:
            stack.append((labels, reps + (x,), pos + 1))
        for r in reversed(reps):
            # Only representatives of the current component can be used.
            if r not in members:
                break
            merged = join(labels, closure(table, x, r))
            stack.append((merged, reps, pos + 1))


def exact_partitions(table, *, workers=1):
    """Return all optimal canonical partitions in machines.rank order."""
    validate_table(table)
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")
    sizes = _thresholds(table, workers)
    n = len(table)
    bounds = {}
    for capacity in range(1, n + 1):
        bounds[capacity] = _bound(sizes, capacity)
    # Identity and universal both cost n + 1. At the first feasible sum
    # a solution necessarily uses both budgets in full.
    for cost in range(min(b + k for b, (k, _) in bounds.items()), n + 2):
        solutions = []
        for b, (k, groups) in bounds.items():
            if k + b <= cost:
                solutions.extend(_partitions(table, groups, b, cost - b))
        if solutions:
            return tuple(sorted(solutions, key=rank))
    raise RuntimeError("no feasible partition, even at the identity cost")

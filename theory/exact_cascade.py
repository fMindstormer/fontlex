"""Exact state-sum search for two-component partition cascades.

Unlike machines.search_partitions, this enumerates all minimum-cost ties
only. There is no work limit. Even the output can be exponential.
"""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from math import isqrt

from machines import closure, join, rank, validate_table


def _pair_size(table, i, j, cutoff, blocked):
    """Largest forced block, clipped at cutoff. Roots store negative sizes."""
    parent = [-1] * len(table)
    todo = [(i, j)]
    largest = 1
    while todo:
        x, y = todo.pop()
        if x == y:
            continue
        # The current congruence must contain the closure of every forced
        # pair, including those we have already proved reach the cutoff.
        if blocked[x][y]:
            return cutoff
        while parent[x] >= 0:
            x = parent[x]
        while parent[y] >= 0:
            y = parent[y]
        if x == y:
            continue
        if parent[x] > parent[y]:
            x, y = y, x
        parent[x] += parent[y]
        parent[y] = x
        if -parent[x] >= cutoff:
            return cutoff
        largest = max(largest, -parent[x])
        todo.extend(zip(table[x], table[y]))
    return largest


def _threshold_rows(table, cutoff, rows):
    # The cache is private to a worker. Missing entries only cost extra work.
    blocked = [bytearray(len(table)) for _ in table]
    result = []
    for i in rows:
        row = []
        for j in range(i):
            size = _pair_size(table, i, j, cutoff, blocked)
            if size == cutoff:
                blocked[i][j] = blocked[j][i] = 1
            row.append(size)
        result.append((i, row))
    return result


def _thresholds(table, cutoff, workers):
    """Return min(d(i,j), cutoff), sufficient for all capacities below cutoff."""
    n = len(table)
    workers = min(n, workers)
    if workers == 1:
        return [row for _, row in _threshold_rows(table, cutoff, range(n))]
    # Stripe the triangular work across processes, keeping each cache warm.
    with ProcessPoolExecutor(workers) as pool:
        jobs = [pool.submit(_threshold_rows, table, cutoff, range(i, n, workers))
                for i in range(workers)]
        sizes = [None] * n
        for job in jobs:
            for i, row in job.result():
                sizes[i] = row
    return sizes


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
    n = len(table)
    cutoff = min(n + 1, 2 * isqrt(n) + 2)
    bounds = {}
    start = 2
    while True:
        sizes = _thresholds(table, cutoff, workers)
        for b in range(len(bounds) + 1, cutoff):
            bounds[b] = _bound(sizes, b)

        # Search strictly below the counting bound for every omitted back
        # capacity. Equality requires widening first so we cannot miss ties.
        # With all capacities covered, identity guarantees a cost <= n + 1.
        stop = min((b + (n + b - 1) // b for b in range(cutoff, n + 1)), default=n + 2)
        for cost in range(start, stop):
            solutions = []
            for b, (k, groups) in bounds.items():
                if k + b <= cost:
                    solutions.extend(_partitions(table, groups, b, cost - b))
            if solutions:
                return tuple(sorted(solutions, key=rank))
        if cutoff > n:
            break
        start = stop
        cutoff = min(n + 1, 2 * cutoff)
    raise RuntimeError("no feasible partition, even at the identity cost")

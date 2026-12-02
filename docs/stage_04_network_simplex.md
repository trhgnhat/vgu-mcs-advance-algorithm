# Stage 04: Network Simplex Minimum-Cost Flow

## Contents

1. [Assignment connection](#1-assignment-connection)
2. [Algorithm selection rationale](#2-algorithm-selection-rationale)
3. [Mathematical formulation](#3-mathematical-formulation)
4. [Supported and unsupported input](#4-supported-and-unsupported-input)
5. [Public contract](#5-public-contract)
6. [Circulation transformation and Phase I initialization](#6-circulation-transformation-and-phase-i-initialization)
7. [Spanning-tree basis](#7-spanning-tree-basis)
8. [Node potentials and reduced costs](#8-node-potentials-and-reduced-costs)
9. [Entering arc, fundamental cycle, leaving arc](#9-entering-arc-fundamental-cycle-leaving-arc)
10. [Pivots and bound flips](#10-pivots-and-bound-flips)
11. [Pseudocode](#11-pseudocode)
12. [Worked numerical example](#12-worked-numerical-example)
13. [Correctness proofs](#13-correctness-proofs)
14. [Termination and degeneracy](#14-termination-and-degeneracy)
15. [Complexity](#15-complexity)
16. [Tests and reference comparisons](#16-tests-and-reference-comparisons)
17. [Deviations from the task specification](#17-deviations-from-the-task-specification)
18. [Limitations](#18-limitations)
19. [Short review questions and answers](#19-short-review-questions-and-answers)

## 1. Assignment connection

The assignment requires two classical minimum-cost-flow methods. Stage 03
implemented successive shortest paths (SSP). This stage implements the second
one, a two-phase primal Network Simplex, from scratch.

**Source versus design.** Lecture 7 supplies the residual-network and
augmentation foundations that a pivot reuses. Paper 1 defines the problem and
places classical methods in context. The circulation transformation, Phase I,
spanning-tree basis, potentials, pivot rules, and anti-cycling argument are
**repository implementation decisions** justified by the proofs in this
document; they are not taught by the lecture and are not Paper 1's algorithm.

### Lecture 7 references

`Uploaded_Lecture07_graph_theory_advanced.pdf` (183 PDF pages). The first
column holds PDF viewer pages; the second holds the printed slide labels
(`N / 162`). Every row was checked against the supplied PDF.

| PDF pages | Printed slides | Concept reused | Where Stage 04 uses it |
|---|---|---|---|
| 123-124 | 113-114 | Capacity constraint and flow conservation. | Feasibility of the extended network (Theorem 1). |
| 128 | 118 | Forward residual `capacity - flow`; backward residual `flow`. | Eligible residual directions (Section 9) and cycle residuals. |
| 129-132 | 119 | Rerouting cancels flow on backward arcs. | Fundamental cycles traverse arcs backward to decrease flow. |
| 133-134 | 120-121 | Bottleneck augmentation preserves feasibility. | Pivot amount `theta`; Theorem 2. |
| 136-137 | 123-124 | Integer capacities give integer augmentations. | Flows stay integral; a nondegenerate pivot lowers cost by at least 1. |
| 138-142 | 125-129 | Optimality certified by a residual-network condition. | Analogy only: Theorem 4 uses "no negative residual cycle". |

Lecture 7 does **not** teach minimum-cost flow, reduced costs, potentials,
spanning-tree bases, Phase I, or Network Simplex.

### Paper 1 references (verified against the supplied PDF)

`[2025] Maximum Flow and Minimum-Cost Flow in Almost-Linear Time.pdf`:

- **PDF page 2 (printed 19:2), Section 1.** Problem: minimize `c^T f` subject
  to `u^-_e <= f_e <= u^+_e` and `B^T f = d`, where `B((a,b),v)` is `+1` at
  the tail and `-1` at the head. Hence `d_v = outflow(v) - inflow(v)`, which is
  exactly the Stage 01 `balance` convention used here.
- **PDF page 9 (printed 19:9), Section 3.2 "Minimum-cost Flows".** The paper
  states that generalizations of the Hungarian algorithm run in roughly
  `O((n + F) m)` time, where `F` is the total flow sent, and that "algorithms
  with similar running time guarantees include many variants of network
  simplex". This is a statement about *some* variants in the literature; it is
  not a guarantee for this project's pivot rule.
- The reference attached to "network simplex" on page 9 is `[6]`, which the
  bibliography lists as Ahuja, Goldberg, Orlin, Tarjan, *Finding minimum-cost
  flows by double scaling* (1992). That is a scaling paper, so it is not a
  direct source for the Network Simplex method used here.

Paper 1 does not describe or implement this Network Simplex, and Stage 04
does not inherit its almost-linear running time.

## 2. Algorithm selection rationale

- It is a classical method fundamentally different from SSP: SSP keeps
  optimality and moves toward feasibility; primal Network Simplex keeps
  feasibility and moves toward optimality.
- It handles signed costs with finite capacities, which SSP's Dijkstra step
  cannot.
- Every result comes with node potentials, an optimality certificate that
  tests can check without any reference solver.

## 3. Mathematical formulation

For a directed graph with original edges `e = (u, v)`:

```text
minimize    sum(unit_cost(e) * flow(e))
subject to  0 <= flow(e) <= capacity(e)
            outflow(v) - inflow(v) = balance(v)     for every vertex v
            sum(balance(v)) = 0
```

All data are integers. Positive balances are supplies, negative balances are
demands.

## 4. Supported and unsupported input

Supported (beyond Stage 01 validation): integer balances, capacities and
costs (booleans rejected); **negative**, zero and positive costs; multiple
supplies and demands; parallel and opposite-direction edges; zero-capacity
edges; zero total demand (including optimal circulations around negative
cycles); disconnected networks.

Unsupported: positive `lower_capacity` is rejected with `ValueError`.
Stage 01 already rejects self-loops, non-integer values, negative capacities,
and unbalanced totals. Infinite capacities cannot be expressed in the model.

The solver never coerces values, changes balances, removes edges, or mutates
the input network.

## 5. Public contract

`src/renewable_routing/network_simplex.py`:

```python
@dataclass(frozen=True)
class NetworkSimplexResult:
    flow: dict[str, int]          # original edge ID -> flow
    total_cost: int
    required_flow: int            # sum of positive balances
    potentials: dict[str, int]    # optimality certificate, original vertices only
    phase1_pivots: int            # iterations, including bound flips
    phase2_pivots: int
    degenerate_pivots: int        # iterations with theta = 0


def validate_network_simplex_input(network: FlowNetwork) -> None: ...

def solve_network_simplex(
    network: FlowNetwork, *, check_invariants: bool = False
) -> NetworkSimplexResult: ...
```

Stage 03's `MinimumCostFlowResult` has `sent_flow` and `augmentations`,
which have no Network Simplex meaning, so Stage 04 uses its own result type.
It reuses Stage 03's `InfeasibleFlowError`. No earlier public API changed.

`check_invariants=True` asserts every basis invariant after every pivot; the
tests use it.

## 6. Circulation transformation and Phase I initialization

Add a private root `R` (balance 0). For each original vertex `v`:

| Balance | Artificial arc | Initial flow |
|---|---|---|
| `balance(v) >= 0` | `v -> R` | `balance(v)` |
| `balance(v) < 0` | `R -> v` | `-balance(v)` |

Original edges start at flow 0. Then `v` sends exactly `balance(v)` through
its artificial arc, so every original vertex satisfies its balance, and `R`
receives `sum of positive balances` and sends `sum of |negative balances|`,
which are equal. The `n` artificial arcs form a star, i.e. a spanning tree of
the `n + 1` vertices.

**Phase I costs:** original edges 0, artificial arcs 1. **Phase I artificial
capacity:** unbounded. The Phase I objective is the total artificial flow,
initially `2 F` where `F = sum of positive balances`.

**Phase II setup:** if Phase I ends with zero artificial flow, every
artificial arc gets capacity 0 and cost 0 and original costs are restored.
Artificial arcs that are still basic stay in the tree as bookkeeping arcs.
With capacity 0 both residual directions are 0, so they can never carry flow
and never re-enter. The artificial root and its arcs never appear in the
result.

## 7. Spanning-tree basis

The basis is a set of `n` arc indices (extended network has `n + 1`
vertices). After every basis change, a breadth-first search from `R` rebuilds
parent pointers, depths, and potentials. The search fails unless it reaches
every vertex, so "exactly `n` arcs and connected" is checked each time, which
implies acyclic. Arcs are identified by index, never by endpoints, so
parallel edges stay independent.

Every nonbasic arc is at a bound: flow 0 or flow equal to capacity.

**Strong feasibility (Cunningham).** A tree is strongly feasible when every
vertex can send a positive amount of flow to `R` along its tree path. In
Phase II the zero-capacity artificial arcs into `R` are exempt: every vertex
can send positive flow up to its top ancestor (a child of `R`). The initial
star is strongly feasible: an arc `v -> R` has unbounded residual toward `R`,
and an arc `R -> v` carries `-balance(v) > 0`, which can be decreased.

## 8. Node potentials and reduced costs

```text
reduced_cost(e) = cost(e) + pi(tail) - pi(head),   pi(R) = 0
```

Tree arcs have reduced cost 0, which fixes the potentials during the BFS: for a
tree arc `parent -> child`, `pi(child) = pi(parent) + cost`; for a tree arc
`child -> parent`, `pi(child) = pi(parent) - cost`. Costs may be negative.
The backward residual direction of an edge has cost `-cost(e)` and reduced
cost `-reduced_cost(e)`.

## 9. Entering arc, fundamental cycle, leaving arc

**Entering (Bland-style, deterministic).** Scan arcs in fixed index order:
original edges in input order, then artificial arcs in vertex order. Take the
first nonbasic residual direction with negative reduced cost:

- flow 0 and positive residual: forward, `rc = reduced_cost(e)`;
- flow = capacity > 0: backward, `rc = -reduced_cost(e)`.

Zero-capacity edges are never eligible. No dictionary order is used.

**Fundamental cycle.** Let the entering residual arc be `k -> l`. Climb from
`k` and `l` to their lowest common ancestor, the *apex* `w`. The cycle, in
traversal order, is `w -> ... -> k` (tree path down), `k -> l` (entering), and
`l -> ... -> w` (tree path up). Each arc traversed along its direction gains
flow; each arc traversed against it loses flow.

**Pivot amount.** `theta = min residual over all cycle arcs`, where the
residual is `capacity - flow` forward and `flow` backward.

**Leaving (Cunningham's rule).** Among cycle arcs whose residual equals
`theta`, the **last** one in traversal order from the apex leaves.

**Phase II exception.** When the apex is `R`, the last cycle arc is the
zero-capacity artificial arc on the `l` side. It is blocking but is not
allowed to leave; the last blocking arc on the `w -> k` side leaves instead.
That side always contains a blocking arc, because its first arc is the
zero-capacity artificial arc out of `R`.

## 10. Pivots and bound flips

Add `theta` to forward cycle arcs and subtract it from backward ones. If the
leaving arc is the entering arc itself, it moved to its opposite bound: a
**bound flip**, and the tree is unchanged. Otherwise the leaving arc leaves
the basis, the entering arc joins it, and the tree is rebuilt. A pivot with
`theta = 0` is **degenerate**: flows do not change but the basis does.

## 11. Pseudocode

```text
NETWORK_SIMPLEX(network):
    validate input (Stage 01 rules, lower_capacity = 0)
    add root R; add artificial arcs (Section 6); tree := artificial arcs
    costs := Phase I costs
    RUN_PHASE(phase = 1)
    if total artificial flow > 0: raise InfeasibleFlowError
    artificial arcs: capacity := 0, cost := 0; restore original costs
    RUN_PHASE(phase = 2)
    flow := flows of original edges only
    validate with Stage 01 evaluate_flow; recompute cost independently
    return NetworkSimplexResult

RUN_PHASE(phase):
    rebuild tree (parents, depths, potentials)
    loop:
        (e, direction) := first eligible arc with negative reduced cost
        if none: return
        cycle := fundamental cycle of e, ordered from the apex
        theta := minimum residual on cycle
        leaving := last arc with residual theta (Phase II exception at R)
        push theta around cycle
        if leaving != e: swap leaving and e in the basis; rebuild tree
```

## 12. Worked numerical example

`examples/stage4/negative_cost_route.json`:

```text
s (balance 3), m (0), d (balance -3)
direct: s -> d, capacity 3, cost  2
s_m:    s -> m, capacity 2, cost -1
m_d:    m -> d, capacity 2, cost  1
```

By hand: route via `m` costs `-1 + 1 = 0` per unit but carries at most 2;
the third unit uses `direct` at cost 2. Optimum: `s_m = m_d = 2`,
`direct = 1`, cost 2.

Vertex order `s, m, d, R`. Initial tree: `s -> R` (flow 3), `m -> R` (0),
`R -> d` (3).

**Phase I, pivot 1.** Costs: artificial 1. Potentials:
`pi(s) = 0 - 1 = -1`, `pi(m) = -1`, `pi(d) = 0 + 1 = 1`.
First eligible arc: `direct`, `rc = 0 + (-1) - 1 = -2`. Apex `R`. Cycle:
`R -> s` against `s -> R` (residual 3), `s -> d` forward (residual 3),
`d -> R` against `R -> d` (residual 3). `theta = 3`. Last blocking arc:
`R -> d`, which leaves. Artificial flow is now 0. Phase I ends (no arc has
negative reduced cost).

**Phase II, pivot 2.** Tree: `s -> R` (0), `m -> R` (0), `direct` (3).
Artificial cost 0, so `pi(s) = 0`, `pi(m) = 0`, `pi(d) = 2`.
`s_m`: `rc = -1 + 0 - 0 = -1`, enters. Apex `R`; cycle:
`R -> s` against `s -> R` (residual 0), `s -> m` (2), `m -> R` (residual 0,
capacity 0). `theta = 0`. The last blocking arc `m -> R` is the Phase II
exception, so `s -> R` leaves. Degenerate pivot; `s` now hangs below `m`.

**Phase II, pivot 3.** Tree: `m -> R`, `s_m`, `direct`. Potentials:
`pi(m) = 0`, `pi(s) = 0 - (-1) = 1`, `pi(d) = 1 + 2 = 3`.
`direct` is a tree arc; `m_d`: `rc = 1 + 0 - 3 = -2`, enters. Apex `m`;
cycle: `m -> d` (residual 2), `d -> s` against `direct` (residual 3),
`s -> m` along `s_m` (residual 2). `theta = 2`; last blocking arc `s_m`
leaves (it is now at its upper bound 2). Flows: `m_d = 2`, `direct = 1`,
`s_m = 2`.

**Optimality.** Tree: `m -> R`, `direct`, `m_d`; `pi(m) = 0`, `pi(d) = 1`,
`pi(s) = -1`. The only nonbasic edge `s_m` has `rc = -1 - 1 - 0 = -2 < 0` and
is at capacity, so its only residual direction (backward) has `rc = +2`. No
eligible arc: the cost 2 is optimal, matching the hand result.

The other Stage 4 fixtures:

| Fixture | Optimum | Why |
|---|---|---|
| `negative_cycle_zero_demand.json` | `a_b = b_a = 2`, cost -4 | Zero demand, but cycle `a -> b -> a` costs `-3 + 1 = -2`; saturate its bottleneck 2. |
| `zero_capacity_opposite.json` | `s_m = m_d = 2`, others 0, cost 4 | The direct edge is closed; using `d -> s` only adds cost. |
| `simultaneous_bottlenecks.json` | all edges 2, cost 8 | Each route has two arcs that saturate together. |
| `infeasible_disconnected.json` | infeasible | The only edge points from demand to supply. |

## 13. Correctness proofs

### Theorem 1: The initial extended flow is feasible

Each original vertex `v` has exactly one artificial arc carrying
`|balance(v)|` in the direction that makes its net outflow equal `balance(v)`
(Section 6). `R`'s net outflow is
`sum(|negative balances|) - sum(positive balances) = -sum(balance(v)) = 0`.
All flows are within bounds because artificial capacity is unbounded in
Phase I and original flows are 0.

### Theorem 2: Every pivot preserves feasibility

The update adds `+theta` or `-theta` along a closed cycle. At each cycle
vertex, one cycle arc enters and one leaves, and in every orientation case the
two changes to its net outflow cancel, so net outflows are unchanged. `theta`
does not exceed any cycle residual, so no flow becomes negative or exceeds
capacity. Integer data and integer `theta` keep flows integral (Lecture 7,
PDF pages 133-137, for the same bottleneck argument on paths).

### Theorem 3: The cycle cost equals the entering reduced cost

Summing `cost + pi(tail) - pi(head)` over the residual arcs of a closed
cycle cancels every potential, so cycle cost = sum of reduced costs. Tree
arcs have reduced cost 0, so cycle cost = `rc` of the entering arc. The
objective changes by `theta * rc`: strictly negative when `theta > 0`, and
zero for a degenerate pivot. (The task specification's "strictly reduces"
holds only for `theta > 0`.)

### Theorem 4: Optimality condition

When the loop stops, every nonbasic residual direction has reduced cost
`>= 0`, tree arcs have reduced cost 0, and Phase II artificial arcs have no
residual capacity. So every residual arc of the original network has
nonnegative reduced cost, and by Theorem 3 every residual cycle has
nonnegative cost. A feasible flow is minimum-cost if and only if its residual
network has no negative-cost cycle (standard theorem; one direction is the
argument just given: the difference between any feasible flow and ours
decomposes into residual cycles, each of nonnegative cost). The returned
`potentials` restate this certificate on original edges: `rc > 0` implies
flow 0 and `rc < 0` implies flow = capacity.

### Theorem 5: Phase I decides feasibility

Phase I is a minimum-cost flow problem on the extended network, so by
Theorem 4 it ends at a global minimum of total artificial flow. If an
original feasible flow `f` exists, then `f` with zero artificial flow is
feasible for the extended network with objective 0, so the minimum is 0.
Conversely, if the minimum is 0, every artificial arc carries 0, so the
original edges alone satisfy every balance. Hence positive leftover
artificial flow proves infeasibility. Phase I's objective is bounded below
by 0, and any negative-cost cycle must traverse an artificial arc backward
(the only arcs with nonzero cost are artificial, with cost +1), so its
bottleneck is finite.

### Theorem 6: Bases remain strongly feasible

*Phase I.* This is Cunningham's classical result. Sketch: in a degenerate
pivot no arc on the `l -> w` side can block, because strong feasibility gives
every such arc positive residual toward the root. So the leaving arc `(p, q)`
lies on the `w -> k` side. Arcs after it on that side have positive residual
in the cycle orientation (otherwise they would be later blocking arcs), and
the subtree below `(p, q)` is re-rooted through `k -> l`, whose residual is
positive. Hence each vertex in it again has a positive path to `R`. In a
nondegenerate pivot, arcs after the last blocking arc keep positive residual
in the orientation and arcs before it gain `theta > 0` in the opposite
direction, which gives the same conclusion.

*Phase II.* Apply the same argument to the subtree under one child of `R`
when the cycle does not pass through `R` (no artificial arc is on it). When it
passes through `R`, `theta = 0` (two zero-capacity artificial arcs are on the
cycle); the exception in Section 9 makes the leaving arc lie on the `w -> k`
side, exactly the situation of the Phase I degenerate argument, so strong
feasibility up to `R`'s children is preserved.

The tests assert this invariant after every pivot on hundreds of random
instances (`check_invariants=True`).

## 14. Termination and degeneracy

In every degenerate pivot the leaving arc is on the `w -> k` side (Theorem
6), so the detached subtree contains `k`. To make the entering arc's reduced
cost 0, all potentials in that subtree increase by `-rc > 0`, and the other
potentials are unchanged. Therefore:

- a nondegenerate pivot strictly decreases the objective, and
- a degenerate pivot leaves the objective unchanged and strictly increases
  `sum(pi)`.

Potentials are determined by the basis, so the pair `(objective, -sum(pi))`
strictly decreases lexicographically. No basis repeats within a phase, and
there are finitely many bases, so each phase terminates. This is the
anti-cycling guarantee; it holds with any entering rule, and the
first-eligible scan is used for determinism.

**No polynomial guarantee.** Termination is finite but not polynomial. The
number of nondegenerate Phase I pivots is at most `2F` (integer objective
starting at `2F`, dropping by at least 1). Phase II nondegenerate pivots are
bounded by the integer cost range. Runs of degenerate pivots can be long, and
known pivot rules have exponential worst-case examples. This implementation
does **not** claim polynomial, `O(nm)`, or almost-linear time.

## 15. Complexity

Let `n` vertices, `m` edges, `P1` and `P2` the pivot counts of the phases,
and `P = P1 + P2`. The extended network has `n + 1` vertices and `m + n` arcs.

| Operation | Cost |
|---|---|
| Build extended network | `O(n + m)` |
| Rebuild tree and potentials (BFS) | `O(n)` |
| Entering scan | `O(n + m)` |
| Fundamental cycle, theta, leaving arc | `O(n)` |
| One pivot | `O(n + m)` |
| Phase I / Phase II | `O(P1 (n + m))` / `O(P2 (n + m))` |
| Total | `O(P (n + m))` time, `O(n + m)` space |

`P1` counts degenerate and nondegenerate pivots; only the nondegenerate ones
are bounded by `2F`. `check_invariants=True` adds `O(n^2 + m)` per pivot and
is for testing only.

## 16. Tests and reference comparisons

```bash
python examples/stage4/run_cases.py
python -m pytest -q tests/stage4
python -m pytest -q
```

- `examples/stage4/run_cases.py` runs the hand-derived fixtures, compares
  objectives with SSP on every feasible Stage 3 fixture, checks the two
  infeasible cases, and checks the lower-capacity rejection (14 cases).
- `tests/stage4/test_contract.py`:
  - 400 random signed-cost networks compared with **exhaustive enumeration**
    of all integer flows. This is an independent reference that shares no
    code with the solver. Infeasible instances must raise
    `InfeasibleFlowError`. The sample must include infeasible instances and
    degenerate pivots.
  - 150 random nonnegative-cost networks (up to 15 vertices, 40 edges)
    compared with Stage 03 SSP by objective, not by flow vector.
  - The potential certificate is checked on every solved instance.
  - The initial extended flow is checked for feasibility and spanning-tree
    shape (Theorem 1).
  - Result keys exclude artificial arcs, parallel and opposite edges stay
    independent, and the input is not mutated.
  - Rejections cover positive lower capacity, boolean balance, and
    unbalanced totals.
- Every solver call in the tests runs with `check_invariants=True`.

No external reference solver is approved for this repository, so none is
used. Exhaustive enumeration plays that role on tiny instances.

## 17. Deviations from the task specification

The task specification (`Implement Stage 04.md`) was reviewed before coding.
These items were changed because the literal text was mathematically
unsafe:

1. **Artificial arc direction.** The specification put `R -> v` on supply
   vertices. Under the Stage 01 convention, that gives `v` a net outflow of
   `-balance(v)`, which is infeasible, and it makes every useful entering arc
   have positive reduced cost. The direction is reversed here (Section 6).
2. **Artificial capacity in Phase I** is unbounded instead of `|balance(v)|`.
   Capped arcs start at their upper bound, which breaks the strongly feasible
   initial tree needed for anti-cycling. This is not a big-M: no cost
   constant is introduced, and Theorem 5 shows Phase I's cycles stay bounded.
3. **Anti-cycling** uses Cunningham's last-blocking-arc leaving rule. The
   specification asked for Bland-style entering with an unspecified leaving
   tie-break, which is not enough to rule out cycling. The entering scan is
   still Bland-style for determinism.
4. **Phase II exception** for cycles through `R` (Section 9). It is required
   once artificial arcs have capacity 0, as the specification asks.
5. **Separate test files.** The specification suggested four test files. The
   repository testing convention prefers `test_example_cases.py` and
   `test_contract.py`, so the same requirements are consolidated there.

## 18. Limitations

- Positive lower capacities are unsupported (they could be removed by the
  standard substitution `f' = f - lower` in a later stage).
- The tree is rebuilt from scratch after each basis change. Thread and depth
  index structures would make pivots faster but are out of scope.
- Phase II keeps bookkeeping artificial arcs, so some degenerate pivots only
  reshape the tree around `R`.
- No benchmark or runtime claim is made in this stage.

## 19. Short review questions and answers

1. **Why a root and artificial arcs?** They give a trivially feasible
   starting flow and a spanning tree without solving anything first.
2. **What does a negative reduced cost mean?** Pushing flow around that arc's
   fundamental cycle lowers total cost by `|rc|` per unit (Theorem 3).
3. **How is infeasibility detected?** Phase I minimizes artificial flow
   globally; a positive minimum proves no feasible flow exists (Theorem 5).
4. **Why can the algorithm not cycle?** Strongly feasible trees and the
   last-blocking-arc rule make `(cost, -sum(pi))` strictly decrease (Section 14).
5. **Why compare objectives, not flows, with SSP?** Several optimal flows can
   exist; only the optimal cost is unique.

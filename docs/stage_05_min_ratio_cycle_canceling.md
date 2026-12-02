# Stage 05: Simplified Minimum-Ratio Cycle Canceling

## Contents

1. [Assignment connection](#1-assignment-connection)
2. [What is simplified relative to Paper 1](#2-what-is-simplified-relative-to-paper-1)
3. [Mathematical formulation](#3-mathematical-formulation)
4. [Supported and unsupported input](#4-supported-and-unsupported-input)
5. [Public contract](#5-public-contract)
6. [Initial feasible flow](#6-initial-feasible-flow)
7. [Exact minimum-ratio cycle search](#7-exact-minimum-ratio-cycle-search)
8. [Pseudocode](#8-pseudocode)
9. [Worked numerical examples](#9-worked-numerical-examples)
10. [Correctness and termination](#10-correctness-and-termination)
11. [Complexity](#11-complexity)
12. [Tests and reference comparisons](#12-tests-and-reference-comparisons)
13. [Cross-stage comparison on the shared dataset](#13-cross-stage-comparison-on-the-shared-dataset)
14. [Limitations](#14-limitations)
15. [Short review questions and answers](#15-short-review-questions-and-answers)

## 1. Assignment connection

The Engine Checkpoint ("Midterm Paper Replication Checkpoint") requires, in
addition to two classical minimum-cost-flow solvers (Stage 03 SSP, Stage 04
Network Simplex), a **cycle-based solver** that replicates the core idea of
Paper 1 on small graphs. The full almost-linear algorithm is not required.

This stage implements **minimum-ratio cycle canceling**: start from any
feasible flow, then repeatedly push flow around the residual cycle with the
smallest ratio `cost / length`, until no residual cycle has negative cost.

Code: `src/renewable_routing/cycle_canceling.py`
(`solve_cycle_canceling`). Examples: `examples/stage5/`. Tests:
`tests/stage5/`.

### Lecture 7 references

`Uploaded_Lecture07_graph_theory_advanced.pdf` (183 PDF pages; printed labels
`N / 162`). Rows reuse page ranges already verified for Stage 04.

| PDF pages | Printed slides | Concept reused | Where Stage 05 uses it |
|---|---|---|---|
| 123-124 | 113-114 | Capacity constraint and flow conservation. | Feasibility preserved by every cancellation (Theorem 1). |
| 128 | 118 | Forward residual `capacity - flow`; backward residual `flow`. | `residual_arcs`: the arcs a cycle may use. |
| 129-132 | 119 | Rerouting cancels flow on backward arcs. | Backward arcs (cost `-c`) let a cycle move flow off an expensive edge. |
| 133-134 | 120-121 | Bottleneck augmentation preserves feasibility. | Push amount `delta = min residual` on the cycle. |
| 136-137 | 123-124 | Integer capacities give integer augmentations. | Flows stay integral; each cancellation lowers cost by at least 1. |
| 138-142 | 125-129 | Optimality certified by a residual-network condition. | Analogy: optimal iff no negative residual cycle (Theorem 3). |

The initial feasible flow uses the Stage 02 Edmonds-Karp solver, which is the
Lecture 7 algorithm itself.

### Paper 1 references

`[2025] Maximum Flow and Minimum-Cost Flow in Almost-Linear Time.pdf`
(J. ACM 72(3), article 19; printed page `19:n`).

- **Eq. (9), p. 19:29** potential `Phi(f)`; **Def. 6.2 / Eq. (13)** gradient
  `g = grad Phi(f)`, lengths `ell_e = (u+_e - f_e)^(-1-alpha) + (f_e - u-_e)^(-1-alpha)`
  and the subproblem `min_{B^T Delta = 0} g^T Delta / ||L Delta||_1`.
- **Theorem 6.3(1), Lemma 6.7**: a cycle with ratio `<= -alpha/4` always
  exists (decompose `f* - f` into cycles; mediant argument).
- **Lemma 6.4, p. 19:30**: one step along a cycle of ratio `<= -kappa`
  lowers the potential by `kappa^2 / 500`.
- **Section 4.1, p. 19:11**: the l1 norm in the denominator is what makes the
  optimal `Delta` a single cycle.

## 2. What is simplified relative to Paper 1

| Paper 1 (Section 6) | Stage 05 |
|---|---|
| Numerator `g^T Delta`, gradient of a log-barrier potential | Numerator `c^T Delta`, the true unit costs |
| Lengths `ell_e` from the power barrier with `alpha = 1/(1000 log mU)` | `unit` (length 1) or `inverse_residual` (`1 / residual capacity`, the `alpha -> 0` analogue) |
| Undirected cycles, fractional flow, step `eta` with `eta g^T Delta = -kappa^2/50` | Directed residual cycles, integer flow, full bottleneck push |
| Approximate oracle (`m^o(1)` factor) via dynamic low-stretch trees | Exact oracle: parametric Bellman-Ford with `Fraction` |
| Interior point: flow stays strictly inside the bounds | Boundary method: each push saturates at least one residual arc |
| Exact answer by perturbation + rounding (Lemma 6.11) | Exact by integrality; no rounding needed |
| `m^(1+o(1)) log U log C` total time | Pseudo-polynomial (strongly polynomial for `unit`); no almost-linear claim |

What is kept: the *structure* "find a circulation minimizing a cost-to-length
ratio, step along it, repeat", the fact that the minimizer of a ratio with an
l1 denominator is a single cycle, and the mediant argument that a good cycle
exists whenever the current flow is not optimal (Theorem 3 below is its exact,
discrete counterpart).

## 3. Mathematical formulation

Network `G = (V, E)`, capacities `u_e >= 0`, unit costs `c_e >= 0`, balances
`b_v` with the Stage 01 convention `outflow(v) - inflow(v) = b_v`. Find an
integer flow `0 <= f <= u` meeting all balances with minimum `c^T f`.

**Residual network `G_f`** (Lecture 7, slide 118): for each edge `e = (x, y)`

- forward arc `x -> y` if `f_e < u_e`, residual `u_e - f_e`, cost `c_e`;
- backward arc `y -> x` if `f_e > 0`, residual `f_e`, cost `-c_e`.

**Length** of a residual arc `a`: `ell(a) = 1` (`unit`) or
`ell(a) = 1 / r(a)` (`inverse_residual`), always `> 0`.

**Ratio** of a directed residual cycle `W`:

```text
ratio(W) = c(W) / ell(W) = (sum_{a in W} c(a)) / (sum_{a in W} ell(a)).
```

With unit lengths `ratio(W)` is the mean arc cost of `W`. With
`inverse_residual` lengths, an arc close to saturation is "long", so cycles
through nearly saturated arcs look less attractive, as Paper 1's barrier
lengths intend.

## 4. Supported and unsupported input

| Input | Behaviour |
|---|---|
| Stage 01-valid network, `lower_capacity = 0`, `unit_cost >= 0` | Solved exactly |
| Parallel edges, opposite edges, zero capacities, zero-balance nodes | Supported |
| No feasible flow | `InfeasibleFlowError` |
| `lower_capacity > 0` | `ValueError` |
| `unit_cost < 0` | `ValueError` (project scope: nonnegative costs only) |
| `length` not in `("unit", "inverse_residual")` | `ValueError` |

The cancellation loop itself does not depend on the sign of `c`; negative
input costs are rejected only to keep the project scope explicit (see the
README section on negative costs).

## 5. Public contract

```python
solve_cycle_canceling(network, *, length="unit", check_invariants=False)
    -> CycleCancelingResult
```

| Field | Meaning |
|---|---|
| `flow` | `edge id -> integer flow` on the original edges only |
| `total_cost` | Optimal `c^T f` |
| `required_flow` | Total positive balance |
| `initial_cost` | Cost of the Edmonds-Karp start |
| `potentials` | `pi` with `rc(e) = c_e + pi(source) - pi(target)`; `rc > 0 => f_e = 0`, `rc < 0 => f_e = u_e` (same certificate as Stage 04) |
| `length` | Length function used |
| `cancellations` | Number of cycles canceled |
| `ratio_searches` | Total Bellman-Ford calls |
| `trace` | One `CancellationStep` per cancellation: cycle arcs, `cycle_cost`, exact `ratio`, `bottleneck`, `cost_before`, `cost_after`, `ratio_searches` |

`check_invariants=True` re-validates the flow with Stage 01 `validate_flow`
and recomputes the cost after every cancellation. The input network is never
mutated.

## 6. Initial feasible flow

Add a super source `S` with `S -> v` (capacity `b_v`) for each supply node and
a super sink `T` with `v -> T` (capacity `-b_v`) for each demand node, set all
costs to 0, and run Stage 02 Edmonds-Karp. The balances can be met iff the
max-flow value equals the total supply (otherwise `InfeasibleFlowError`).
Restricting the max flow to original edges gives a feasible flow. Names `__S`,
`__T`, `__S_v`, `__T_v` are extended with underscores if they clash with input
ids.

Example: supplies `{a: 3}`, demands `{d: -3}` give `S -> a` (cap 3) and
`d -> T` (cap 3); feasible iff the max `S-T` flow is 3.

The start ignores costs, so it is usually expensive: Edmonds-Karp prefers
paths with few edges, not cheap ones. Cycle canceling then repairs the cost.

## 7. Exact minimum-ratio cycle search

Because every length is positive,

```text
c(W) - lam * ell(W) < 0   <=>   ratio(W) < lam.
```

So "is there a cycle with ratio below `lam`?" is a negative-cycle question for
the weights `w_lam(a) = c(a) - lam * ell(a)`, which Bellman-Ford answers.

**Parametric search (Lawler / Dinkelbach style).**

1. Bellman-Ford with weights `c` (`lam = 0`). No negative cycle: stop, the
   flow is optimal. Otherwise take the cycle `W`.
2. Set `lam = ratio(W)` (exact `Fraction`). Run Bellman-Ford with `w_lam`.
3. If it finds a cycle `W'`, then `ratio(W') < lam`; set `W = W'` and repeat
   step 2. Otherwise `lam` is the minimum ratio and `W` attains it.

Bellman-Ford starts from a virtual source joined to every node with weight 0
(all distances start at 0). A relaxation in pass `n` proves a negative cycle;
walking `n` predecessor links back from the last relaxed node lands on it.

## 8. Pseudocode

```text
solve_cycle_canceling(G, length):
    validate (lower = 0, cost >= 0)
    f <- Edmonds-Karp on G + {S, T}; if value < supply: raise Infeasible
    loop:
        A <- residual arcs of f
        W, lam <- min-ratio cycle of A           # Section 7
        if W is None: break                      # no negative cycle
        delta <- min residual on W
        for a in W: f[a.edge] += a.direction * delta
        record (W, c(W), lam, delta, cost before, cost after)
    pi <- Bellman-Ford distances for weights c   # certificate
    return f, c^T f, pi, trace
```

## 9. Worked numerical examples

All three fixtures are run by `examples/stage5/run_cases.py`. Edmonds-Karp
always starts on the one-hop edge `direct`. Arc notation: `e+` forward,
`e-` backward.

### 9.1 `detour_cancel.json`

```text
s (+2) --direct: cap 2, cost 5--> d (-2)
s --s_m: cap 2, cost 1--> m --m_d: cap 2, cost 1--> d
```

Start: `direct = 2`, cost 10. Residual cycle `direct- s_m+ m_d+` costs
`-5 + 1 + 1 = -3`.

- `unit`: length 3, ratio `-1`.
- `inverse_residual`: every residual is 2, length `3/2`, ratio `-2`.

Push `delta = 2`: cost `10 + (-3)(2) = 4`, flow `s_m = m_d = 2`. The new
residual network has no negative cycle. Potentials `s = -2, m = -1, d = 0`:
`rc(direct) = 5 - 2 - 0 = 3 > 0` and `direct` carries 0, as required.

### 9.2 `two_detours.json` (why "minimum" ratio matters)

Unit supply; `direct` cost 10; detour `a` (2 arcs, cost 4 + 4); detour `b`
(3 arcs, cost 1 + 1 + 1). From the start (cost 10) two negative cycles exist:

| Cycle | Cost | Arcs | Mean |
|---|---|---|---|
| `direct- s_a+ a_d+` | -2 | 3 | -2/3 |
| `direct- s_b1+ b1_b2+ b2_d+` | -7 | 4 | -7/4 |

Minimum mean picks `b` and reaches the optimum 3 in one cancellation. An
arbitrary negative-cycle rule (Klein) could first take `a` and then need a
second cancellation.

### 9.3 `length_choice.json` (the two length functions differ)

Supply 2; `direct` cap 2 cost 10; route `a` cap 2, cost 3 + 3; route `b`
cap 1, cost 2 + 2. Start cost 20.

| | Unit lengths | Inverse-residual lengths |
|---|---|---|
| Cycle 1 | `b_d+ direct- s_b+`, ratio `-6/3 = -2` (route `a`: `-4/3`) | `s_a+ a_d+ direct-`, ratio `-4 / (3/2) = -8/3` (route `b`: `-6 / (5/2) = -12/5`) |
| Push, cost | 1 unit, cost 14 | 2 units, cost 12 |
| Cycle 2 | `direct- s_a+ a_d+`, ratio `-4/3` | `a_d- s_a- s_b+ b_d+`, cost -2, length 3, ratio `-2/3` |
| Push, cost | 1 unit, cost 10 | 1 unit, cost 10 |

Both reach the unique optimum (`s_a = a_d = s_b = b_d = 1`, cost 10) by
different paths: the barrier-like lengths prefer the wide route first.

## 10. Correctness and termination

**Theorem 1 (feasibility is preserved).** Pushing `delta = min residual` around
a residual cycle keeps `0 <= f <= u` and all balances.
*Proof.* Each arc on `W` has residual `>= delta`, so a forward arc ends at
`f_e + delta <= u_e` and a backward arc at `f_e - delta >= 0` (Lecture 7,
slides 120-121). Every node on `W` has one entering and one leaving cycle
arc, so its net outflow changes by `+delta - delta = 0`. (A simple cycle never
uses both directions of one edge: that would be the 2-cycle of cost 0, which
is not negative.)

**Theorem 2 (the search returns a minimum-ratio cycle).** Each Bellman-Ford
answer `W'` in step 3 satisfies `ratio(W') < lam`, so the ratios strictly
decrease. Bellman-Ford returns simple cycles, of which there are finitely
many, so the loop stops; it stops only when no cycle has `ratio < lam`, i.e.
`lam` is the minimum and is attained by `W`.

**Theorem 3 (negative-cycle optimality; Klein 1967).** A feasible `f` is
minimum-cost iff `G_f` has no negative-cost directed cycle.
*Proof.* (=>) Pushing around a negative cycle lowers cost (Theorem 1), so `f`
was not optimal. (<=) Let `f*` be optimal. `f* - f` is a circulation that
decomposes into directed cycles of `G_f` (each conforming to the residual
directions). `c^T f* - c^T f` is the sum of their costs, each `>= 0`, so
`c^T f <= c^T f*`. This decomposition is the discrete form of the mediant
argument in Paper 1 Lemma 6.7.

**Certificate.** When no negative cycle exists, Bellman-Ford distances `d`
with weights `c` satisfy `d(head) <= d(tail) + c(a)` on every residual arc.
With `pi = d`: a forward arc (`f_e < u_e`) gives `rc(e) >= 0`, a backward arc
(`f_e > 0`) gives `rc(e) <= 0`. Hence `rc > 0 => f_e = 0` and
`rc < 0 => f_e = u_e`, the same certificate the tests check for Stage 04.

**Theorem 4 (termination).** Costs and flows are integers, `c(W) <= -1` and
`delta >= 1`, so each cancellation lowers `c^T f` by at least 1. The cost is
bounded below by the optimum, so there are at most
`c^T f_0 - OPT <= m * U * C` cancellations, for either length function.

For `unit` lengths (minimum mean cycle) Goldberg and Tarjan (1989) prove the
strongly polynomial bound `O(n m^2 log n)` cancellations, independent of `U`
and `C`. No such bound is claimed for `inverse_residual`.

## 11. Complexity

- Edmonds-Karp start: `O(n m^2)` (Stage 02).
- One Bellman-Ford call: `O(n m)` arithmetic operations (`Fraction` for
  `lam != 0`).
- Searches per cancellation: not bounded polynomially by Theorem 2 (it only
  uses finiteness); in practice 2.3-4.2 calls per cancellation on the
  shared dataset (Section 13).
- Total: `O(#cancellations * #searches * n m)`.

Karp's `O(n m)` minimum-mean-cycle algorithm would remove the search loop for
`unit` lengths; the parametric search was chosen because one routine handles
both length functions. Performance is out of scope for this MVP.

## 12. Tests and reference comparisons

`python -m pytest -q tests/stage5` (13 tests):

| Test | Reference | Size |
|---|---|---|
| `test_matches_exhaustive_reference` (both lengths) | Enumeration of every integer flow (no shared code) | 300 random networks, `n <= 5`, `m <= 6`, includes infeasible ones |
| `test_objective_agrees_with_ssp_and_network_simplex` (both lengths) | Stage 03 SSP and Stage 04 Network Simplex | 100 random networks, `n <= 12`, `m <= 30` |
| `test_objective_agrees_with_networkx_reference` | NetworkX `min_cost_flow` (test-only; skipped if NetworkX is absent) | 60 random networks, `n <= 20`, `m <= 60` |
| `test_selected_cycle_has_minimum_ratio` (both lengths) | Enumeration of every simple residual cycle | 200 random residual graphs |
| Certificate and trace checks | Potentials satisfy Section 10; every trace step lowers cost by `c(W) * delta` | Every solved instance above |
| Contract tests | Input not mutated; lower capacity, negative cost and unknown length rejected | - |
| `test_example_cases.py` | `examples/stage5/run_cases.py`: 18 hand-derived cases | - |

NetworkX is **not** a declared dependency; it is an optional, test-only
reference until the team approves adding it to `requirements-dev.txt`.

## 13. Cross-stage comparison on the shared dataset

`benchmarks/shared_dataset/run_comparison.py` runs every solver on the same
12 nonnegative-cost instances (3 seeds x 4 sizes). Results are in
`benchmarks/shared_dataset/results/comparison.md`. All min-cost solvers agree
on every instance; see that file for runtimes and iteration counts.

Single run, Python 3.10.20, Linux x86-64; means over three seeds. All 72 runs
pass their checks and the four min-cost solvers report the same optimal cost
on every instance.

| size (n, m) | FF | EK | SSP | NS pivots | CC-mean | CC-inv |
|---|---|---|---|---|---|---|
| xs (10, 30) | 22.7 | 9.0 | 9.0 | 26.0 | 4.3 | 4.3 |
| s (50, 200) | 230.0 | 48.7 | 64.0 | 366.3 | 20.3 | 20.7 |
| m (100, 500) | 531.0 | 114.3 | 144.7 | 1907.3 | 54.3 | 47.0 |
| l (200, 1000) | 1117.3 | 236.0 | 289.3 | 8460.3 | 97.3 | 88.0 |

Iterations above; mean runtime (ms) below.

| size | FF | EK | SSP | NS | CC-mean | CC-inv |
|---|---|---|---|---|---|---|
| xs | 11.5 | 4.7 | 0.9 | 0.9 | 9.8 | 11.5 |
| s | 478.1 | 76.7 | 15.6 | 25.6 | 662.9 | 788.8 |
| m | 2295.2 | 404.9 | 53.2 | 204.4 | 9427.5 | 11819.9 |
| l | 8766.3 | 1681.5 | 230.9 | 1579.9 | 70027.2 | 99582.2 |

Cycle canceling needs the fewest iterations (each removes a large share of the
cost) but every iteration costs several exact Bellman-Ford calls, so it is
10-60x slower than Network Simplex. That per-iteration cost is what Paper 1's
dynamic data structure reduces to `m^o(1)` amortized.

| Step | What the later stage improves |
|---|---|
| FF -> EK | Shortest (BFS) augmenting paths bound augmentations by `O(nm)`, independent of capacities. |
| EK -> SSP | Adds costs: shortest paths by *reduced cost* (Dijkstra + potentials) give a minimum-cost flow, not just a feasible one. |
| SSP -> NS | No sign assumption on costs; works on a spanning-tree basis and certifies optimality with potentials. |
| NS -> cycle canceling | Separates feasibility (max flow) from optimality (negative cycles); each step is a ratio-minimizing cycle, the discrete form of Paper 1's step. Slower in practice, but the structure Paper 1 accelerates. |

## 14. Limitations

- Small graphs only: exact `Fraction` arithmetic and repeated Bellman-Ford.
- No lower capacities; nonnegative costs only (project scope).
- No polynomial bound on the number of parametric searches per cycle.
- `inverse_residual` is a simplification of Paper 1's lengths (no `alpha`, no
  gradient, no potential function), so Paper 1's analysis does not transfer.
- No almost-linear running time is claimed or attempted.

## 15. Short review questions and answers

1. *Why does canceling a negative cycle keep the flow feasible?* Every node
   on the cycle gains and loses `delta`; `delta` fits every residual.
2. *Why is "no negative cycle" enough for optimality?* `f* - f` decomposes
   into residual cycles whose costs sum to `c^T f* - c^T f`.
3. *Why does `cost - lam * length < 0` detect a smaller ratio?* Lengths are
   positive, so dividing by `ell(W)` keeps the inequality.
4. *What does `inverse_residual` imitate?* Paper 1's lengths blow up as an
   edge approaches a bound; `1 / residual` does the same with `alpha = 0`.
5. *Why is the start so expensive?* Edmonds-Karp ignores costs and prefers
   few-edge paths; cycle canceling is responsible for all cost reduction.

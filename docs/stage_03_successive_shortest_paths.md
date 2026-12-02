# Stage 03: Successive Shortest Path Minimum-Cost Flow

> **Project:** Renewable-Energy Routing - Project 6, Advanced Algorithms  
> **Repository location:** `docs/stage_03_successive_shortest_paths.md`  
> **Target:** Python 3.10; `src/renewable_routing/`  
> **Status:** Implementation contract and evidence record  
> **Boundary:** Implement one classical minimum-cost-flow method. Do not
> implement Stage 04, cycle canceling, GIS integration, or the paper's
> almost-linear algorithm.

## 1. Assignment connection

Stage 03 implements the first of the assignment's two required classical
minimum-cost-flow methods. It uses successive shortest paths (SSP) with a
cost-aware residual network, Dijkstra's algorithm, and node potentials.

Paper 1, PDF page 2, defines minimum-cost flow as minimizing `c^T f` subject to
edge bounds and prescribed vertex demands. Section 3.2, PDF page 9, places
classical augmenting and other minimum-cost-flow methods in context and notes
their dependence on the amount of flow. The SSP implementation here is a
repository-specific educational algorithm; it is not the paper's interior-point
or minimum-ratio-cycle algorithm.

Lecture 7, PDF pages 128-142, supplies the residual-network foundations:
forward residual capacity permits additional flow, reverse residual capacity
permits cancellation, bottleneck augmentation preserves feasibility, and
integer augmentation terminates. The lecture does not teach SSP, reduced costs,
or node potentials.

## 2. Problem and supported subset

For a directed graph with original edges `e`, solve:

```text
minimize    sum(edge.unit_cost * flow[edge.id])
subject to  0 <= flow[edge.id] <= edge.capacity
            outflow(v) - inflow(v) = node.balance
```

Positive balances are prescribed supply, negative balances are prescribed
demand, and balances must sum to zero.

The solver supports:

- Integer capacities, balances, and costs, excluding booleans.
- Nonnegative original edge costs and zero lower capacities.
- Multiple supplies and demands.
- Parallel and opposite-direction original edges.
- Zero-cost and zero-capacity edges.
- Networks whose total required flow is zero.

The solver explicitly rejects negative original costs and positive lower
capacities. Stage 01 continues to validate those broader cases for supplied
candidate flows; its APIs and behavior are unchanged.

## 3. Public contract

`src/renewable_routing/min_cost_flow.py` defines:

```python
class InfeasibleFlowError(ValueError):
    ...


@dataclass(frozen=True)
class MinimumCostFlowResult:
    flow: dict[str, int]
    total_cost: int
    required_flow: int
    sent_flow: int
    augmentations: int


def validate_ssp_input(network: FlowNetwork) -> None:
    ...
```

`src/renewable_routing/successive_shortest_paths.py` defines:

```python
def solve_successive_shortest_path(
    network: FlowNetwork,
) -> MinimumCostFlowResult:
    ...
```

The result owns a complete original-edge flow mapping. Auxiliary edges never
appear in it. A successful result always has
`sent_flow == required_flow`; incomplete state is never returned as success.
The result does not contain a boolean optimality field.

## 4. Super-source and super-sink

The implementation creates private auxiliary vertices `SS` and `TT`.

```text
balance(v) > 0: add SS -> v with capacity balance(v), cost 0
balance(v) < 0: add v -> TT with capacity -balance(v), cost 0
required_flow F = sum(max(balance(v), 0))
```

Sending exactly `F` units from `SS` to `TT` is equivalent to satisfying every
original balance. Private sentinel objects prevent collisions with user node
IDs. The original immutable `FlowNetwork` is not modified.

## 5. Cost-aware residual representation

Every directed edge has an exact paired forward and reverse residual arc.

```text
forward: residual capacity U, cost C, direction +1
reverse: residual capacity 0, cost -C, direction -1
```

Each original-edge arc retains the original edge ID and direction. Paired arcs
hold direct reverse references, so updates never search by endpoints:

```text
arc.residual_capacity -= delta
arc.reverse.residual_capacity += delta
```

Parallel edges and original opposite-direction edges therefore remain distinct.
Auxiliary arcs use the same pairing rule but have no original edge ID. Stage
02's public residual types and maximum-flow interfaces are not changed.

## 6. SSP algorithm

Potentials start at zero because every initially usable arc has nonnegative
cost. Reverse arcs with negative cost initially have zero capacity.

For a usable residual arc `(u, v)`, define:

```text
reduced_cost(u, v) = cost(u, v) + potential(u) - potential(v)
```

The implementation repeats:

```text
validate the solver input
build the transformed residual network
potential[v] = 0 for every transformed vertex
sent = 0

while sent < required_flow:
    run Dijkstra from SS using positive-capacity arcs and reduced costs
    if TT is unreachable:
        raise InfeasibleFlowError
    for every reachable v:
        potential[v] += distance[v]
    reconstruct the predecessor-arc path from SS to TT
    delta = min(required_flow - sent, every path residual capacity)
    update each arc and its exact paired reverse arc by delta
    sent += delta

extract original-edge flows
validate the complete candidate with Stage 01
recompute its objective from original edges
return the result
```

Dijkstra processes all reachable vertices before the potential update. This
ensures every finite shortest distance used by the update is final. Heap
sequence numbers and stored adjacency order make equal-cost choices
deterministic without using endpoint pairs as edge identity.

## 7. Numerical reverse-rerouting example

Use two unit supplies `s1`, `s2` and two unit demands `d1`, `d2`:

```text
s1 -> d1: cost 1       s1 -> d2: cost 2
s2 -> d1: cost 2       s2 -> d2: cost 100
```

The diagram traces both SSP augmentations. Blue shows the first assignment;
orange shows the second residual shortest path; the dashed orange arc cancels
flow on original edge `s1_d1`. Auxiliary `SS` and `TT` edges have cost zero.

![Stage 3 SSP reverse-residual rerouting demonstration](images/stage_03_ssp_rerouting.svg)

All original capacities are one. The first shortest path sends one unit through
`s1 -> d1`. Its reverse residual arc `d1 -> s1` then has cost `-1`.

After the first potential update, the second shortest residual path is:

```text
SS -> s2 -> d1 -> s1 -> d2 -> TT
```

The `d1 -> s1` step cancels the first assignment. Final original flows are:

```text
s1_d1 = 0, s1_d2 = 1, s2_d1 = 1, s2_d2 = 0
```

The final cost is `2 + 2 = 4`, rather than the cost `1 + 100 = 101` that would
result if the first choice could not be undone.

## 8. Correctness outline

### Theorem 1: Augmentation preserves feasibility

`delta` is no larger than the remaining required flow or any path residual
capacity. Forward residual capacities remain nonnegative and paired reverse
capacities increase by the same amount. Every interior transformed-path vertex
receives and sends `delta`, so conservation is unchanged. The `SS` and `TT`
edges account exactly for prescribed supplies and demands. At completion,
removing the auxiliary edges leaves an original-edge flow that satisfies every
balance and capacity.

### Theorem 2: Reachable reduced costs remain nonnegative

Initially all potentials are zero and every usable forward arc has nonnegative
cost. For each reachable residual arc, Dijkstra gives:

```text
dist(v) <= dist(u) + reduced_cost(u, v)
```

After `potential_new(x) = potential_old(x) + dist(x)`:

```text
reduced_cost_new(u, v)
  = reduced_cost_old(u, v) + dist(u) - dist(v)
  >= 0
```

Predecessor arcs are tight, so newly enabled reverse arcs on the selected path
have zero reduced cost. No positive-capacity arc leaves the reachable set;
otherwise its target would also be reachable. Unreachable vertices and their
potentials are unchanged, and augmentation only enables reverse arcs whose
endpoints were on the reachable path. Thus an unreachable vertex cannot become
newly reachable through an unupdated arc, and every arc Dijkstra can traverse
in a later iteration has nonnegative reduced cost.

An arc from an unreachable vertex into the reachable set can have negative
reduced cost after the update. It is not traversable from `SS`, and it cannot
belong to a residual directed cycle: a return path from the reachable set would
make its source reachable. Arcs entirely inside the unreachable subgraph are
not changed by the augmentation and retain the nonnegative reduced costs they
had initially or when that subgraph was last reachable.

### Theorem 3: Dijkstra chooses a minimum-original-cost path

For every `SS`-to-`TT` path `P`, potentials telescope:

```text
reduced_cost(P)
  = original_cost(P) + potential(SS) - potential(TT)
```

The potential difference is the same for every such path. Therefore, a path
minimizing reduced cost also minimizes original residual cost.

### Theorem 4: The completed flow is minimum-cost

Every residual cycle lies wholly inside the reachable or unreachable induced
subgraph; a cross-cut arc cannot be on a cycle. By Theorem 2, all arcs of either
kind of cycle have nonnegative reduced cost. Potentials cancel around a cycle,
so each cycle has the same reduced and original total cost. Therefore, no
negative-cost residual cycle exists. By the residual-network optimality
characterization, the current flow is minimum-cost for the amount sent. When
`F` units have been sent, the flow is minimum-cost among all flows satisfying
the prescribed balances.

### Theorem 5: Termination

Capacities and balances are integers. Every successful augmentation has integer
`delta >= 1`, and total required flow `F` is finite. Therefore there are at
most `F` successful augmentations. If `TT` is unreachable before `F` units are
sent, the algorithm terminates with `InfeasibleFlowError`.

These arguments rely on nonnegative original costs, zero lower capacities, and
integral data. They do not claim support for the rejected cases.

## 9. Complexity

Let `n` and `m` be original vertex and edge counts, `F` total required supply,
`H = n + 2`, and `M = O(n + m)` transformed residual arcs and auxiliary edges.

```text
One binary-heap Dijkstra iteration: O(M log H)
Successful augmentations:           at most F
Total time:                         O(F * M log H)
Space:                              O(n + m)
```

The dependence on numeric `F` is pseudo-polynomial when capacities and balances
are binary encoded. This implementation is neither strongly polynomial nor
almost-linear. Empirical scaling belongs to Stage 07.

## 10. Examples and tests

`examples/stage3/` contains deterministic cases for:

1. A single path.
2. Cheaper and more expensive alternatives.
3. Multiple supplies and demands.
4. Insufficient bottleneck capacity.
5. Reverse-residual rerouting.
6. Zero-cost edges.
7. Zero total demand.
8. Parallel edges.
9. Rejected negative costs and positive lower bounds.

Stage 3 tests independently check manual flow costs, Stage 01 validation of
every successful result, exact residual pairing and updates, reverse
cancellation, input immutability, repeatability, unsupported input, and
infeasibility. Earlier-stage tests remain regression coverage.

No independent library reference solver is added because no dependency is
approved. Reference comparison is deferred and must not be reported as passed.

## 11. Verification evidence

Verified with Python 3.10.22:

```bash
python --version                         # Python 3.10.22
python examples/stage3/run_cases.py      # PASS: 10/10 outcomes
python -m pytest -q tests/stage3         # PASS: 26 tests
python -m pytest -q                      # PASS: 100 tests
```

The Stage 3 suite includes an independently implemented exhaustive-flow oracle
for five tiny fixtures. An external library reference solver remains deferred
because no additional dependency has been approved.

## 12. Known limitations

- Original negative costs and positive lower bounds are rejected.
- The pseudo-polynomial bound depends on total required flow.
- There is no solver CLI or external reference-solver adapter in this stage.
- The result dictionary is owned by the result but is not deeply immutable.
- This stage implements only the first classical minimum-cost-flow method.

## 13. Short review questions and answers

**1. Why is ordinary Dijkstra insufficient?**  
Augmentation enables negative-cost reverse arcs. Potentials make every arc
reachable from the super-source have nonnegative reduced cost while preserving
shortest-path ordering.

**2. Why retain edge IDs and direct reverse references?**  
Endpoints cannot distinguish parallel edges, opposite original edges, and
reverse residual arcs. Exact identity ensures cancellation changes only the
intended original flow.

**3. What does the super-source/sink transformation accomplish?**  
It converts multiple prescribed supplies and demands into one exact-flow
problem without changing the original network.

**4. How is optimality checked conceptually?**  
Nonnegative reduced costs imply no negative-cost residual cycle, which
characterizes a minimum-cost feasible flow of the fixed value.

**5. Is the algorithm strongly polynomial?**  
No. Its `O(F * M log H)` time depends on the numeric required flow `F`.

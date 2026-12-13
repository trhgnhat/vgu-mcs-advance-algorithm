# Renewable-Energy Routing

Project 6 for the Advanced Algorithms course, Master of Computer Science.

Build a regional microgrid routing model that meets electricity demand at minimum cost while respecting generation and transmission capacities. The project combines network-flow algorithms, GIS-based link selection, and geospatial representation learning.

## Status

Stages 1-5 are implemented. Stage 1 validates and evaluates a supplied
fixed-balance flow. Stage 2 finds maximum flow with Ford-Fulkerson or
Edmonds-Karp and returns an equal-capacity cut certificate. Stage 3 finds an
exact minimum-cost flow for its documented nonnegative-cost, zero-lower-bound
subset using successive shortest paths. Stage 4 finds an exact minimum-cost
flow with two-phase Network Simplex and returns node potentials as an
optimality certificate. Stage 5 finds an exact minimum-cost flow by
simplified minimum-ratio cycle canceling (the small-graph counterpart of
Paper 1's step) and records a traceable cost decrease per cycle. The project scope is nonnegative unit costs; see
[Scope: Nonnegative Costs Only](#scope-nonnegative-costs-only).

## Stage Table of Contents

| Stage | Topic | Status | Implementer |
|---|---|---|---|
| 00 | [Repository Foundation and Agent Guardrails](docs/stage_00_repository_foundation.md) | ✅ Finished | — |
| 01 | [Problem Definition and Validation](docs/stage_01_problem_definition.md) | ✅ Finished | Nhat Truong |
| 02 | [Maximum-Flow Foundations](docs/stage_02_maximum_flow_foundations.md) ([proof notes](docs/stage_02_proof_notes.md)) | ✅ Finished | Nhat Truong |
| 03 | [First Classical Minimum-Cost-Flow Solver (Successive Shortest Paths)](docs/stage_03_successive_shortest_paths.md) | ✅ Finished | Nhat Truong |
| 04 | [Second Classical Minimum-Cost-Flow Solver (Network Simplex)](docs/stage_04_network_simplex.md) | ✅ Implemented | Thang Nguyen |
| 05 | [Simplified Minimum-Ratio-Cycle Method (Cycle Canceling)](docs/stage_05_min_ratio_cycle_canceling.md) | ✅ Implemented | Thang Nguyen |
| 05.5 | [Shared Dataset and Interim Cross-Stage Benchmark](benchmarks/shared_dataset/README.md) | ✅ Implemented (interim, ahead of Stage 07) | Thang Nguyen |
| 06 | Paper 1 Proof Outline and Engine Checkpoint | (pending) | — |
| 07 | Solver Benchmarking and Scaling | (pending) | — |
| 08 | GIS Data and Regional Microgrid Model | (Implemented) | — |
| 09 | PostGIS Spatial Indexing and Baseline Comparison | (pending) | — |
| 10 | Geospatial Representation and Demand/Capacity Estimation | (pending) | — |
| 11 | Integrated Optimizer and Outage Rerouting | (pending) | — |
| 12 | Technical Paper, Reproducibility, and Defense Preparation | (pending) | — |

Stage 05.5 is an interim benchmark: one seeded set of 12 nonnegative-cost
instances that every implemented solver reads, so stages can be compared on
the same data before the full Stage 07 study.

Stages 06-12 are roadmap targets, not approved implementation contracts. Define
and review each stage specification before implementation. The detailed roadmap
is available in [Project Roadmap](docs/PROJECT_ROADMAP.md).

Ford-Fulkerson and Edmonds-Karp solve maximum flow; they do **not** count as the
assignment's two required classical minimum-cost-flow methods.

## Scope: Nonnegative Costs Only

> **Disclaimer.** This project solves minimum-cost flow for **nonnegative unit
> costs** (`c_e >= 0` on every edge). Negative costs are **out of scope**: the
> results, solver comparisons, and claims in this repository and in the project
> report are made only for `c_e >= 0`. Do not rely on any solver here as a
> supported tool for negative-cost instances.

Reasons for this scope:

- **The application has no negative costs.** In the regional microgrid model,
  unit costs come from GIS data (line length, losses, tariffs) and are never
  negative.
- **The assignment does not require them.** The project specification asks for
  two classical minimum-cost-flow solvers and a cycle-based solver, with no
  negative-cost requirement.
- **Not every solver supports them.** Successive Shortest Paths (Stage 03)
  rejects negative edges by design, so a cross-solver comparison is only
  meaningful on nonnegative instances.

Network Simplex (Stage 04) happens to work with any integer cost, and its tests
include signed-cost networks and a zero-demand negative cycle. Treat those as
**robustness checks** of the pivoting logic, not as a supported use case. The
shared benchmark dataset contains only nonnegative-cost instances. Residual backward arcs carrying cost `-c` are internal to every
algorithm and are not negative input costs.

## Solver Capabilities and Negative Costs

The section below documents how each solver *behaves* on negative costs. It
does not extend the project scope above.

| Solver | Stage | Problem | Costs accepted | Negative cycles |
|---|---|---|---|---|
| Ford-Fulkerson, Edmonds-Karp | 02 | Maximum flow | Costs must be 0 (ignored) | Not applicable |
| Successive Shortest Paths | 03 | Minimum-cost flow | Nonnegative only; negative edges are rejected | Not supported |
| Network Simplex | 04 | Minimum-cost flow | Any integer cost (negative: tested for robustness, out of scope) | Handled, out of scope |
| Min-ratio cycle canceling | 05 | Minimum-cost flow | Nonnegative only; negative edges are rejected (scope) | Not applicable (rejected) |

Only Network Simplex accepts instances with negative unit costs, and only as a
robustness check.

**Why negative cycles occur.** Once some unit costs are negative, a directed
cycle can have total cost below zero. Example: `a -> b` (cost -3) and
`b -> a` (cost 1) form a cycle of cost -2
([example](examples/stage4/negative_cycle_zero_demand.json)). Sending flow
around such a cycle lowers the total cost without delivering any supply, so
an optimal flow saturates it up to the finite edge capacities. In general,
negative costs can model profit or subsidy per unit, and Paper 1 (J. ACM 72(3),
p. 19:2) only assumes `|c_e| <= C`; this project restricts itself to
`c_e >= 0` as a modelling choice.

**Why only Network Simplex handles them.** SSP starts from the zero flow and
relies on it being minimum-cost for zero units sent; a negative cycle breaks
this from the start, and the node potentials that make Dijkstra valid cannot
exist (summing nonnegative reduced costs around a cycle would force its cost
to be nonnegative). Network Simplex needs no sign assumption: a negative cycle
appears as an arc with a wrong-sign reduced cost, and pivoting pushes flow
around it until an arc reaches a bound.

Details: [Stage 03 scope](docs/stage_03_successive_shortest_paths.md) and
[Stage 04 Network Simplex](docs/stage_04_network_simplex.md).

## Planned Structure

```text
src/          # Algorithms and integration code
examples/     # Small, manually verifiable examples
tests/       # Correctness and regression tests
benchmarks/   # Runtime and spatial-query experiments
data/         # Local datasets and data documentation
docs/         # Model definitions, proof outlines, and report notes
```

Directories will be added as needed. Each algorithm will have its own module and tests.

## Initial Setup

Use Python 3.10 for the initial implementation.

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m pip install -r requirements-dev.txt
```

On Windows:

```powershell
py -3.10 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m pip install -r requirements-dev.txt
```

Stages 1-5 runtime code use only the Python standard library. The
development requirements install `pytest`. One Stage 5 test also compares with
NetworkX when it is installed (`python -m pip install networkx`); otherwise it
is skipped. NetworkX is not yet a declared dependency.

## Stage 1 Usage

Run every Stage 1 data case with its expected result and a short explanation:

```bash
python examples/stage1/run_cases.py
```

This is the simplest command for rerunning the Stage 1 concept. It demonstrates
the two feasible two-link candidates, both rejected candidates, and the transit
candidate. To evaluate one supplied candidate directly:

```bash
python -m renewable_routing.stage1 \
  examples/stage1/two_link_network.json \
  examples/stage1/flow_optimal.json
```

The runner reports whether this candidate is feasible and, if so, its cost.
It explicitly does not check optimality.

Each implemented stage keeps its demonstration data under `examples/stageN/`
and its end-to-end example check under `tests/stageN/`. Detailed contract tests
remain available for implementation verification but are not needed for a
normal concept demonstration. Run all verification tests with:

```bash
python -m pytest -q
```

## Stage 2 Usage

Run all Stage 2 fixtures with both algorithms:

```bash
python examples/stage2/run_cases.py
```

Run one solver and inspect its flow/cut certificate:

```bash
python -m renewable_routing.stage2 \
  examples/stage2/rerouting.json \
  --source s \
  --sink t \
  --algorithm ford-fulkerson
```

Use `--algorithm edmonds-karp` for BFS path selection. Stage 2 starts from zero
flow and supports only zero node balances, zero lower capacities, and zero
costs. It rejects unsupported fields instead of ignoring them.

## Stage 3 Usage

Run the manually traceable feasible, infeasible, and unsupported SSP cases:

```bash
python examples/stage3/run_cases.py
```

Use the solver from Python:

```python
from renewable_routing.io import load_network
from renewable_routing.successive_shortest_paths import (
    solve_successive_shortest_path,
)

network = load_network("examples/stage3/alternative_routes.json")
result = solve_successive_shortest_path(network)
print(result.flow, result.total_cost)
```

Stage 3 supports integer balances and capacities, multiple supplies and
demands, parallel and opposite-direction edges, zero lower capacities, and
nonnegative original edge costs. It raises `InfeasibleFlowError` rather than
returning partial delivery. Negative original costs and positive lower
capacities are rejected by this solver without changing Stage 1 validation.

## Stage 4 Usage

Run the hand-derived Network Simplex cases, the SSP objective comparisons, and
the infeasible and unsupported cases:

```bash
python examples/stage4/run_cases.py
```

Use the solver from Python:

```python
from renewable_routing.io import load_network
from renewable_routing.network_simplex import solve_network_simplex

network = load_network("examples/stage4/negative_cost_route.json")
result = solve_network_simplex(network)
print(result.flow, result.total_cost, result.potentials)
# {'direct': 1, 's_m': 2, 'm_d': 2} 2 {'s': -1, 'm': 0, 'd': 1}
```

Stage 4 supports everything Stage 3 supports plus negative edge costs. It
raises `InfeasibleFlowError` when Phase I cannot remove all artificial flow
and rejects positive lower capacities.

## Stage 5 Usage

Run the hand-traced cycle-canceling cases (both length functions), the
SSP/Network Simplex objective comparisons, and the infeasible and unsupported
cases:

```bash
python examples/stage5/run_cases.py
```

Use the solver from Python:

```python
from renewable_routing.io import load_network
from renewable_routing.cycle_canceling import solve_cycle_canceling

network = load_network("examples/stage5/detour_cancel.json")
result = solve_cycle_canceling(network, length="unit")  # or "inverse_residual"
print(result.initial_cost, result.flow, result.total_cost)
# 10 {'direct': 0, 's_m': 2, 'm_d': 2} 4
for step in result.trace:
    print(step.ratio, step.bottleneck, step.cost_before, step.cost_after)
# -1 2 10 4
```

Stage 5 starts from an Edmonds-Karp feasible flow and cancels minimum-ratio
residual cycles until none has negative cost. It raises `InfeasibleFlowError`
for infeasible balances and rejects positive lower capacities and negative
costs. It is an MVP for small graphs (exact fractions, repeated Bellman-Ford).

All solvers run on one shared seeded dataset with:

```bash
python benchmarks/shared_dataset/run_comparison.py
```

## Study Materials

- **Lecture 7:** Maximum flow, residual networks, and correctness proofs. Stage 2 focuses on PDF pages 128-142 and 150-155.
- **Lecture 6:** Computational geometry and spatial-search foundations.
- **Paper 1:** Chen et al. (2025), *Maximum Flow and Minimum-Cost Flow in Almost-Linear Time*.
- **Paper 2:** Liu et al. (2025), *Representation Learning for Geospatial Data*.

## Modeling Scope

The microgrid is modeled as a network-flow problem, not a full electrical power-flow simulation. All data assumptions, units, and simplifications will be documented. Unit costs are nonnegative; see [Scope: Nonnegative Costs Only](#scope-nonnegative-costs-only).

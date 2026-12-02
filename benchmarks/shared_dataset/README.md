# Shared Dataset for Solver Comparison

One seeded set of instances that every implemented solver reads, so results
are compared on exactly the same data. This is a lightweight precursor to
Stage 07 (solver benchmarking); it is not the Stage 07 contract.

## Contents

| Path | Purpose |
|---|---|
| `generate_instances.py` | Writes `instances/*.json` and `instances/manifest.json` from a fixed master seed. |
| `instances/` | 12 instances in the Stage 01 network JSON format (`outflow - inflow = balance`). |
| `run_comparison.py` | Runs each applicable solver on every instance; writes `results/comparison.csv` and `results/comparison.md`. |

## Instances

One cost family x four sizes x three seeds:

| size | n | m |
|---|---|---|
| xs | 10 | 30 |
| s | 50 | 200 |
| m | 100 | 500 |
| l | 200 | 1000 |

- `nonneg_*`: unit costs in [0, 20]. SSP and Network Simplex both apply.

Negative unit costs are out of scope for this project (see "Scope:
Nonnegative Costs Only" in the repository README), so the dataset has no
negative-cost family.

All capacities are in [1, 20] and every lower capacity is 0. Each instance is
feasible by construction: the generator draws a hidden flow
`0 <= f(e) <= capacity(e)` and sets each balance to the hidden flow's net
outflow. A random Hamiltonian cycle keeps the graph strongly connected.

Example: hidden flow `a->b = 2`, `b->c = 1` gives balances
`a = 2`, `b = -1`, `c = -1`.

## Which solver answers what

| Solver | Stage | Question on the same instance |
|---|---|---|
| Ford-Fulkerson (DFS) | 02 | Feasibility: max-flow from super source to super sink equals total supply? |
| Edmonds-Karp (BFS) | 02 | Same feasibility question |
| Successive Shortest Paths | 03 | Minimum cost |
| Network Simplex | 04 | Minimum cost |
| Cycle canceling, unit lengths (`cycle_canceling_mean`) | 05 | Minimum cost |
| Cycle canceling, 1/residual lengths (`cycle_canceling_inv`) | 05 | Minimum cost |

Max-flow solvers ignore costs, so their objective is the flow value, not a
cost. The runner adds `__S -> v` (capacity `balance(v)`) for supplies and
`v -> __T` (capacity `-balance(v)`) for demands.

Checks: every min-cost flow passes Stage 01 `validate_flow`; on every
instance SSP, Network Simplex and both cycle-canceling variants must report the
same optimal cost; every
max-flow value must equal total supply and its cut capacity.

## Usage

```bash
python benchmarks/shared_dataset/generate_instances.py      # deterministic
PYTHONPATH=src python benchmarks/shared_dataset/run_comparison.py
PYTHONPATH=src python benchmarks/shared_dataset/run_comparison.py --sizes xs s --repeats 3
```

With the editable install (`pip install -e .`), `PYTHONPATH=src` is not
needed. One full run (`--repeats 1`, the default) takes about 10 minutes,
mostly the Stage 05 cycle canceling on the `l` instances (`--sizes xs s m`
takes about 1.5 minutes); `--repeats 3` reports the median of three runs.

## Path to Stage 07

Stage 07 can reuse `generate_network(n, m, cost_low, cost_high, seed)` as one
graph family, extend `SIZES` along `m`, add a timeout policy, and plot `results/comparison.csv` (runtime vs. `m`).
Timings here are MVP measurements; no performance claim is made.

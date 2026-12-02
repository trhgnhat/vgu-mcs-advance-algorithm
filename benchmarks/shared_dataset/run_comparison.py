"""Run every applicable solver on every shared instance and compare them.

Solvers and what they compute on the SAME instance file:

- ``ssp``             Stage 03 Successive Shortest Paths: min-cost flow.
- ``network_simplex`` Stage 04 two-phase Network Simplex: min-cost flow.
- ``cycle_canceling_mean``  Stage 05 minimum-ratio cycle canceling with unit
                      lengths (minimum mean cycle, Goldberg-Tarjan).
- ``cycle_canceling_inv``   Stage 05 with lengths 1 / residual capacity
                      (barrier-like lengths in the spirit of Paper 1).

All instances have unit costs >= 0 (project scope), so both min-cost
solvers run on every instance.
- ``ford_fulkerson``, ``edmonds_karp``  Stage 02 max-flow solvers. They
                      ignore costs, so they answer a different question:
                      "is the instance feasible?". We add a super source S
                      (S -> v with capacity balance(v) for each supply v)
                      and a super sink T (v -> T with capacity -balance(v)
                      for each demand v). The instance is feasible exactly
                      when max-flow value == total supply.

Example: supplies {a: 3}, demands {d: -3}  ->  edges S->a (cap 3),
d->T (cap 3); feasible iff the max S-T flow equals 3.

Checks per row: every min-cost flow passes Stage 01 ``validate_flow``;
SSP, Network Simplex and both cycle-canceling variants must reach the same
cost;
max-flow value must equal total supply (all instances are feasible).

Usage::

    PYTHONPATH=src python benchmarks/shared_dataset/run_comparison.py
    PYTHONPATH=src python benchmarks/shared_dataset/run_comparison.py --sizes xs s --repeats 3
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import statistics
import time
from pathlib import Path

from renewable_routing.cycle_canceling import solve_cycle_canceling
from renewable_routing.edmonds_karp import solve_edmonds_karp
from renewable_routing.ford_fulkerson import solve_ford_fulkerson
from renewable_routing.io import load_network
from renewable_routing.max_flow import MaxFlowProblem
from renewable_routing.models import Edge, FlowNetwork, Node
from renewable_routing.network_simplex import solve_network_simplex
from renewable_routing.successive_shortest_paths import (
    solve_successive_shortest_path,
)
from renewable_routing.validation import validate_flow

HERE = Path(__file__).parent
INSTANCES = HERE / "instances"
RESULTS = HERE / "results"
SUPER_SOURCE, SUPER_SINK = "__S", "__T"

FIELDS = [
    "instance", "family", "size", "n", "m", "solver", "problem",
    "objective", "iterations", "iteration_detail", "runtime_ms", "check",
]


def to_max_flow_problem(network: FlowNetwork) -> MaxFlowProblem:
    """Build the super-source/super-sink feasibility problem (costs = 0)."""

    nodes = [Node(node.id, 0) for node in network.nodes]
    nodes += [Node(SUPER_SOURCE, 0), Node(SUPER_SINK, 0)]
    edges = [
        Edge(edge.id, edge.source, edge.target, edge.capacity, 0)
        for edge in network.edges
    ]
    for node in network.nodes:
        if node.balance > 0:
            edges.append(Edge(f"__S_{node.id}", SUPER_SOURCE, node.id, node.balance, 0))
        elif node.balance < 0:
            edges.append(Edge(f"__T_{node.id}", node.id, SUPER_SINK, -node.balance, 0))
    return MaxFlowProblem(FlowNetwork(tuple(nodes), tuple(edges)), SUPER_SOURCE, SUPER_SINK)


def timed(function, argument, repeats: int):
    """Return (last result, median runtime in milliseconds)."""

    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        result = function(argument)
        times.append((time.perf_counter() - start) * 1000)
    return result, statistics.median(times)


def run_instance(entry: dict, repeats: int) -> list[dict]:
    network = load_network(INSTANCES / entry["file"])
    base = {key: entry[key] for key in ("family", "size", "n", "m")}
    base["instance"] = entry["name"]
    rows = []

    # Max-flow solvers: feasibility check on the transformed problem.
    problem = to_max_flow_problem(network)
    for name, solver in (
        ("ford_fulkerson", solve_ford_fulkerson),
        ("edmonds_karp", solve_edmonds_karp),
    ):
        result, ms = timed(solver, problem, repeats)
        ok = result.value == entry["total_supply"] == result.cut_capacity
        rows.append({
            **base, "solver": name, "problem": "max-flow (feasibility)",
            "objective": result.value, "iterations": result.augmentations,
            "iteration_detail": "augmentations", "runtime_ms": round(ms, 2),
            "check": "OK" if ok else f"FAIL: value {result.value} != supply",
        })

    # Min-cost solvers.
    result, ms = timed(solve_successive_shortest_path, network, repeats)
    validate_flow(network, result.flow)
    ssp_cost = result.total_cost
    rows.append({
        **base, "solver": "ssp", "problem": "min-cost flow",
        "objective": result.total_cost, "iterations": result.augmentations,
        "iteration_detail": "augmentations", "runtime_ms": round(ms, 2),
        "check": "OK",
    })

    result, ms = timed(solve_network_simplex, network, repeats)
    validate_flow(network, result.flow)
    check = "OK"
    if result.total_cost != ssp_cost:
        check = f"FAIL: cost {result.total_cost} != SSP {ssp_cost}"
    rows.append({
        **base, "solver": "network_simplex", "problem": "min-cost flow",
        "objective": result.total_cost,
        "iterations": result.phase1_pivots + result.phase2_pivots,
        "iteration_detail": (
            f"pivots I={result.phase1_pivots} II={result.phase2_pivots} "
            f"degenerate={result.degenerate_pivots}"
        ),
        "runtime_ms": round(ms, 2), "check": check,
    })

    # Stage 05: one row per length function.
    for name, length in (
        ("cycle_canceling_mean", "unit"),
        ("cycle_canceling_inv", "inverse_residual"),
    ):
        result, ms = timed(
            lambda net: solve_cycle_canceling(net, length=length), network, repeats
        )
        validate_flow(network, result.flow)
        check = "OK"
        if result.total_cost != ssp_cost:
            check = f"FAIL: cost {result.total_cost} != SSP {ssp_cost}"
        rows.append({
            **base, "solver": name, "problem": "min-cost flow",
            "objective": result.total_cost, "iterations": result.cancellations,
            "iteration_detail": (
                f"cancellations={result.cancellations} "
                f"ratio_searches={result.ratio_searches} "
                f"initial_cost={result.initial_cost}"
            ),
            "runtime_ms": round(ms, 2), "check": check,
        })
    return rows


def write_markdown(rows: list[dict], path: Path, repeats: int) -> None:
    """Detailed table plus a per-(family, size) mean runtime summary."""

    solvers = [
        "ford_fulkerson", "edmonds_karp", "ssp", "network_simplex",
        "cycle_canceling_mean", "cycle_canceling_inv",
    ]
    lines = [
        "# Shared-dataset solver comparison",
        "",
        f"Python {platform.python_version()} on {platform.platform()}; "
        f"runtime = median of {repeats} run(s). Generated by "
        "`benchmarks/shared_dataset/run_comparison.py`.",
        "",
        "## Mean runtime (ms) per family and size",
        "",
        "| family | size | n | m | " + " | ".join(solvers) + " |",
        "|---|---|---|---|" + "---|" * len(solvers),
    ]
    def summary(field: str, digits: int) -> list[str]:
        cells = {}
        for row in rows:
            key = (row["family"], row["size"], row["n"], row["m"])
            cells.setdefault(key, {}).setdefault(row["solver"], []).append(row[field])
        table = []
        for (family, size, n, m), by_solver in cells.items():
            values = [
                f"{statistics.mean(by_solver[s]):.{digits}f}" if s in by_solver else "n/a"
                for s in solvers
            ]
            table.append(f"| {family} | {size} | {n} | {m} | " + " | ".join(values) + " |")
        return table

    lines += summary("runtime_ms", 1)
    lines += [
        "",
        "## Mean iterations per family and size",
        "",
        "Augmentations (FF, EK, SSP), pivots (Network Simplex, Phase I + II), "
        "cycle cancellations (Stage 05; excludes the Edmonds-Karp start).",
        "",
        "| family | size | n | m | " + " | ".join(solvers) + " |",
        "|---|---|---|---|" + "---|" * len(solvers),
    ]
    lines += summary("iterations", 1)

    lines += [
        "",
        "Max-flow rows answer feasibility (value = total supply), not cost.",
        "",
        "## All runs",
        "",
        "| " + " | ".join(FIELDS) + " |",
        "|" + "---|" * len(FIELDS),
    ]
    lines += ["| " + " | ".join(str(row[f]) for f in FIELDS) + " |" for row in rows]
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sizes", nargs="*", help="e.g. xs s (default: all)")
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()

    manifest = json.loads((INSTANCES / "manifest.json").read_text())
    if args.sizes:
        manifest = [e for e in manifest if e["size"] in args.sizes]

    rows = []
    for entry in manifest:
        new_rows = run_instance(entry, args.repeats)
        rows += new_rows
        summary = ", ".join(
            f"{r['solver']}={r['objective']} ({r['runtime_ms']} ms)" for r in new_rows
        )
        print(f"{entry['name']}: {summary}")

    RESULTS.mkdir(exist_ok=True)
    with open(RESULTS / "comparison.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    write_markdown(rows, RESULTS / "comparison.md", args.repeats)

    failures = [row for row in rows if row["check"] != "OK"]
    print(f"{len(rows)} runs, {len(failures)} check failures; results in {RESULTS}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

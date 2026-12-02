"""Generate one shared, seeded set of min-cost-flow instances.

Every solver in the comparison reads the *same* JSON files, written in the
Stage 01 network format (net outflow - inflow = balance).

Feasibility by construction
---------------------------
1. Draw a random directed graph with ``n`` nodes and ``m`` edges.
2. Draw a random "hidden" flow 0 <= f(e) <= capacity(e) on about 40% of edges.
3. Set balance(v) = sum of f leaving v - sum of f entering v.

The hidden flow satisfies every capacity and balance, so each instance is
feasible. The hidden flow is NOT written: the solvers must find the optimum.

Small example (n = 3): if the hidden flow is a->b = 2 and b->c = 1, then
balance(a) = 2, balance(b) = 1 - 2 = -1, balance(c) = -1.

Costs
-----
Only one family, ``nonneg``: unit costs in [0, 20]. The project scope is
nonnegative costs (see the repository README, "Scope: Nonnegative Costs
Only"), so every min-cost solver applies to every instance.

Usage::

    python benchmarks/shared_dataset/generate_instances.py
"""

from __future__ import annotations

import json
import random
from pathlib import Path

HERE = Path(__file__).parent
OUT_DIR = HERE / "instances"
MASTER_SEED = 2026

# (size label, nodes n, edges m). Kept modest: these are MVP solvers, and
# Ford-Fulkerson (DFS) already needs several seconds per run at m = 1000.
SIZES = (
    ("xs", 10, 30),
    ("s", 50, 200),
    ("m", 100, 500),
    ("l", 200, 1000),
)
COST_RANGES = {"nonneg": (0, 20)}  # project scope: unit costs >= 0
INSTANCES_PER_CELL = 3  # different seeds for each (family, size)
MAX_CAPACITY = 20
HIDDEN_FLOW_FRACTION = 0.4


def generate_network(n: int, m: int, cost_low: int, cost_high: int, seed: int) -> dict:
    """Return one feasible network as a Stage 01 JSON-compatible dict."""

    rng = random.Random(seed)
    node_ids = [f"v{i}" for i in range(n)]

    # A random cycle through all nodes keeps the graph strongly connected,
    # so supplies are never stranded by a missing edge.
    order = node_ids[:]
    rng.shuffle(order)
    pairs = [(order[i], order[(i + 1) % n]) for i in range(n)]
    # Fill the remaining m - n edges with random (u, v), u != v.
    # Parallel edges are allowed by the Stage 01 format.
    while len(pairs) < m:
        u, v = rng.sample(node_ids, 2)
        pairs.append((u, v))

    edges = []
    balance = {v: 0 for v in node_ids}
    for index, (u, v) in enumerate(pairs):
        capacity = rng.randint(1, MAX_CAPACITY)
        edges.append(
            {
                "id": f"e{index}",
                "source": u,
                "target": v,
                "capacity": capacity,
                "unit_cost": rng.randint(cost_low, cost_high),
            }
        )
        # Hidden feasible flow: contributes +f to the tail, -f to the head.
        if rng.random() < HIDDEN_FLOW_FRACTION:
            f = rng.randint(1, capacity)
            balance[u] += f
            balance[v] -= f

    nodes = [{"id": v, "balance": balance[v]} for v in node_ids]
    return {"nodes": nodes, "edges": edges}


def _compact_json(network: dict) -> str:
    """Write one node or edge per line: readable diffs, small files."""

    lines = ["{", ' "nodes": [']
    lines.append(",\n".join("  " + json.dumps(node) for node in network["nodes"]))
    lines.append(" ],")
    lines.append(' "edges": [')
    lines.append(",\n".join("  " + json.dumps(edge) for edge in network["edges"]))
    lines.append(" ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main() -> int:
    OUT_DIR.mkdir(exist_ok=True)
    manifest = []
    master = random.Random(MASTER_SEED)
    for family, (low, high) in COST_RANGES.items():
        for label, n, m in SIZES:
            for k in range(INSTANCES_PER_CELL):
                seed = master.randrange(10**9)
                name = f"{family}_{label}_{k}"
                network = generate_network(n, m, low, high, seed)
                path = OUT_DIR / f"{name}.json"
                path.write_text(_compact_json(network))
                supply = sum(max(0, node["balance"]) for node in network["nodes"])
                manifest.append(
                    {
                        "name": name,
                        "file": path.name,
                        "family": family,
                        "size": label,
                        "n": n,
                        "m": m,
                        "seed": seed,
                        "total_supply": supply,
                    }
                )
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"Wrote {len(manifest)} instances to {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Run the manually derived Stage 4 Network Simplex examples.

Three groups of cases:
1. Stage 4 fixtures with hand-derived optimal flows (including negative costs).
2. Every feasible Stage 3 fixture: Network Simplex must match SSP's objective.
3. Infeasible and unsupported inputs.
"""

from dataclasses import replace
from pathlib import Path

from renewable_routing.io import load_network
from renewable_routing.min_cost_flow import InfeasibleFlowError
from renewable_routing.models import Edge, FlowNetwork, Node
from renewable_routing.network_simplex import solve_network_simplex
from renewable_routing.successive_shortest_paths import (
    solve_successive_shortest_path,
)
from renewable_routing.validation import validate_flow


EXAMPLES = Path(__file__).parent
STAGE3 = EXAMPLES.parent / "stage3"

# (file, expected flow, expected cost). Each optimum is unique and derived by
# hand in docs/stage_04_network_simplex.md, Section 12.
FEASIBLE_CASES = (
    # Two units take the -1 + 1 = 0 route via m; one unit takes direct (2).
    ("negative_cost_route.json", {"direct": 1, "s_m": 2, "m_d": 2}, 2),
    # Zero demand, but cycle a -> b -> a costs -3 + 1 = -2: saturate it.
    ("negative_cycle_zero_demand.json", {"a_b": 2, "b_a": 2}, -4),
    # The zero-capacity edge and the opposite edge d -> s stay unused.
    (
        "zero_capacity_opposite.json",
        {"closed": 0, "s_m": 2, "m_d": 2, "d_s": 0},
        4,
    ),
    # Both routes saturate; each route has two simultaneous bottleneck arcs.
    (
        "simultaneous_bottlenecks.json",
        {"s_a": 2, "a_d": 2, "s_b": 2, "b_d": 2},
        8,
    ),
)

STAGE3_FEASIBLE = (
    "single_path.json",
    "alternative_routes.json",
    "multiple_supplies_demands.json",
    "reverse_rerouting.json",
    "zero_cost.json",
    "zero_demand.json",
    "parallel_edges.json",
)

INFEASIBLE_CASES = (
    EXAMPLES / "infeasible_disconnected.json",
    STAGE3 / "infeasible_bottleneck.json",
)


def _positive_lower_capacity() -> FlowNetwork:
    return FlowNetwork(
        (Node("source", 1), Node("city", -1)),
        (Edge("positive_lower", "source", "city", 1, 1, lower_capacity=1),),
    )


def main() -> int:
    """Run every Stage 4 case and print a one-line verdict for each."""

    matched = 0
    total = len(FEASIBLE_CASES) + len(STAGE3_FEASIBLE) + len(INFEASIBLE_CASES) + 1

    for filename, expected_flow, expected_cost in FEASIBLE_CASES:
        network = load_network(EXAMPLES / filename)
        result = solve_network_simplex(network, check_invariants=True)
        validate_flow(network, result.flow)
        passed = result.flow == expected_flow and result.total_cost == expected_cost
        matched += int(passed)
        print(
            f"{filename}: {'PASS' if passed else 'FAIL'}; "
            f"cost={result.total_cost}; flow={result.flow}; "
            f"pivots=({result.phase1_pivots}, {result.phase2_pivots}); "
            f"potentials={result.potentials}"
        )

    for filename in STAGE3_FEASIBLE:
        network = load_network(STAGE3 / filename)
        simplex = solve_network_simplex(network, check_invariants=True)
        ssp = solve_successive_shortest_path(network)
        validate_flow(network, simplex.flow)
        passed = simplex.total_cost == ssp.total_cost
        matched += int(passed)
        print(
            f"stage3/{filename}: {'PASS' if passed else 'FAIL'}; "
            f"network simplex cost={simplex.total_cost}; SSP cost={ssp.total_cost}"
        )

    for path in INFEASIBLE_CASES:
        try:
            solve_network_simplex(load_network(path), check_invariants=True)
        except InfeasibleFlowError as error:
            matched += 1
            print(f"{path.parent.name}/{path.name}: PASS; {error}")
        else:
            print(f"{path.parent.name}/{path.name}: FAIL; infeasibility not reported")

    network = _positive_lower_capacity()
    before = replace(network)
    try:
        solve_network_simplex(network)
    except ValueError as error:
        passed = network == before and not isinstance(error, InfeasibleFlowError)
        matched += int(passed)
        print(f"positive lower capacity: {'PASS' if passed else 'FAIL'}; {error}")
    else:
        print("positive lower capacity: FAIL; unsupported input was accepted")

    print(f"Summary: {matched}/{total} Stage 4 cases matched expected outcomes")
    return 0 if matched == total else 1


if __name__ == "__main__":
    raise SystemExit(main())

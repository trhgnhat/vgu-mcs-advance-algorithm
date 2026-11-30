"""Run the manually derived Stage 3 SSP examples."""

from dataclasses import replace
from pathlib import Path

from renewable_routing.io import load_network
from renewable_routing.min_cost_flow import InfeasibleFlowError
from renewable_routing.models import Edge, FlowNetwork, Node
from renewable_routing.successive_shortest_paths import (
    solve_successive_shortest_path,
)
from renewable_routing.validation import validate_flow


EXAMPLES = Path(__file__).parent
FEASIBLE_CASES = (
    ("single_path.json", {"line": 4}, 12),
    ("alternative_routes.json", {"cheap": 4, "expensive": 2}, 14),
    (
        "multiple_supplies_demands.json",
        {"s1_d1": 2, "s1_d2": 1, "s2_d1": 0, "s2_d2": 2},
        8,
    ),
    (
        "reverse_rerouting.json",
        {"s1_d1": 0, "s1_d2": 1, "s2_d1": 1, "s2_d2": 0},
        4,
    ),
    (
        "zero_cost.json",
        {"source_junction": 3, "junction_city": 3},
        0,
    ),
    ("zero_demand.json", {"unused": 0}, 0),
    ("parallel_edges.json", {"cheap": 3, "regular": 2}, 7),
)


def _unsupported_networks() -> tuple[tuple[FlowNetwork, str], ...]:
    base_nodes = (Node("source", 1), Node("city", -1))
    return (
        (
            FlowNetwork(
                base_nodes,
                (Edge("negative_cost", "source", "city", 1, -1),),
            ),
            "negative original cost",
        ),
        (
            FlowNetwork(
                base_nodes,
                (
                    Edge(
                        "positive_lower",
                        "source",
                        "city",
                        1,
                        1,
                        lower_capacity=1,
                    ),
                ),
            ),
            "positive lower capacity",
        ),
    )


def main() -> int:
    """Run successful, infeasible, and explicitly unsupported examples."""

    matched = 0
    total = len(FEASIBLE_CASES) + 3

    for filename, expected_flow, expected_cost in FEASIBLE_CASES:
        network = load_network(EXAMPLES / filename)
        result = solve_successive_shortest_path(network)
        validate_flow(network, result.flow)
        passed = result.flow == expected_flow and result.total_cost == expected_cost
        status = "PASS" if passed else "FAIL"
        matched += int(passed)
        print(
            f"{filename}: {status}; cost={result.total_cost}; "
            f"flow={result.flow}; augmentations={result.augmentations}"
        )

    bottleneck = load_network(EXAMPLES / "infeasible_bottleneck.json")
    try:
        solve_successive_shortest_path(bottleneck)
    except InfeasibleFlowError as error:
        matched += 1
        print(f"infeasible_bottleneck.json: PASS; {error}")
    else:
        print("infeasible_bottleneck.json: FAIL; infeasibility was not reported")

    for network, description in _unsupported_networks():
        before = replace(network)
        try:
            solve_successive_shortest_path(network)
        except ValueError as error:
            passed = network == before
            matched += int(passed)
            status = "PASS" if passed else "FAIL"
            print(f"{description}: {status}; rejected with {error}")
        else:
            print(f"{description}: FAIL; unsupported input was accepted")

    print(f"Summary: {matched}/{total} Stage 3 cases matched expected outcomes")
    return 0 if matched == total else 1


if __name__ == "__main__":
    raise SystemExit(main())

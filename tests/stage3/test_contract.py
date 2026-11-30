"""Stage 3 SSP input, result, feasibility, and regression contracts."""

from itertools import product
from pathlib import Path

import pytest

from renewable_routing.io import load_network
from renewable_routing.min_cost_flow import (
    InfeasibleFlowError,
    MinimumCostFlowResult,
    validate_ssp_input,
)
from renewable_routing.models import Edge, FlowNetwork, Node
from renewable_routing.successive_shortest_paths import (
    solve_successive_shortest_path,
)
from renewable_routing.validation import validate_flow


ROOT = Path(__file__).parents[2]
EXAMPLES = ROOT / "examples" / "stage3"


def _exhaustive_optimal_cost(network: FlowNetwork) -> int | None:
    """Independently enumerate tiny test flows without production helpers."""

    best: int | None = None
    ranges = [range(edge.capacity + 1) for edge in network.edges]
    for values in product(*ranges):
        net_outflow = {node.id: 0 for node in network.nodes}
        for edge, value in zip(network.edges, values):
            net_outflow[edge.source] += value
            net_outflow[edge.target] -= value
        if any(
            net_outflow[node.id] != node.balance for node in network.nodes
        ):
            continue
        cost = sum(
            edge.unit_cost * value
            for edge, value in zip(network.edges, values)
        )
        best = cost if best is None else min(best, cost)
    return best


@pytest.mark.parametrize(
    ("filename", "expected_flow", "expected_cost", "required", "augmentations"),
    (
        ("single_path.json", {"line": 4}, 12, 4, 1),
        (
            "alternative_routes.json",
            {"cheap": 4, "expensive": 2},
            14,
            6,
            2,
        ),
        (
            "multiple_supplies_demands.json",
            {"s1_d1": 2, "s1_d2": 1, "s2_d1": 0, "s2_d2": 2},
            8,
            5,
            3,
        ),
        (
            "reverse_rerouting.json",
            {"s1_d1": 0, "s1_d2": 1, "s2_d1": 1, "s2_d2": 0},
            4,
            2,
            2,
        ),
        (
            "zero_cost.json",
            {"source_junction": 3, "junction_city": 3},
            0,
            3,
            1,
        ),
        ("zero_demand.json", {"unused": 0}, 0, 0, 0),
        ("parallel_edges.json", {"cheap": 3, "regular": 2}, 7, 5, 2),
    ),
)
def test_required_examples_return_manually_derived_optima(
    filename: str,
    expected_flow: dict[str, int],
    expected_cost: int,
    required: int,
    augmentations: int,
) -> None:
    network = load_network(EXAMPLES / filename)
    result = solve_successive_shortest_path(network)

    assert isinstance(result, MinimumCostFlowResult)
    assert result.flow == expected_flow
    assert result.total_cost == expected_cost
    assert result.required_flow == result.sent_flow == required
    assert result.augmentations == augmentations
    assert not hasattr(result, "is_optimal")
    assert validate_flow(network, result.flow) is None


def test_infeasible_and_disconnected_networks_do_not_return_partial_flow() -> None:
    networks = (
        load_network(EXAMPLES / "infeasible_bottleneck.json"),
        FlowNetwork(
            (Node("source", 1), Node("city", -1)),
            (),
        ),
    )

    for network in networks:
        before = network
        with pytest.raises(
            InfeasibleFlowError,
            match=r"sent \d+ of \d+ required flow",
        ):
            solve_successive_shortest_path(network)
        assert network == before


@pytest.mark.parametrize(
    ("network", "message"),
    (
        (
            FlowNetwork(
                (Node("source", 1), Node("city", -1)),
                (Edge("negative", "source", "city", 1, -1),),
            ),
            "unit_cost must be nonnegative",
        ),
        (
            FlowNetwork(
                (Node("source", 1), Node("city", -1)),
                (Edge("lower", "source", "city", 1, 1, lower_capacity=1),),
            ),
            "lower_capacity must be 0",
        ),
        (
            FlowNetwork(
                (Node("source", 2), Node("city", -1)),
                (Edge("line", "source", "city", 2, 1),),
            ),
            "balances must sum to zero",
        ),
        (
            FlowNetwork(
                (Node("source", 1), Node("city", -1)),
                (Edge("line", "source", "city", -1, 1),),
            ),
            "capacity -1 must be nonnegative",
        ),
    ),
)
def test_unsupported_or_invalid_inputs_are_rejected_without_normalization(
    network: FlowNetwork,
    message: str,
) -> None:
    before = network
    with pytest.raises(ValueError, match=message):
        validate_ssp_input(network)
    with pytest.raises(ValueError, match=message):
        solve_successive_shortest_path(network)
    assert network == before


def test_parallel_and_opposite_original_edges_remain_independent() -> None:
    network = FlowNetwork(
        (Node("u", 2), Node("v", -2)),
        (
            Edge("cheap", "u", "v", 1, 0),
            Edge("regular", "u", "v", 3, 2),
            Edge("return", "v", "u", 2, 1),
        ),
    )

    result = solve_successive_shortest_path(network)
    assert result.flow == {"cheap": 1, "regular": 1, "return": 0}
    assert result.total_cost == 2
    validate_flow(network, result.flow)


def test_solves_repeatably_without_mutating_or_sharing_result_state() -> None:
    network = load_network(EXAMPLES / "reverse_rerouting.json")
    nodes_before = network.nodes
    edges_before = network.edges

    first = solve_successive_shortest_path(network)
    second = solve_successive_shortest_path(network)
    assert first == second
    assert first.flow is not second.flow

    first.flow["s1_d1"] = 99
    third = solve_successive_shortest_path(network)
    assert third.flow["s1_d1"] == 0
    assert network.nodes == nodes_before
    assert network.edges == edges_before


def test_stage1_signed_cost_support_remains_unchanged() -> None:
    network = FlowNetwork(
        (Node("source", 1), Node("city", -1)),
        (Edge("line", "source", "city", 1, -2),),
    )

    # Stage 1 still accepts this candidate even though the Stage 3 solver does not.
    assert validate_flow(network, {"line": 1}) is None
    with pytest.raises(ValueError, match="unit_cost must be nonnegative"):
        solve_successive_shortest_path(network)


@pytest.mark.parametrize(
    "filename",
    (
        "single_path.json",
        "alternative_routes.json",
        "multiple_supplies_demands.json",
        "reverse_rerouting.json",
        "parallel_edges.json",
    ),
)
def test_small_cases_match_an_independent_exhaustive_oracle(
    filename: str,
) -> None:
    network = load_network(EXAMPLES / filename)
    expected_cost = _exhaustive_optimal_cost(network)
    assert expected_cost is not None
    assert solve_successive_shortest_path(network).total_cost == expected_cost

"""Stage 4 Network Simplex contracts, invariants, and reference checks.

Reference checks:
* Exhaustive enumeration of every integer flow on tiny networks (an
  independent solver that shares no code with production), including
  negative costs that SSP does not support.
* Stage 3 SSP on the common nonnegative-cost subset.
* The returned node potentials as an optimality certificate.
"""

import random
from dataclasses import replace
from itertools import product

import pytest

from renewable_routing.min_cost_flow import InfeasibleFlowError
from renewable_routing.models import Edge, FlowNetwork, Node
from renewable_routing.network_simplex import (
    _build_extended_network,
    solve_network_simplex,
)
from renewable_routing.successive_shortest_paths import (
    solve_successive_shortest_path,
)
from renewable_routing.validation import validate_flow


def _exhaustive_optimal_cost(network: FlowNetwork) -> int | None:
    """Enumerate every integer flow; return the optimum or None if infeasible."""

    best: int | None = None
    for values in product(*(range(edge.capacity + 1) for edge in network.edges)):
        net_outflow = {node.id: 0 for node in network.nodes}
        for edge, value in zip(network.edges, values):
            net_outflow[edge.source] += value
            net_outflow[edge.target] -= value
        if any(net_outflow[node.id] != node.balance for node in network.nodes):
            continue
        cost = sum(edge.unit_cost * value for edge, value in zip(network.edges, values))
        best = cost if best is None else min(best, cost)
    return best


def _random_network(
    rng: random.Random,
    max_nodes: int,
    max_edges: int,
    max_capacity: int,
    costs: tuple[int, ...],
    feasible_only: bool,
) -> FlowNetwork:
    """Random network; balances come from a random flow when feasible_only."""

    ids = [f"v{index}" for index in range(rng.randint(2, max_nodes))]
    edges = tuple(
        Edge(
            f"e{index}",
            *rng.sample(ids, 2),
            rng.randint(0, max_capacity),
            rng.choice(costs),
        )
        for index in range(rng.randint(0, max_edges))
    )
    if feasible_only or rng.random() < 0.6:
        balance = {node_id: 0 for node_id in ids}
        for edge in edges:
            amount = rng.randint(0, edge.capacity)
            balance[edge.source] += amount
            balance[edge.target] -= amount
    else:
        balance = {node_id: rng.randint(-3, 3) for node_id in ids}
        balance[ids[-1]] -= sum(balance.values())
    return FlowNetwork(tuple(Node(node_id, balance[node_id]) for node_id in ids), edges)


def _assert_certificate(network: FlowNetwork, result) -> None:
    """Reduced-cost optimality conditions certify the returned flow."""

    for edge in network.edges:
        reduced = (
            edge.unit_cost
            + result.potentials[edge.source]
            - result.potentials[edge.target]
        )
        if reduced > 0:
            assert result.flow[edge.id] == 0, edge.id
        if reduced < 0:
            assert result.flow[edge.id] == edge.capacity, edge.id


def test_signed_costs_match_exhaustive_reference() -> None:
    rng = random.Random(20261202)
    infeasible = 0
    degenerate = 0
    for _ in range(400):
        network = _random_network(rng, 5, 6, 3, tuple(range(-4, 5)), False)
        expected = _exhaustive_optimal_cost(network)
        if expected is None:
            infeasible += 1
            with pytest.raises(InfeasibleFlowError):
                solve_network_simplex(network, check_invariants=True)
            continue
        result = solve_network_simplex(network, check_invariants=True)
        validate_flow(network, result.flow)
        assert result.total_cost == expected
        _assert_certificate(network, result)
        degenerate += result.degenerate_pivots
    # The sample must exercise both infeasibility and degenerate pivots.
    assert infeasible > 0
    assert degenerate > 0


def test_objective_agrees_with_ssp_on_nonnegative_costs() -> None:
    rng = random.Random(4)
    for _ in range(150):
        network = _random_network(rng, 15, 40, 10, (0, 0, 1, 1, 2, 5), True)
        simplex = solve_network_simplex(network, check_invariants=True)
        ssp = solve_successive_shortest_path(network)
        # Several optimal flows may exist: compare objectives, not vectors.
        assert simplex.total_cost == ssp.total_cost
        assert simplex.required_flow == ssp.required_flow
        _assert_certificate(network, simplex)


def test_initial_extended_network_is_feasible_and_spanning() -> None:
    # Theorem 1: each vertex's balance is carried by its own artificial arc.
    network = FlowNetwork(
        (Node("s", 3), Node("m", 0), Node("d", -3)),
        (Edge("s_d", "s", "d", 3, 2),),
    )
    state = _build_extended_network(network)
    net = [0] * len(state.balances)
    for arc in state.arcs:
        net[arc.tail] += arc.flow
        net[arc.head] -= arc.flow
    assert net == [3, 0, -3, 0]
    assert len(state.tree) == len(state.balances) - 1
    assert all(state.arcs[index].edge_id is None for index in state.tree)
    assert state.arcs[0].flow == 0  # Original edges start at zero flow.


def test_result_contains_only_original_edges_and_input_is_unchanged() -> None:
    network = FlowNetwork(
        (Node("s", 2), Node("t", -2), Node("idle", 0)),
        (
            Edge("p1", "s", "t", 1, 3),
            Edge("p2", "s", "t", 2, 1),  # Parallel edge, cheaper.
            Edge("back", "t", "s", 2, 1),
        ),
    )
    before = replace(network)
    result = solve_network_simplex(network)
    assert network == before
    assert set(result.flow) == {"p1", "p2", "back"}
    assert set(result.potentials) == {"s", "t", "idle"}
    assert result.flow == {"p1": 0, "p2": 2, "back": 0}
    assert result.total_cost == 2


@pytest.mark.parametrize(
    "network",
    (
        FlowNetwork(
            (Node("s", 1), Node("t", -1)),
            (Edge("lower", "s", "t", 2, 1, lower_capacity=1),),
        ),
        FlowNetwork((Node("s", True), Node("t", -1)), ()),
        FlowNetwork((Node("s", 1), Node("t", 0)), ()),
    ),
)
def test_unsupported_or_invalid_input_is_rejected(network: FlowNetwork) -> None:
    with pytest.raises(ValueError) as error:
        solve_network_simplex(network)
    assert not isinstance(error.value, InfeasibleFlowError)

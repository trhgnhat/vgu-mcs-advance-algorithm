"""Stage 5 minimum-ratio cycle canceling: contracts and reference checks.

Reference checks:
* Exhaustive enumeration of every integer flow on tiny networks (shares no
  code with the solver).
* Stage 3 SSP and Stage 4 Network Simplex on larger random networks.
* NetworkX ``min_cost_flow`` as an off-the-shelf library reference
  (test-only; skipped when NetworkX is not installed).
* Brute-force enumeration of every simple residual cycle, to check that the
  chosen cycle really has the minimum ratio.
* The returned node potentials as an optimality certificate.
"""

import random
from dataclasses import replace
from fractions import Fraction
from itertools import product

import pytest

from renewable_routing.cycle_canceling import (
    LENGTH_FUNCTIONS,
    cycle_ratio,
    find_min_ratio_cycle,
    residual_arcs,
    solve_cycle_canceling,
)
from renewable_routing.min_cost_flow import InfeasibleFlowError
from renewable_routing.models import Edge, FlowNetwork, Node
from renewable_routing.network_simplex import solve_network_simplex
from renewable_routing.successive_shortest_paths import (
    solve_successive_shortest_path,
)
from renewable_routing.validation import validate_flow

NONNEGATIVE_COSTS = (0, 0, 1, 1, 2, 3, 5, 8)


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
    feasible_only: bool,
) -> tuple[FlowNetwork, dict[str, int]]:
    """Random nonnegative-cost network and, when built from one, a feasible flow."""

    ids = [f"v{index}" for index in range(rng.randint(2, max_nodes))]
    edges = tuple(
        Edge(
            f"e{index}",
            *rng.sample(ids, 2),
            rng.randint(0, max_capacity),
            rng.choice(NONNEGATIVE_COSTS),
        )
        for index in range(rng.randint(0, max_edges))
    )
    flow = {}
    if feasible_only or rng.random() < 0.6:
        balance = {node_id: 0 for node_id in ids}
        for edge in edges:
            flow[edge.id] = rng.randint(0, edge.capacity)
            balance[edge.source] += flow[edge.id]
            balance[edge.target] -= flow[edge.id]
    else:
        balance = {node_id: rng.randint(-3, 3) for node_id in ids}
        balance[ids[-1]] -= sum(balance.values())
    nodes = tuple(Node(node_id, balance[node_id]) for node_id in ids)
    return FlowNetwork(nodes, edges), flow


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


def _assert_trace(result) -> None:
    """Every cancellation strictly lowers the cost by cycle_cost * bottleneck."""

    cost = result.initial_cost
    for step in result.trace:
        assert step.cost_before == cost
        assert step.cycle_cost < 0 and step.ratio < 0
        assert step.bottleneck == min(arc.residual for arc in step.cycle) > 0
        assert step.cost_after == cost + step.cycle_cost * step.bottleneck < cost
        # The cycle is closed: each arc starts where the previous one ends.
        for previous, arc in zip(step.cycle, step.cycle[1:] + step.cycle[:1]):
            assert previous.head == arc.tail
        cost = step.cost_after
    assert cost == result.total_cost
    assert result.cancellations == len(result.trace)


@pytest.mark.parametrize("length", LENGTH_FUNCTIONS)
def test_matches_exhaustive_reference(length: str) -> None:
    rng = random.Random(20261205)
    infeasible = cancelled = 0
    for _ in range(300):
        network, _ = _random_network(rng, 5, 6, 3, False)
        expected = _exhaustive_optimal_cost(network)
        if expected is None:
            infeasible += 1
            with pytest.raises(InfeasibleFlowError):
                solve_cycle_canceling(network, length=length)
            continue
        result = solve_cycle_canceling(network, length=length, check_invariants=True)
        validate_flow(network, result.flow)
        assert result.total_cost == expected
        _assert_certificate(network, result)
        _assert_trace(result)
        cancelled += result.cancellations
    # The sample must exercise both infeasibility and actual cancellations.
    assert infeasible > 0
    assert cancelled > 0


@pytest.mark.parametrize("length", LENGTH_FUNCTIONS)
def test_objective_agrees_with_ssp_and_network_simplex(length: str) -> None:
    rng = random.Random(5)
    for _ in range(100):
        network, _ = _random_network(rng, 12, 30, 10, True)
        result = solve_cycle_canceling(network, length=length)
        ssp = solve_successive_shortest_path(network)
        simplex = solve_network_simplex(network)
        # Several optimal flows may exist: compare objectives, not vectors.
        assert result.total_cost == ssp.total_cost == simplex.total_cost
        assert result.required_flow == ssp.required_flow
        _assert_certificate(network, result)
        _assert_trace(result)


def test_objective_agrees_with_networkx_reference() -> None:
    networkx = pytest.importorskip("networkx")
    rng = random.Random(6)
    for _ in range(60):
        network, _ = _random_network(rng, 20, 60, 15, True)
        graph = networkx.MultiDiGraph()
        for node in network.nodes:
            # NetworkX demand = inflow - outflow = -balance.
            graph.add_node(node.id, demand=-node.balance)
        for edge in network.edges:
            graph.add_edge(edge.source, edge.target, key=edge.id,
                           capacity=edge.capacity, weight=edge.unit_cost)
        library_flow = networkx.min_cost_flow(graph)
        expected = sum(
            edge.unit_cost * library_flow[edge.source][edge.target][edge.id]
            for edge in network.edges
        )
        assert solve_cycle_canceling(network).total_cost == expected


def _all_simple_cycle_ratios(network, arcs, length) -> list[Fraction]:
    """Brute force: ratio of every simple directed cycle of residual arcs."""

    ratios = []

    def extend(start, node, path, visited):
        for arc in arcs:
            if arc.tail != node:
                continue
            if arc.head == start:
                ratios.append(cycle_ratio(tuple(path + [arc]), length))
            elif arc.head not in visited and arc.head > start:
                # Only start each cycle at its smallest node: no duplicates.
                extend(start, arc.head, path + [arc], visited | {arc.head})

    for node in network.nodes:
        extend(node.id, node.id, [], {node.id})
    return ratios


@pytest.mark.parametrize("length", LENGTH_FUNCTIONS)
def test_selected_cycle_has_minimum_ratio(length: str) -> None:
    # Random feasible (not optimal) flows give residual graphs with signed
    # costs: forward arcs cost c, backward arcs cost -c.
    rng = random.Random(7)
    checked = 0
    for _ in range(200):
        network, flow = _random_network(rng, 5, 7, 3, True)
        arcs = residual_arcs(network, flow)
        ratios = _all_simple_cycle_ratios(network, arcs, length)
        node_ids = [node.id for node in network.nodes]
        cycle, ratio, _, _ = find_min_ratio_cycle(node_ids, arcs, length)
        negative = [value for value in ratios if value < 0]
        if not negative:
            assert cycle is None
            continue
        checked += 1
        assert ratio == min(ratios) == cycle_ratio(cycle, length)
    assert checked > 20


def test_result_contains_only_original_edges_and_input_is_unchanged() -> None:
    network = FlowNetwork(
        (Node("s", 2), Node("t", -2), Node("idle", 0)),
        (
            Edge("p1", "s", "t", 2, 3),
            Edge("p2", "s", "t", 2, 1),  # Parallel edge, cheaper.
            Edge("back", "t", "s", 2, 1),
        ),
    )
    before = replace(network)
    result = solve_cycle_canceling(network)
    assert network == before
    assert set(result.flow) == {"p1", "p2", "back"}
    assert set(result.potentials) == {"s", "t", "idle"}
    assert result.flow == {"p1": 0, "p2": 2, "back": 0}
    assert result.total_cost == 2


@pytest.mark.parametrize(
    ("network", "length"),
    (
        (
            FlowNetwork(
                (Node("s", 1), Node("t", -1)),
                (Edge("lower", "s", "t", 2, 1, lower_capacity=1),),
            ),
            "unit",
        ),
        (
            FlowNetwork(
                (Node("s", 1), Node("t", -1)),
                (Edge("negative", "s", "t", 2, -1),),
            ),
            "unit",
        ),
        (FlowNetwork((Node("s", 1), Node("t", 0)), ()), "unit"),
        (FlowNetwork((Node("s", 0), Node("t", 0)), ()), "euclidean"),
    ),
)
def test_unsupported_or_invalid_input_is_rejected(network, length) -> None:
    with pytest.raises(ValueError) as error:
        solve_cycle_canceling(network, length=length)
    assert not isinstance(error.value, InfeasibleFlowError)

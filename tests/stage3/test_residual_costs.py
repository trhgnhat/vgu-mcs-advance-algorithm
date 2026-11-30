"""Cost-aware residual identity, potentials, and update tests."""

from pathlib import Path

import pytest

from renewable_routing.io import load_network
from renewable_routing.models import Edge, FlowNetwork, Node
from renewable_routing.successive_shortest_paths import (
    augment_residual_path,
    build_cost_residual,
    calculate_reduced_cost,
    extract_original_flow,
    find_shortest_residual_path,
    update_potentials,
)


ROOT = Path(__file__).parents[2]
EXAMPLES = ROOT / "examples" / "stage3"


def test_original_arcs_have_exact_reverse_pairs_and_distinct_identities() -> None:
    network = FlowNetwork(
        (Node("u", 0), Node("v", 0)),
        (
            Edge("parallel_a", "u", "v", 2, 3),
            Edge("parallel_b", "u", "v", 4, 5),
            Edge("opposite", "v", "u", 1, 7),
        ),
    )
    residual = build_cost_residual(network)

    for edge in network.edges:
        forward = residual.original_forward[edge.id]
        reverse = forward.reverse
        assert forward.edge_id == reverse.edge_id == edge.id
        assert (forward.source, forward.target, forward.direction) == (
            edge.source,
            edge.target,
            1,
        )
        assert (reverse.source, reverse.target, reverse.direction) == (
            edge.target,
            edge.source,
            -1,
        )
        assert forward.cost == edge.unit_cost
        assert reverse.cost == -edge.unit_cost
        assert forward.residual_capacity == edge.capacity
        assert reverse.residual_capacity == 0
        assert forward.reverse is reverse
        assert reverse.reverse is forward

    u_to_v = [
        (arc.edge_id, arc.direction)
        for arc in residual.adjacency["u"]
        if arc.target == "v"
    ]
    v_to_u = [
        (arc.edge_id, arc.direction)
        for arc in residual.adjacency["v"]
        if arc.target == "u"
    ]
    assert u_to_v == [
        ("parallel_a", 1),
        ("parallel_b", 1),
        ("opposite", -1),
    ]
    assert v_to_u == [
        ("parallel_a", -1),
        ("parallel_b", -1),
        ("opposite", 1),
    ]


def test_reverse_residual_path_cancels_the_exact_earlier_assignment() -> None:
    network = load_network(EXAMPLES / "reverse_rerouting.json")
    residual = build_cost_residual(network)
    potentials = {node: 0 for node in residual.adjacency}

    first_path, first_distances = find_shortest_residual_path(
        residual,
        potentials,
    )
    assert first_path is not None
    assert [
        (arc.edge_id, arc.direction)
        for arc in first_path
        if arc.edge_id is not None
    ] == [("s1_d1", 1)]
    update_potentials(potentials, first_distances)
    assert augment_residual_path(residual, first_path, 2) == 1
    assert residual.original_forward["s1_d1"].residual_capacity == 0
    assert residual.original_forward["s1_d1"].reverse.residual_capacity == 1

    for arcs in residual.adjacency.values():
        for arc in arcs:
            if arc.residual_capacity > 0:
                assert calculate_reduced_cost(arc, potentials) >= 0

    second_path, second_distances = find_shortest_residual_path(
        residual,
        potentials,
    )
    assert second_path is not None
    assert [
        (arc.edge_id, arc.direction)
        for arc in second_path
        if arc.edge_id is not None
    ] == [
        ("s2_d1", 1),
        ("s1_d1", -1),
        ("s1_d2", 1),
    ]
    update_potentials(potentials, second_distances)
    assert augment_residual_path(residual, second_path, 1) == 1

    assert extract_original_flow(network, residual) == {
        "s1_d1": 0,
        "s1_d2": 1,
        "s2_d1": 1,
        "s2_d2": 0,
    }
    for arcs in residual.adjacency.values():
        for arc in arcs:
            if arc.residual_capacity > 0:
                assert calculate_reduced_cost(arc, potentials) >= 0


def test_augmentation_uses_remaining_flow_and_updates_both_arc_directions() -> None:
    network = load_network(EXAMPLES / "single_path.json")
    before = network
    residual = build_cost_residual(network)
    potentials = {node: 0 for node in residual.adjacency}
    path, distances = find_shortest_residual_path(residual, potentials)
    assert path is not None
    update_potentials(potentials, distances)

    assert augment_residual_path(residual, path, 3) == 3
    for arc in path:
        assert arc.residual_capacity == 1
        assert arc.reverse.residual_capacity == 3
    assert extract_original_flow(network, residual) == {"line": 3}
    assert network == before


def test_invalid_reverse_pair_is_rejected_before_capacity_changes() -> None:
    network = load_network(EXAMPLES / "single_path.json")
    residual = build_cost_residual(network)
    potentials = {node: 0 for node in residual.adjacency}
    path, _ = find_shortest_residual_path(residual, potentials)
    assert path is not None
    capacities_before = [arc.residual_capacity for arc in path]

    path[1].reverse.cost = 99
    with pytest.raises(ValueError, match="invalid reverse pairing"):
        augment_residual_path(residual, path, 4)
    assert [arc.residual_capacity for arc in path] == capacities_before


def test_negative_cross_cut_reduced_cost_is_not_traversed_by_dijkstra() -> None:
    network = FlowNetwork(
        (Node("s", 2), Node("t", -2), Node("unreachable", 0)),
        (
            Edge("first", "s", "t", 1, 5),
            Edge("second", "s", "t", 1, 6),
            Edge("cross_cut", "unreachable", "t", 1, 0),
        ),
    )
    residual = build_cost_residual(network)
    potentials = {node: 0 for node in residual.adjacency}

    first_path, distances = find_shortest_residual_path(residual, potentials)
    assert first_path is not None
    update_potentials(potentials, distances)
    assert augment_residual_path(residual, first_path, 2) == 1

    cross_cut = residual.original_forward["cross_cut"]
    assert calculate_reduced_cost(cross_cut, potentials) == -5

    # The negative arc's source is unreachable from SS, so the next Dijkstra
    # run never traverses it and still selects the valid second route.
    second_path, distances = find_shortest_residual_path(residual, potentials)
    assert second_path is not None
    assert [
        arc.edge_id for arc in second_path if arc.edge_id is not None
    ] == ["second"]
    update_potentials(potentials, distances)
    assert augment_residual_path(residual, second_path, 1) == 1
    assert extract_original_flow(network, residual) == {
        "first": 1,
        "second": 1,
        "cross_cut": 0,
    }

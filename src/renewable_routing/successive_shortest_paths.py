"""Successive shortest path minimum-cost flow with node potentials."""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from itertools import count
from typing import Literal

from .evaluation import evaluate_flow
from .min_cost_flow import (
    InfeasibleFlowError,
    MinimumCostFlowResult,
    validate_ssp_input,
)
from .models import FlowNetwork


@dataclass(frozen=True)
class _AuxiliaryNode:
    """An internal terminal that cannot collide with a user node ID."""

    name: str


NodeKey = str | _AuxiliaryNode


@dataclass(eq=False)
class CostResidualArc:
    """One mutable residual arc paired with its exact reverse arc."""

    edge_id: str | None
    source: NodeKey
    target: NodeKey
    direction: Literal[1, -1]
    residual_capacity: int
    cost: int
    reverse: CostResidualArc = field(init=False, repr=False)


@dataclass
class CostResidualNetwork:
    """The transformed residual graph and original forward-arc index."""

    adjacency: dict[NodeKey, list[CostResidualArc]]
    source: NodeKey
    sink: NodeKey
    original_forward: dict[str, CostResidualArc]


def _add_arc_pair(
    adjacency: dict[NodeKey, list[CostResidualArc]],
    source: NodeKey,
    target: NodeKey,
    capacity: int,
    cost: int,
    edge_id: str | None,
) -> CostResidualArc:
    forward = CostResidualArc(edge_id, source, target, 1, capacity, cost)
    reverse = CostResidualArc(edge_id, target, source, -1, 0, -cost)
    forward.reverse = reverse
    reverse.reverse = forward
    adjacency[source].append(forward)
    adjacency[target].append(reverse)
    return forward


def build_cost_residual(network: FlowNetwork) -> CostResidualNetwork:
    """Build the paired residual graph with private super terminals."""

    validate_ssp_input(network)
    super_source = _AuxiliaryNode("super_source")
    super_sink = _AuxiliaryNode("super_sink")
    adjacency: dict[NodeKey, list[CostResidualArc]] = {
        node.id: [] for node in network.nodes
    }
    adjacency[super_source] = []
    adjacency[super_sink] = []

    original_forward: dict[str, CostResidualArc] = {}
    for edge in network.edges:
        original_forward[edge.id] = _add_arc_pair(
            adjacency,
            edge.source,
            edge.target,
            edge.capacity,
            edge.unit_cost,
            edge.id,
        )

    for node in network.nodes:
        if node.balance > 0:
            _add_arc_pair(
                adjacency,
                super_source,
                node.id,
                node.balance,
                0,
                None,
            )
        elif node.balance < 0:
            _add_arc_pair(
                adjacency,
                node.id,
                super_sink,
                -node.balance,
                0,
                None,
            )

    return CostResidualNetwork(
        adjacency=adjacency,
        source=super_source,
        sink=super_sink,
        original_forward=original_forward,
    )


def calculate_reduced_cost(
    arc: CostResidualArc,
    potentials: dict[NodeKey, int],
) -> int:
    """Return an arc cost adjusted by its endpoint potentials."""

    return arc.cost + potentials[arc.source] - potentials[arc.target]


def find_shortest_residual_path(
    residual: CostResidualNetwork,
    potentials: dict[NodeKey, int],
) -> tuple[tuple[CostResidualArc, ...] | None, dict[NodeKey, int]]:
    """Run deterministic Dijkstra over positive-capacity reduced-cost arcs."""

    if set(potentials) != set(residual.adjacency):
        raise ValueError("Potentials must contain every transformed vertex")

    distances: dict[NodeKey, int] = {residual.source: 0}
    predecessor: dict[NodeKey, CostResidualArc] = {}
    sequence = count()
    queue: list[tuple[int, int, NodeKey]] = [
        (0, next(sequence), residual.source)
    ]

    # Complete the search so every distance used for a potential update is final.
    while queue:
        distance, _, node = heapq.heappop(queue)
        if distance != distances[node]:
            continue

        for arc in residual.adjacency[node]:
            if arc.residual_capacity <= 0:
                continue
            reduced_cost = calculate_reduced_cost(arc, potentials)
            if reduced_cost < 0:
                raise RuntimeError(
                    "SSP reduced-cost invariant failed for residual arc "
                    f"{arc.source!r} -> {arc.target!r}: {reduced_cost}"
                )
            candidate = distance + reduced_cost
            if candidate < distances.get(arc.target, candidate + 1):
                distances[arc.target] = candidate
                predecessor[arc.target] = arc
                heapq.heappush(
                    queue,
                    (candidate, next(sequence), arc.target),
                )

    if residual.sink not in distances:
        return None, distances

    reverse_path: list[CostResidualArc] = []
    node = residual.sink
    while node != residual.source:
        arc = predecessor[node]
        reverse_path.append(arc)
        node = arc.source
    return tuple(reversed(reverse_path)), distances


def update_potentials(
    potentials: dict[NodeKey, int],
    distances: dict[NodeKey, int],
) -> None:
    """Add final shortest distances to potentials of reachable vertices."""

    for node, distance in distances.items():
        potentials[node] += distance


def augment_residual_path(
    residual: CostResidualNetwork,
    path: tuple[CostResidualArc, ...],
    remaining: int,
) -> int:
    """Augment a current super-source-to-super-sink residual path."""

    if not isinstance(remaining, int) or isinstance(remaining, bool):
        raise ValueError("Remaining flow must be an integer")
    if remaining <= 0:
        raise ValueError("Remaining flow must be positive")
    if not isinstance(path, tuple) or not path:
        raise ValueError("Residual path must be a nonempty tuple")

    expected_source = residual.source
    visited = {residual.source}
    capacities: list[int] = []
    for index, arc in enumerate(path):
        if not isinstance(arc, CostResidualArc):
            raise ValueError(f"Residual path item {index} must be a CostResidualArc")
        if arc.source != expected_source:
            raise ValueError("Residual path is disconnected")
        if arc.target in visited:
            raise ValueError(f"Residual path repeats vertex {arc.target!r}")
        if not any(candidate is arc for candidate in residual.adjacency[arc.source]):
            raise ValueError("Residual path contains an arc outside this network")
        if arc.residual_capacity <= 0:
            raise ValueError("Residual path contains an arc without capacity")
        if (
            arc.reverse.reverse is not arc
            or arc.reverse.source != arc.target
            or arc.reverse.target != arc.source
            or arc.reverse.direction != -arc.direction
            or arc.reverse.cost != -arc.cost
        ):
            raise ValueError("Residual arc has an invalid reverse pairing")

        capacities.append(arc.residual_capacity)
        visited.add(arc.target)
        expected_source = arc.target

    if expected_source != residual.sink:
        raise ValueError("Residual path must end at the super-sink")

    delta = min(remaining, *capacities)
    for arc in path:
        arc.residual_capacity -= delta
        arc.reverse.residual_capacity += delta
    return delta


def extract_original_flow(
    network: FlowNetwork,
    residual: CostResidualNetwork,
) -> dict[str, int]:
    """Extract each original edge's flow from its forward residual capacity."""

    return {
        edge.id: edge.capacity
        - residual.original_forward[edge.id].residual_capacity
        for edge in network.edges
    }


def solve_successive_shortest_path(
    network: FlowNetwork,
) -> MinimumCostFlowResult:
    """Return an exact minimum-cost flow for the supported Stage 3 subset."""

    validate_ssp_input(network)
    residual = build_cost_residual(network)
    potentials = {node: 0 for node in residual.adjacency}
    required_flow = sum(
        node.balance for node in network.nodes if node.balance > 0
    )
    sent_flow = 0
    augmentations = 0

    while sent_flow < required_flow:
        path, distances = find_shortest_residual_path(residual, potentials)
        if path is None:
            raise InfeasibleFlowError(
                "Cannot satisfy every node balance: "
                f"sent {sent_flow} of {required_flow} required flow"
            )
        update_potentials(potentials, distances)
        delta = augment_residual_path(
            residual,
            path,
            required_flow - sent_flow,
        )
        sent_flow += delta
        augmentations += 1

    flow = extract_original_flow(network, residual)
    evaluation = evaluate_flow(network, flow)
    total_cost = sum(
        edge.unit_cost * flow[edge.id] for edge in network.edges
    )
    if evaluation.total_cost != total_cost:
        raise RuntimeError("Independent SSP cost calculation disagrees with Stage 1")

    return MinimumCostFlowResult(
        flow=dict(flow),
        total_cost=total_cost,
        required_flow=required_flow,
        sent_flow=sent_flow,
        augmentations=augmentations,
    )

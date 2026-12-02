"""Stage 4 two-phase Network Simplex for minimum-cost flow.

The solver works on an *extended* network: every original vertex gets one
artificial arc to a private root R. Phase I removes artificial flow; Phase II
optimizes the original costs. The basis is a spanning tree of the extended
network, kept *strongly feasible* (Cunningham's rule) so that degenerate
pivots cannot cycle.

Small example::

    s (balance 3) --direct: cap 3, cost 2------------> d (balance -3)
    s --s_m: cap 2, cost -1--> m --m_d: cap 2, cost 1--> d

    Optimal flow: s_m = 2, m_d = 2, direct = 1, total cost 2.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .evaluation import evaluate_flow
from .min_cost_flow import InfeasibleFlowError
from .models import FlowNetwork
from .validation import validate_network


@dataclass
class _Arc:
    """One arc of the extended network.

    ``capacity is None`` means unbounded; only Phase I artificial arcs use it.
    ``edge_id is None`` marks an artificial root arc.
    """

    tail: int
    head: int
    capacity: int | None
    cost: int
    flow: int
    edge_id: str | None


@dataclass
class _State:
    """Extended network, current basis, and derived tree data."""

    arcs: list[_Arc]
    balances: list[int]  # Required net outflow; the root's entry is 0.
    root: int
    tree: set[int]  # Arc indices of the spanning-tree basis.
    original_cost: list[int]  # Phase II cost of each arc (0 for artificial).
    parent: list[int] = None  # type: ignore[assignment]
    parent_arc: list[int] = None  # type: ignore[assignment]
    depth: list[int] = None  # type: ignore[assignment]
    potential: list[int] = None  # type: ignore[assignment]


@dataclass(frozen=True)
class NetworkSimplexResult:
    """An optimal original-edge flow and its optimality certificate.

    ``potentials`` are node potentials pi for the original vertices. With
    reduced cost ``rc(e) = unit_cost(e) + pi(source) - pi(target)``, every
    edge with ``rc > 0`` has zero flow and every edge with ``rc < 0`` is at
    capacity, which certifies optimality independently of the solver.
    ``phase1_pivots`` and ``phase2_pivots`` count iterations, including
    bound flips. ``degenerate_pivots`` counts iterations with theta = 0.
    """

    flow: dict[str, int]
    total_cost: int
    required_flow: int
    potentials: dict[str, int]
    phase1_pivots: int
    phase2_pivots: int
    degenerate_pivots: int


def validate_network_simplex_input(network: FlowNetwork) -> None:
    """Validate the Stage 4 subset: Stage 1 rules plus zero lower capacities.

    Signed (negative, zero, positive) integer costs are accepted.
    """

    validate_network(network)
    for edge in network.edges:
        if edge.lower_capacity != 0:
            raise ValueError(
                f"Edge '{edge.id}': Network Simplex lower_capacity must be 0, "
                f"received {edge.lower_capacity}"
            )


# ---------------------------------------------------------------------------
# Extended network and initial basis
# ---------------------------------------------------------------------------


def _build_extended_network(network: FlowNetwork) -> _State:
    """Add root R and one artificial arc per vertex; they form the first tree.

    Balance convention (Stage 1): outflow(v) - inflow(v) = balance(v).
    With zero flow on original edges, vertex v must still send balance(v):

    * balance(v) >= 0: artificial arc v -> R carrying balance(v);
    * balance(v) <  0: artificial arc R -> v carrying -balance(v).

    The root receives sum of positive balances and sends sum of negative
    balances, which are equal because balances sum to zero.
    """

    index = {node.id: position for position, node in enumerate(network.nodes)}
    root = len(network.nodes)
    arcs: list[_Arc] = []
    original_cost: list[int] = []

    # Original edges first: their order is the stable entering-arc order.
    for edge in network.edges:
        arcs.append(
            _Arc(index[edge.source], index[edge.target], edge.capacity, 0, 0, edge.id)
        )
        original_cost.append(edge.unit_cost)

    tree: set[int] = set()
    for position, node in enumerate(network.nodes):
        if node.balance >= 0:
            arc = _Arc(position, root, None, 1, node.balance, None)
        else:
            arc = _Arc(root, position, None, 1, -node.balance, None)
        tree.add(len(arcs))
        arcs.append(arc)
        original_cost.append(0)

    balances = [node.balance for node in network.nodes] + [0]
    return _State(arcs, balances, root, tree, original_cost)


# ---------------------------------------------------------------------------
# Tree structure, potentials, reduced costs
# ---------------------------------------------------------------------------


def _rebuild_tree(state: _State) -> None:
    """Recompute parent pointers, depths, and potentials from the basis.

    A breadth-first search from R visits every vertex exactly once iff the
    basis is a spanning tree (n_ext - 1 arcs, connected, therefore acyclic).
    Potentials satisfy cost + pi(tail) - pi(head) = 0 on every tree arc,
    with pi(R) = 0.
    """

    size = len(state.balances)
    if len(state.tree) != size - 1:
        raise RuntimeError(
            f"Basis must have {size - 1} arcs, found {len(state.tree)}"
        )

    adjacency: list[list[int]] = [[] for _ in range(size)]
    for arc_index in sorted(state.tree):
        arc = state.arcs[arc_index]
        adjacency[arc.tail].append(arc_index)
        adjacency[arc.head].append(arc_index)

    parent = [-1] * size
    parent_arc = [-1] * size
    depth = [-1] * size
    potential = [0] * size
    depth[state.root] = 0
    queue = deque([state.root])
    while queue:
        node = queue.popleft()
        for arc_index in adjacency[node]:
            arc = state.arcs[arc_index]
            child = arc.head if arc.tail == node else arc.tail
            if depth[child] != -1:
                continue
            parent[child] = node
            parent_arc[child] = arc_index
            depth[child] = depth[node] + 1
            # Tree arc parent -> child: pi(child) = pi(parent) + cost.
            # Tree arc child -> parent: pi(child) = pi(parent) - cost.
            if arc.tail == node:
                potential[child] = potential[node] + arc.cost
            else:
                potential[child] = potential[node] - arc.cost
            queue.append(child)

    if any(value == -1 for value in depth):
        raise RuntimeError("Basis is not connected")

    state.parent = parent
    state.parent_arc = parent_arc
    state.depth = depth
    state.potential = potential


def _reduced_cost(arc: _Arc, potential: list[int]) -> int:
    """Reduced cost of the forward direction: cost + pi(tail) - pi(head)."""

    return arc.cost + potential[arc.tail] - potential[arc.head]


def _residual(arc: _Arc, sign: int) -> int | None:
    """Residual capacity of traversing ``arc`` forward (+1) or backward (-1).

    ``None`` means unbounded.
    """

    if sign == -1:
        return arc.flow
    if arc.capacity is None:
        return None
    return arc.capacity - arc.flow


# ---------------------------------------------------------------------------
# Entering arc, fundamental cycle, leaving arc
# ---------------------------------------------------------------------------


def _select_entering(state: _State) -> tuple[int, int, int] | None:
    """Return (arc index, direction, reduced cost) of the first eligible arc.

    Bland-style deterministic rule: scan arcs in their fixed index order
    (original edges in input order, then artificial arcs in node order) and
    take the first nonbasic residual direction with negative reduced cost.

    * at lower bound (flow = 0) and capacity > 0: forward, rc = cost + pi(u) - pi(v);
    * at upper bound (flow = capacity > 0): backward, rc = -(cost + pi(u) - pi(v)).
    """

    for arc_index, arc in enumerate(state.arcs):
        if arc_index in state.tree:
            continue
        reduced = _reduced_cost(arc, state.potential)
        if arc.flow == 0 and _residual(arc, 1) != 0 and reduced < 0:
            return arc_index, 1, reduced
        if arc.flow > 0 and arc.flow == arc.capacity and -reduced < 0:
            return arc_index, -1, -reduced
    return None


def _fundamental_cycle(
    state: _State,
    entering: int,
    direction: int,
) -> tuple[list[tuple[int, int]], int, int]:
    """Build the cycle created by adding the entering residual arc k -> l.

    Returns ``(cycle, entering_position, apex)``. The cycle is listed in
    Cunningham traversal order: apex down to k, then k -> l, then l up to
    the apex. Each item is ``(arc index, sign)``, where sign +1 increases and
    -1 decreases that arc's flow.
    """

    arc = state.arcs[entering]
    k, l = (arc.tail, arc.head) if direction == 1 else (arc.head, arc.tail)

    # Climb from both endpoints to their lowest common ancestor (the apex).
    up_k: list[int] = []
    up_l: list[int] = []
    x, y = k, l
    while state.depth[x] > state.depth[y]:
        up_k.append(x)
        x = state.parent[x]
    while state.depth[y] > state.depth[x]:
        up_l.append(y)
        y = state.parent[y]
    while x != y:
        up_k.append(x)
        x = state.parent[x]
        up_l.append(y)
        y = state.parent[y]
    apex = x

    cycle: list[tuple[int, int]] = []
    for child in reversed(up_k):  # Apex down to k: parent -> child.
        tree_arc = state.parent_arc[child]
        sign = 1 if state.arcs[tree_arc].tail == state.parent[child] else -1
        cycle.append((tree_arc, sign))
    entering_position = len(cycle)
    cycle.append((entering, direction))
    for child in up_l:  # l up to apex: child -> parent.
        tree_arc = state.parent_arc[child]
        sign = 1 if state.arcs[tree_arc].tail == child else -1
        cycle.append((tree_arc, sign))
    return cycle, entering_position, apex


def _select_leaving(
    state: _State,
    cycle: list[tuple[int, int]],
    entering_position: int,
    phase: int,
) -> tuple[int, int]:
    """Return (theta, cycle position of the leaving arc).

    theta is the minimum residual capacity around the cycle. The leaving arc
    is the *last* arc attaining theta in traversal order from the apex
    (Cunningham's strongly feasible rule).

    Phase II exception: artificial arcs are fixed at capacity 0. When a cycle
    passes through R, its final arc (l-side artificial arc into the apex R)
    is blocking but is not allowed to leave; the last blocking arc on the
    apex-to-k side leaves instead. See docs, Theorem 6.
    """

    residuals = [_residual(state.arcs[a], s) for a, s in cycle]
    finite = [value for value in residuals if value is not None]
    if not finite:
        # Impossible: Phase I costs are nonnegative and Phase II capacities
        # are finite, so a negative cycle always has a finite bottleneck.
        raise RuntimeError("Unbounded improving cycle")
    theta = min(finite)

    leaving = -1
    for position, (arc_index, _) in enumerate(cycle):
        if residuals[position] != theta:
            continue
        on_l_side = position > entering_position
        if phase == 2 and on_l_side and state.arcs[arc_index].edge_id is None:
            continue
        leaving = position
    if leaving == -1:
        raise RuntimeError("No admissible leaving arc")
    return theta, leaving


# ---------------------------------------------------------------------------
# Pivot loop
# ---------------------------------------------------------------------------


def _run_phase(state: _State, phase: int, check: bool) -> tuple[int, int]:
    """Pivot until no eligible arc remains. Returns (pivots, degenerate)."""

    pivots = 0
    degenerate = 0
    _rebuild_tree(state)
    if check:
        _check_invariants(state, phase)

    while True:
        choice = _select_entering(state)
        if choice is None:
            return pivots, degenerate
        entering, direction, _ = choice

        cycle, entering_position, _ = _fundamental_cycle(state, entering, direction)
        theta, leaving_position = _select_leaving(
            state, cycle, entering_position, phase
        )

        # Push theta around the cycle; conservation holds at every vertex.
        for arc_index, sign in cycle:
            state.arcs[arc_index].flow += sign * theta

        if leaving_position != entering_position:
            # Exchange basis arcs. Otherwise it is a bound flip: the entering
            # arc moved to its opposite bound and the tree is unchanged.
            state.tree.remove(cycle[leaving_position][0])
            state.tree.add(entering)
            _rebuild_tree(state)

        pivots += 1
        degenerate += int(theta == 0)
        if check:
            _check_invariants(state, phase)


def _check_invariants(state: _State, phase: int) -> None:
    """Assert the basis invariants used by the correctness proofs.

    Used by tests (``check_invariants=True``); costs O(n^2 + m) per pivot.
    """

    size = len(state.balances)
    net = [0] * size
    for arc_index, arc in enumerate(state.arcs):
        if arc.flow < 0 or (arc.capacity is not None and arc.flow > arc.capacity):
            raise AssertionError(f"Arc {arc_index} violates its bounds")
        net[arc.tail] += arc.flow
        net[arc.head] -= arc.flow
        reduced = _reduced_cost(arc, state.potential)
        if arc_index in state.tree:
            if reduced != 0:
                raise AssertionError(f"Tree arc {arc_index} has reduced cost {reduced}")
        elif arc.flow != 0 and arc.flow != arc.capacity:
            raise AssertionError(f"Nonbasic arc {arc_index} is not at a bound")
    if net != state.balances:
        raise AssertionError("Flow conservation failed in the extended network")

    # Strong feasibility: every vertex can push positive flow toward R along
    # its tree path. In Phase II the zero-capacity artificial arcs into R are
    # exempt, so the property is required up to R's children.
    for node in range(size):
        current = node
        while current != state.root:
            arc_index = state.parent_arc[current]
            arc = state.arcs[arc_index]
            if not (phase == 2 and arc.edge_id is None):
                sign = 1 if arc.tail == current else -1
                if _residual(arc, sign) == 0:
                    raise AssertionError(
                        f"Basis is not strongly feasible at arc {arc_index}"
                    )
            current = state.parent[current]


# ---------------------------------------------------------------------------
# Public solver
# ---------------------------------------------------------------------------


def solve_network_simplex(
    network: FlowNetwork,
    *,
    check_invariants: bool = False,
) -> NetworkSimplexResult:
    """Return an exact minimum-cost flow using two-phase Network Simplex.

    Raises ``InfeasibleFlowError`` when Phase I cannot remove all artificial
    flow, and ``ValueError`` for unsupported input (positive lower capacity).
    The input network is never mutated.
    """

    validate_network_simplex_input(network)
    state = _build_extended_network(network)

    # Phase I: original cost 0, artificial cost 1, artificial capacity
    # unbounded. Objective = total artificial flow.
    phase1_pivots, degenerate1 = _run_phase(state, 1, check_invariants)
    artificial_flow = sum(arc.flow for arc in state.arcs if arc.edge_id is None)
    if artificial_flow > 0:
        raise InfeasibleFlowError(
            "Cannot satisfy every node balance: Phase I left "
            f"{artificial_flow} units of artificial flow"
        )

    # Phase II: fix artificial arcs at capacity 0 and cost 0 (they stay only
    # as bookkeeping tree arcs and can never carry flow or re-enter), and
    # restore original costs.
    for arc_index, arc in enumerate(state.arcs):
        arc.cost = state.original_cost[arc_index]
        if arc.edge_id is None:
            arc.capacity = 0
    phase2_pivots, degenerate2 = _run_phase(state, 2, check_invariants)

    flow = {arc.edge_id: arc.flow for arc in state.arcs if arc.edge_id is not None}
    # Independent check through Stage 1 validation and cost evaluation.
    evaluation = evaluate_flow(network, flow)
    total_cost = sum(edge.unit_cost * flow[edge.id] for edge in network.edges)
    if evaluation.total_cost != total_cost:
        raise RuntimeError("Independent cost calculation disagrees with Stage 1")

    return NetworkSimplexResult(
        flow=flow,
        total_cost=total_cost,
        required_flow=sum(node.balance for node in network.nodes if node.balance > 0),
        potentials={
            node.id: state.potential[position]
            for position, node in enumerate(network.nodes)
        },
        phase1_pivots=phase1_pivots,
        phase2_pivots=phase2_pivots,
        degenerate_pivots=degenerate1 + degenerate2,
    )

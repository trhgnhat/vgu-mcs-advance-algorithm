"""Stage 5 simplified minimum-ratio cycle canceling for minimum-cost flow.

The method is the discrete, exact, small-graph counterpart of one step of
Paper 1 (Chen et al., J. ACM 72(3), 2025, Section 6): Paper 1 repeatedly finds
a circulation ``Delta`` that (approximately) minimizes ``g^T Delta / ||L Delta||_1``.
Here the gradient ``g`` is replaced by the true unit costs and ``Delta`` by a
directed residual cycle ``W``, so each iteration solves exactly::

    minimize  ratio(W) = cost(W) / length(W)   over directed residual cycles W

and pushes the bottleneck residual capacity around ``W`` when the ratio is
negative. No negative cycle left means the flow is optimal.

Algorithm outline:

1. Initial feasible flow: Stage 02 Edmonds-Karp on a super-source/super-sink
   copy of the network (costs ignored). Max-flow value < total supply means
   the instance is infeasible.
2. Find a minimum-ratio residual cycle (exactly, with ``Fraction``) using
   Lawler/Dinkelbach-style parametric search: start from any negative cycle,
   then repeatedly ask Bellman-Ford for a cycle with ``cost - lam * length < 0``
   where ``lam`` is the best ratio so far. Each answer has a strictly smaller
   ratio; when none exists, ``lam`` is the minimum ratio.
3. Cancel: push the bottleneck residual capacity around the cycle. With
   integer data the cost drops by at least 1, so the method terminates.

Two length functions are available:

* ``"unit"`` (default): every residual arc has length 1, so the ratio is the
  cycle *mean* cost (Goldberg-Tarjan minimum-mean cycle canceling).
* ``"inverse_residual"``: length ``1 / residual capacity``. Nearly saturated
  arcs look long, mimicking Paper 1's barrier lengths
  ``ell_e = (u_e - f_e)^(-1-alpha) + f_e^(-1-alpha)`` with ``alpha -> 0``.

Small example (``examples/stage5/detour_cancel.json``)::

    s (balance 2) --direct: cap 2, cost 5----------------> d (balance -2)
    s --s_m: cap 2, cost 1--> m --m_d: cap 2, cost 1--> d

    Edmonds-Karp sends both units on the 1-hop route ``direct`` (cost 10).
    Residual cycle s -> m -> d -> s (back along direct) costs 1 + 1 - 5 = -3,
    mean -1. Cancel 2 units: s_m = m_d = 2, direct = 0, cost 4 (optimal).
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .edmonds_karp import solve_edmonds_karp
from .evaluation import evaluate_flow
from .max_flow import MaxFlowProblem
from .min_cost_flow import InfeasibleFlowError
from .models import Edge, FlowNetwork, Node
from .validation import validate_flow, validate_network

LENGTH_FUNCTIONS = ("unit", "inverse_residual")


@dataclass(frozen=True)
class ResidualCycleArc:
    """One arc of a residual cycle.

    ``direction`` is ``+1`` for a forward arc (raise flow on ``edge_id``) and
    ``-1`` for a backward arc (lower flow on ``edge_id``).
    """

    edge_id: str
    direction: int
    tail: str
    head: str
    cost: int  # unit_cost for forward arcs, -unit_cost for backward arcs.
    residual: int


@dataclass(frozen=True)
class CancellationStep:
    """Trace record of one cycle cancellation (traceable cost decrease)."""

    cycle: tuple[ResidualCycleArc, ...]
    cycle_cost: int  # Sum of residual arc costs, always < 0.
    ratio: Fraction  # cycle_cost / cycle length; the minimum over all cycles.
    bottleneck: int  # Units pushed around the cycle.
    cost_before: int
    cost_after: int  # = cost_before + cycle_cost * bottleneck.
    ratio_searches: int  # Bellman-Ford calls used to find this cycle.


@dataclass(frozen=True)
class CycleCancelingResult:
    """An optimal original-edge flow, its certificate, and the cancel trace.

    ``potentials`` use the Network Simplex convention: with
    ``rc(e) = unit_cost(e) + pi(source) - pi(target)``, ``rc > 0`` implies
    zero flow and ``rc < 0`` implies flow at capacity.
    """

    flow: dict[str, int]
    total_cost: int
    required_flow: int
    initial_cost: int
    potentials: dict[str, int]
    length: str
    cancellations: int
    ratio_searches: int
    trace: tuple[CancellationStep, ...]


def validate_cycle_canceling_input(network: FlowNetwork) -> None:
    """Stage 1 rules plus the Stage 5 scope: zero lower capacities and
    nonnegative unit costs (see the project's negative-cost disclaimer)."""

    validate_network(network)
    for edge in network.edges:
        if edge.lower_capacity != 0:
            raise ValueError(
                f"Edge '{edge.id}': cycle canceling lower_capacity must be 0, "
                f"received {edge.lower_capacity}"
            )
        if edge.unit_cost < 0:
            raise ValueError(
                f"Edge '{edge.id}': cycle canceling unit_cost must be "
                f"nonnegative, received {edge.unit_cost}"
            )


# ---------------------------------------------------------------------------
# Step 1: initial feasible flow from Stage 02 Edmonds-Karp
# ---------------------------------------------------------------------------


def _fresh_name(base: str, used: set[str]) -> str:
    """Return ``base`` with underscores appended until it is unused."""

    name = base
    while name in used:
        name += "_"
    used.add(name)
    return name


def initial_feasible_flow(network: FlowNetwork) -> dict[str, int]:
    """Any feasible flow, via max flow on a super-source/super-sink copy.

    Example: supplies {a: 3}, demands {d: -3} become edges S -> a (cap 3) and
    d -> T (cap 3); the balances are met iff the max S-T flow equals 3.
    """

    node_ids = {node.id for node in network.nodes}
    edge_ids = {edge.id for edge in network.edges}
    source = _fresh_name("__S", node_ids)
    sink = _fresh_name("__T", node_ids)

    nodes = [Node(node.id, 0) for node in network.nodes]
    nodes += [Node(source, 0), Node(sink, 0)]
    # Max flow ignores costs, so every copied edge gets cost 0.
    edges = [
        Edge(edge.id, edge.source, edge.target, edge.capacity, 0)
        for edge in network.edges
    ]
    for node in network.nodes:
        if node.balance > 0:
            edges.append(Edge(_fresh_name(f"__S_{node.id}", edge_ids),
                              source, node.id, node.balance, 0))
        elif node.balance < 0:
            edges.append(Edge(_fresh_name(f"__T_{node.id}", edge_ids),
                              node.id, sink, -node.balance, 0))

    problem = MaxFlowProblem(FlowNetwork(tuple(nodes), tuple(edges)), source, sink)
    result = solve_edmonds_karp(problem)
    supply = sum(node.balance for node in network.nodes if node.balance > 0)
    if result.value < supply:
        raise InfeasibleFlowError(
            "Cannot satisfy every node balance: max flow "
            f"{result.value} < total supply {supply}"
        )
    return {edge.id: result.flow[edge.id] for edge in network.edges}


# ---------------------------------------------------------------------------
# Step 2: residual graph and minimum-ratio cycle
# ---------------------------------------------------------------------------


def residual_arcs(
    network: FlowNetwork, flow: dict[str, int]
) -> list[ResidualCycleArc]:
    """Residual arcs with positive residual capacity (Lecture 7, slide 118)."""

    arcs = []
    for edge in network.edges:
        value = flow[edge.id]
        if value < edge.capacity:  # Can still push forward.
            arcs.append(ResidualCycleArc(edge.id, +1, edge.source, edge.target,
                                         edge.unit_cost, edge.capacity - value))
        if value > 0:  # Can cancel flow by going backward.
            arcs.append(ResidualCycleArc(edge.id, -1, edge.target, edge.source,
                                         -edge.unit_cost, value))
    return arcs


def arc_length(arc: ResidualCycleArc, length: str) -> Fraction:
    """Length ``ell(a) > 0`` of a residual arc under the chosen function."""

    if length == "unit":
        return Fraction(1)
    return Fraction(1, arc.residual)  # "inverse_residual"


def cycle_ratio(cycle: tuple[ResidualCycleArc, ...], length: str) -> Fraction:
    """``cost(W) / length(W)`` for a residual cycle ``W``."""

    total_cost = sum(arc.cost for arc in cycle)
    total_length = sum(arc_length(arc, length) for arc in cycle)
    return Fraction(total_cost) / total_length


def find_negative_cycle(
    node_ids: list[str],
    arcs: list[ResidualCycleArc],
    weight: dict[int, Fraction | int],
) -> tuple[tuple[ResidualCycleArc, ...] | None, dict[str, Fraction | int]]:
    """Bellman-Ford from a virtual source joined to every node with weight 0.

    Returns ``(cycle, distances)``. ``cycle`` is a simple directed cycle of
    negative total ``weight`` or ``None``. When it is ``None``, ``distances``
    satisfy ``dist[head] <= dist[tail] + weight`` on every arc.
    """

    distance: dict[str, Fraction | int] = {node: 0 for node in node_ids}
    predecessor: dict[str, int] = {}  # node -> index of the arc entering it
    last_updated = None
    for _ in range(len(node_ids)):
        last_updated = None
        for index, arc in enumerate(arcs):
            candidate = distance[arc.tail] + weight[index]
            if candidate < distance[arc.head]:
                distance[arc.head] = candidate
                predecessor[arc.head] = index
                last_updated = arc.head
        if last_updated is None:
            return None, distance  # Converged: no negative cycle.

    # A relaxation in pass n means a negative cycle. Walking n predecessor
    # steps back from the last updated node lands on that cycle.
    node = last_updated
    for _ in range(len(node_ids)):
        node = arcs[predecessor[node]].tail
    cycle = []
    current = node
    while True:
        arc = arcs[predecessor[current]]
        cycle.append(arc)
        current = arc.tail
        if current == node:
            break
    cycle.reverse()  # Follow arcs in their own direction.
    return tuple(cycle), distance


def find_min_ratio_cycle(
    node_ids: list[str],
    arcs: list[ResidualCycleArc],
    length: str,
) -> tuple[tuple[ResidualCycleArc, ...] | None, Fraction | None, int, dict]:
    """Exact minimum of ``cost(W) / length(W)`` over residual cycles ``W``.

    Returns ``(cycle, ratio, searches, distances)``. ``cycle`` is ``None`` when
    no residual cycle has negative cost; then ``distances`` (integers) are
    shortest-path potentials certifying optimality.

    Why the loop finds the minimum: lengths are positive, so
    ``cost(W) - lam * length(W) < 0``  <=>  ``ratio(W) < lam``. Bellman-Ford
    returns such a cycle whenever one exists; every new cycle therefore has a
    strictly smaller ratio, there are finitely many simple cycles, and the
    loop stops exactly when no cycle beats ``lam``, i.e. ``lam`` is minimal.
    """

    # lam = 0 first: is there any negative-cost cycle at all?
    cost_weight = {index: arc.cost for index, arc in enumerate(arcs)}
    cycle, distances = find_negative_cycle(node_ids, arcs, cost_weight)
    searches = 1
    if cycle is None:
        return None, None, searches, distances

    lengths = {index: arc_length(arc, length) for index, arc in enumerate(arcs)}
    while True:
        lam = cycle_ratio(cycle, length)
        weight = {i: arcs[i].cost - lam * lengths[i] for i in range(len(arcs))}
        better, _ = find_negative_cycle(node_ids, arcs, weight)
        searches += 1
        if better is None:
            return cycle, lam, searches, distances
        cycle = better


# ---------------------------------------------------------------------------
# Step 3: cancellation loop
# ---------------------------------------------------------------------------


def solve_cycle_canceling(
    network: FlowNetwork,
    *,
    length: str = "unit",
    check_invariants: bool = False,
) -> CycleCancelingResult:
    """Return an exact minimum-cost flow by minimum-ratio cycle canceling.

    Raises ``InfeasibleFlowError`` when no flow meets every balance and
    ``ValueError`` for unsupported input. ``check_invariants=True`` validates
    feasibility (Stage 01) after every cancellation. The input is not mutated.
    """

    if length not in LENGTH_FUNCTIONS:
        raise ValueError(f"length must be one of {LENGTH_FUNCTIONS}, got {length!r}")
    validate_cycle_canceling_input(network)

    flow = initial_feasible_flow(network)
    costs = {edge.id: edge.unit_cost for edge in network.edges}
    cost = sum(costs[edge_id] * value for edge_id, value in flow.items())
    initial_cost = cost
    node_ids = [node.id for node in network.nodes]
    trace: list[CancellationStep] = []
    total_searches = 0

    while True:
        arcs = residual_arcs(network, flow)
        cycle, ratio, searches, distances = find_min_ratio_cycle(node_ids, arcs, length)
        total_searches += searches
        if cycle is None:
            break  # No negative residual cycle: the flow is optimal.

        # Push the bottleneck around the cycle; conservation is preserved
        # because every node on the cycle gains and loses the same amount.
        bottleneck = min(arc.residual for arc in cycle)
        for arc in cycle:
            flow[arc.edge_id] += arc.direction * bottleneck
        cycle_cost = sum(arc.cost for arc in cycle)
        new_cost = cost + cycle_cost * bottleneck
        trace.append(CancellationStep(tuple(cycle), cycle_cost, ratio,
                                      bottleneck, cost, new_cost, searches))
        cost = new_cost
        if check_invariants:
            validate_flow(network, flow)
            recomputed = sum(costs[e] * v for e, v in flow.items())
            if recomputed != cost:
                raise RuntimeError("Trace cost disagrees with recomputed cost")

    # Independent check through Stage 1 validation and cost evaluation.
    evaluation = evaluate_flow(network, flow)
    if evaluation.total_cost != cost:
        raise RuntimeError("Independent cost calculation disagrees with Stage 1")

    # Shortest-path distances d satisfy d[head] <= d[tail] + cost on every
    # residual arc, so pi = d is an optimality certificate.
    return CycleCancelingResult(
        flow=dict(flow),
        total_cost=cost,
        required_flow=sum(node.balance for node in network.nodes if node.balance > 0),
        initial_cost=initial_cost,
        potentials={node: int(distances[node]) for node in node_ids},
        length=length,
        cancellations=len(trace),
        ratio_searches=total_searches,
        trace=tuple(trace),
    )

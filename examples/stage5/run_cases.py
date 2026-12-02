"""Run the manually derived Stage 5 minimum-ratio cycle-canceling examples.

Four groups of cases:
1. Stage 5 fixtures with hand-derived cancellation traces, for both length
   functions (``unit`` = minimum mean cycle, ``inverse_residual``).
2. Every feasible nonnegative-cost Stage 3/4 fixture: cycle canceling must
   match the optimal cost of SSP and Network Simplex.
3. Infeasible inputs.
4. Unsupported inputs (positive lower capacity, negative unit cost).
"""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from renewable_routing.cycle_canceling import solve_cycle_canceling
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
STAGE4 = EXAMPLES.parent / "stage4"

# (file, length, expected final flow, expected trace). Each trace entry is
# (cycle as "edge+"/"edge-" strings in cycle order, ratio, bottleneck,
# cost after). Derived by hand in docs/stage_05_min_ratio_cycle_canceling.md,
# Section 9. Edmonds-Karp always starts on the 1-hop edge "direct".
TRACED_CASES = (
    # Start cost 10. Cycle s->m->d->s costs 1 + 1 - 5 = -3 over 3 arcs.
    ("detour_cancel.json", "unit",
     {"direct": 0, "s_m": 2, "m_d": 2},
     ((("direct-", "s_m+", "m_d+"), Fraction(-1), 2, 4),)),
    # Same cycle; each arc has residual 2, so length 3/2 and ratio -2.
    ("detour_cancel.json", "inverse_residual",
     {"direct": 0, "s_m": 2, "m_d": 2},
     ((("direct-", "s_m+", "m_d+"), Fraction(-2), 2, 4),)),
    # Start cost 10. Detour a: -2/3 per arc; detour b: -7/4 per arc. The
    # minimum mean picks b directly and finishes in one cancellation.
    ("two_detours.json", "unit",
     {"direct": 0, "s_a": 0, "a_d": 0, "s_b1": 1, "b1_b2": 1, "b2_d": 1},
     ((("b2_d+", "direct-", "s_b1+", "b1_b2+"), Fraction(-7, 4), 1, 3),)),
    # Start cost 20. Unit lengths prefer route b (mean -2 < -4/3) ...
    ("length_choice.json", "unit",
     {"direct": 0, "s_a": 1, "a_d": 1, "s_b": 1, "b_d": 1},
     ((("b_d+", "direct-", "s_b+"), Fraction(-2), 1, 14),
      (("direct-", "s_a+", "a_d+"), Fraction(-4, 3), 1, 10))),
    # ... inverse-residual lengths prefer the wide route a (-8/3 < -12/5),
    # then reroute one unit from a to b. Different path, same optimum.
    ("length_choice.json", "inverse_residual",
     {"direct": 0, "s_a": 1, "a_d": 1, "s_b": 1, "b_d": 1},
     ((("s_a+", "a_d+", "direct-"), Fraction(-8, 3), 2, 12),
      (("a_d-", "s_a-", "s_b+", "b_d+"), Fraction(-2, 3), 1, 10))),
)

REFERENCE_CASES = (
    STAGE3 / "single_path.json",
    STAGE3 / "alternative_routes.json",
    STAGE3 / "multiple_supplies_demands.json",
    STAGE3 / "reverse_rerouting.json",
    STAGE3 / "zero_cost.json",
    STAGE3 / "zero_demand.json",
    STAGE3 / "parallel_edges.json",
    STAGE4 / "zero_capacity_opposite.json",
    STAGE4 / "simultaneous_bottlenecks.json",
)

INFEASIBLE_CASES = (
    STAGE4 / "infeasible_disconnected.json",
    STAGE3 / "infeasible_bottleneck.json",
)


def _arc_label(arc) -> str:
    return f"{arc.edge_id}{'+' if arc.direction > 0 else '-'}"


def _unsupported_networks() -> tuple[tuple[str, FlowNetwork], ...]:
    return (
        ("positive lower capacity", FlowNetwork(
            (Node("source", 1), Node("city", -1)),
            (Edge("positive_lower", "source", "city", 1, 1, lower_capacity=1),),
        )),
        ("negative unit cost", load_network(STAGE4 / "negative_cost_route.json")),
    )


def main() -> int:
    """Run every Stage 5 case and print a verdict (and trace) for each."""

    matched = 0
    total = (
        len(TRACED_CASES) + len(REFERENCE_CASES)
        + len(INFEASIBLE_CASES) + len(_unsupported_networks())
    )

    for filename, length, expected_flow, expected_trace in TRACED_CASES:
        network = load_network(EXAMPLES / filename)
        result = solve_cycle_canceling(network, length=length, check_invariants=True)
        validate_flow(network, result.flow)
        trace = tuple(
            (tuple(_arc_label(arc) for arc in step.cycle), step.ratio,
             step.bottleneck, step.cost_after)
            for step in result.trace
        )
        passed = result.flow == expected_flow and trace == expected_trace
        matched += int(passed)
        print(f"{filename} [{length}]: {'PASS' if passed else 'FAIL'}; "
              f"initial cost={result.initial_cost}")
        for cycle, ratio, bottleneck, cost_after in trace:
            print(f"    cancel {' '.join(cycle)}: ratio={ratio}, "
                  f"push={bottleneck}, cost -> {cost_after}")
        print(f"    final flow={result.flow}; potentials={result.potentials}")

    for path in REFERENCE_CASES:
        network = load_network(path)
        ssp = solve_successive_shortest_path(network).total_cost
        simplex = solve_network_simplex(network).total_cost
        costs = []
        for length in ("unit", "inverse_residual"):
            result = solve_cycle_canceling(network, length=length, check_invariants=True)
            validate_flow(network, result.flow)
            costs.append(result.total_cost)
        passed = costs[0] == costs[1] == ssp == simplex
        matched += int(passed)
        print(f"{path.parent.name}/{path.name}: {'PASS' if passed else 'FAIL'}; "
              f"cycle canceling cost={costs}; SSP={ssp}; network simplex={simplex}")

    for path in INFEASIBLE_CASES:
        try:
            solve_cycle_canceling(load_network(path))
        except InfeasibleFlowError as error:
            matched += 1
            print(f"{path.parent.name}/{path.name}: PASS; {error}")
        else:
            print(f"{path.parent.name}/{path.name}: FAIL; infeasibility not reported")

    for label, network in _unsupported_networks():
        before = replace(network)
        try:
            solve_cycle_canceling(network)
        except ValueError as error:
            passed = network == before and not isinstance(error, InfeasibleFlowError)
            matched += int(passed)
            print(f"{label}: {'PASS' if passed else 'FAIL'}; {error}")
        else:
            print(f"{label}: FAIL; unsupported input was accepted")

    print(f"Summary: {matched}/{total} Stage 5 cases matched expected outcomes")
    return 0 if matched == total else 1


if __name__ == "__main__":
    raise SystemExit(main())

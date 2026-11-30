"""Stage 3 minimum-cost-flow result and supported-input contract."""

from dataclasses import dataclass

from .models import FlowNetwork
from .validation import validate_network


class InfeasibleFlowError(ValueError):
    """Raised when the supported network cannot satisfy every node balance."""


@dataclass(frozen=True)
class MinimumCostFlowResult:
    """A complete feasible original-edge flow returned by the SSP solver."""

    flow: dict[str, int]
    total_cost: int
    required_flow: int
    sent_flow: int
    augmentations: int


def validate_ssp_input(network: FlowNetwork) -> None:
    """Validate the subset supported by successive shortest paths."""

    validate_network(network)
    for edge in network.edges:
        if edge.lower_capacity != 0:
            raise ValueError(
                f"Edge '{edge.id}': SSP lower_capacity must be 0, "
                f"received {edge.lower_capacity}"
            )
        if edge.unit_cost < 0:
            raise ValueError(
                f"Edge '{edge.id}': SSP unit_cost must be nonnegative, "
                f"received {edge.unit_cost}"
            )

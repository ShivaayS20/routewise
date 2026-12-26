import pytest

from app.domain.models import ObjectiveMode, Plan, PlanStatus, Route, Scenario, Stop
from app.scenarios import SCENARIO_DIR, load_scenario


@pytest.fixture
def tiny() -> Scenario:
    return load_scenario(SCENARIO_DIR / "tiny.json")


@pytest.fixture
def best_tiny_plan() -> Plan:
    """The shortest plan, worked out by hand in docs/decisions.md."""
    return Plan(
        scenario_id="tiny",
        algorithm="by_hand",
        objective_mode=ObjectiveMode.OPERATIONAL_DISTANCE,
        status=PlanStatus.FEASIBLE,
        routes=(
            Route("V1", 0, (Stop("B", 10, 10, 12, 4), Stop("C", 18, 20, 22, 8)), 30, 24),
            Route("V2", 0, (Stop("A", 6, 6, 8, 4),), 14, 12),
        ),
        unserved=(),
    )

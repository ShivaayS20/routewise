from dataclasses import replace

import pytest

from app import planner
from app.domain.models import ObjectiveMode, Plan, Scenario, UnservedOrder, UnservedReason
from app.domain.plan_validation import ViolationCode, validate_plan
from app.optimization.alns import SearchSettings
from app.optimization.baseline import nearest_feasible
from app.optimization.evaluation import Problem, StepResult, explain_unserved
from app.planner import Algorithm, InvalidPlanError, run_planner
from app.routing.costs import PlanarCosts
from tests.helpers import BlockedCosts, random_scenario

SHORT_SEARCH = SearchSettings(rounds=60, fleet_rounds=30)


@pytest.mark.parametrize("algorithm", Algorithm)
@pytest.mark.parametrize("mode", ObjectiveMode)
def test_random_scenarios_give_valid_repeatable_plans(
    algorithm: Algorithm, mode: ObjectiveMode
) -> None:
    served = unserved = 0
    for seed in range(100):
        scenario = random_scenario(seed)
        costs = PlanarCosts(scenario)
        run = run_planner(scenario, costs, algorithm, mode, SHORT_SEARCH)
        assert validate_plan(scenario, run.plan, costs) == []
        assert run_planner(scenario, costs, algorithm, mode, SHORT_SEARCH).plan == run.plan
        keys = [step.after.key(mode) for step in run.steps]
        assert keys == sorted(keys, reverse=True)
        assert keys[-1] == run.objective.key(mode)
        served += run.objective.served_orders
        unserved += run.objective.unserved_orders
    assert served > 100
    assert unserved > 100


def test_invalid_solver_output_is_rejected(tiny: Scenario, monkeypatch: pytest.MonkeyPatch) -> None:
    def understate_distance(problem: Problem) -> StepResult:
        routes = nearest_feasible(problem).routes
        return StepResult([replace(routes[0], distance=1), *routes[1:]])

    monkeypatch.setitem(
        planner._METHODS, Algorithm.NEAREST_FEASIBLE, planner.Method(understate_distance)
    )
    with pytest.raises(InvalidPlanError) as caught:
        run_planner(
            tiny, PlanarCosts(tiny), Algorithm.NEAREST_FEASIBLE, ObjectiveMode.OPERATIONAL_DISTANCE
        )
    assert [violation.code for violation in caught.value.violations] == [ViolationCode.MISREPORTED]


def test_full_local_search_repeats_until_every_step_has_nothing_left() -> None:
    repeated = 0
    for seed in range(60):
        scenario = random_scenario(seed)
        costs = PlanarCosts(scenario)
        algorithm = Algorithm.CLARKE_WRIGHT_LOCAL_SEARCH
        steps = run_planner(scenario, costs, algorithm, ObjectiveMode.OPERATIONAL_DURATION).steps
        assert [step.name for step in steps[:5]] == [
            "clarke_wright",
            "eliminate_vehicles",
            "two_opt",
            "relocate",
            "or_opt",
        ]
        assert all(step.moves and step.moves.accepted == 0 for step in steps[-3:])
        repeated += len(steps) > 5
    assert repeated > 0


def test_unserved_figures_handle_missing_paths(tiny: Scenario, best_tiny_plan: Plan) -> None:
    left_out = tuple(UnservedOrder(order, UnservedReason.UNREACHABLE) for order in "ABC")
    unserved = replace(best_tiny_plan, routes=(), unserved=left_out)
    costs = BlockedCosts(tiny, ("depot", "A"), ("B", "depot"))
    a, b, c = explain_unserved(tiny, unserved, costs)
    assert (a.earliest_arrival, a.earliest_return) == (None, None)
    assert (b.earliest_arrival, b.earliest_return) == (10, None)
    # C opens at 20, takes 2 and is 8 from the depot.
    assert (c.earliest_arrival, c.earliest_return) == (8, 30)

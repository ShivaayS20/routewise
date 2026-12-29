from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from itertools import cycle
from time import perf_counter

from app.domain.models import ObjectiveMode, Plan, Route, Scenario
from app.domain.objective import Objective, measure
from app.domain.plan_validation import Violation, validate_plan
from app.optimization.alns import SearchSettings, adaptive_search
from app.optimization.baseline import nearest_feasible
from app.optimization.elimination import eliminate_vehicles
from app.optimization.evaluation import (
    MoveCounts,
    OperatorUse,
    Problem,
    StepResult,
    assemble_plan,
)
from app.optimization.local_search import two_opt
from app.optimization.savings import clarke_wright
from app.optimization.segment_moves import or_opt, relocate
from app.routing.costs import TravelCosts


class Algorithm(StrEnum):
    NEAREST_FEASIBLE = "nearest_feasible"
    CLARKE_WRIGHT = "clarke_wright"
    CLARKE_WRIGHT_TWO_OPT = "clarke_wright_two_opt"
    CLARKE_WRIGHT_LOCAL_SEARCH = "clarke_wright_local_search"
    ADAPTIVE_SEARCH = "adaptive_search"


DEFAULT_SEARCH = SearchSettings()


@dataclass(frozen=True, slots=True)
class Method:
    """How to build a plan, and the steps then repeated in turn until none of them helps.

    With `searches`, an adaptive search follows, and then the same steps once more.
    """

    construct: Callable[[Problem], StepResult]
    improvements: tuple[Callable[[Problem, list[Route]], StepResult], ...] = ()
    searches: bool = False


_LOCAL_SEARCH = (eliminate_vehicles, two_opt, relocate, or_opt)
_METHODS = {
    Algorithm.NEAREST_FEASIBLE: Method(nearest_feasible),
    Algorithm.CLARKE_WRIGHT: Method(clarke_wright),
    Algorithm.CLARKE_WRIGHT_TWO_OPT: Method(clarke_wright, (two_opt,)),
    Algorithm.CLARKE_WRIGHT_LOCAL_SEARCH: Method(clarke_wright, _LOCAL_SEARCH),
    Algorithm.ADAPTIVE_SEARCH: Method(clarke_wright, _LOCAL_SEARCH, searches=True),
}


@dataclass(frozen=True, slots=True)
class SolverStep:
    """`before` is null for the construction step, which starts from nothing.

    `operators` is empty except for the adaptive search.
    """

    name: str
    before: Objective | None
    after: Objective
    moves: MoveCounts | None
    operators: tuple[OperatorUse, ...]
    runtime_seconds: float


@dataclass(frozen=True, slots=True)
class PlanRun:
    """A validated plan. `search` holds the seed and settings if the algorithm uses chance."""

    plan: Plan
    objective: Objective
    steps: tuple[SolverStep, ...]
    search: SearchSettings | None
    runtime_seconds: float


class InvalidPlanError(RuntimeError):
    """A solver returned a plan that breaks a constraint, which is always a defect."""

    def __init__(self, algorithm: Algorithm, violations: list[Violation]) -> None:
        self.violations = violations
        details = "; ".join(violation.message for violation in violations)
        super().__init__(f"{algorithm} produced an invalid plan: {details}")


def run_planner(
    scenario: Scenario,
    costs: TravelCosts,
    algorithm: Algorithm,
    mode: ObjectiveMode,
    search: SearchSettings = DEFAULT_SEARCH,
    report: Callable[[float], None] = lambda _: None,
) -> PlanRun:
    """Run each step of the algorithm, validating and measuring the plan after every one.

    `report` is called often with the progress from 0 to 1. It may raise to stop the run.
    """
    problem = Problem(scenario, costs, mode)
    method = _METHODS[algorithm]
    steps: list[SolverStep] = []

    progress = 0.0

    def record(name: str, solve: Callable[[], StepResult]) -> Plan:
        report(progress)
        started = perf_counter()
        result = solve()
        runtime = perf_counter() - started
        plan = assemble_plan(scenario, algorithm, mode, result.routes, costs)
        if violations := validate_plan(scenario, plan, costs):
            raise InvalidPlanError(algorithm, violations)
        before = steps[-1].after if steps else None
        steps.append(
            SolverStep(name, before, measure(plan), result.moves, result.operators, runtime)
        )
        return plan

    def improve_until_settled(plan: Plan) -> Plan:
        # Each step already runs until it finds nothing more itself, so an accepted move only makes
        # the other steps worth trying again.
        settled = 0
        for improve in cycle(method.improvements):
            plan = record(improve.__name__, partial(improve, problem, list(plan.routes)))
            moves = steps[-1].moves
            settled = 1 if moves and moves.accepted else settled + 1
            if settled >= len(method.improvements):
                break
        return plan

    plan = record(method.construct.__name__, partial(method.construct, problem))
    plan = improve_until_settled(plan)
    if method.searches:
        routes = list(plan.routes)
        plan = record("adaptive_search", partial(adaptive_search, problem, routes, search, report))
        progress = 1.0
        plan = improve_until_settled(plan)
    return PlanRun(
        plan,
        steps[-1].after,
        tuple(steps),
        search=search if method.searches else None,
        runtime_seconds=sum(step.runtime_seconds for step in steps),
    )

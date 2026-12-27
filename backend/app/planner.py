from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from itertools import cycle
from time import perf_counter

from app.domain.models import ObjectiveMode, Plan, Route, Scenario
from app.domain.objective import Objective, measure
from app.domain.plan_validation import Violation, validate_plan
from app.optimization.baseline import nearest_feasible
from app.optimization.elimination import eliminate_vehicles
from app.optimization.evaluation import MoveCounts, Problem, StepResult, assemble_plan
from app.optimization.local_search import two_opt
from app.optimization.savings import clarke_wright
from app.optimization.segment_moves import or_opt, relocate
from app.routing.costs import TravelCosts


class Algorithm(StrEnum):
    NEAREST_FEASIBLE = "nearest_feasible"
    CLARKE_WRIGHT = "clarke_wright"
    CLARKE_WRIGHT_TWO_OPT = "clarke_wright_two_opt"
    CLARKE_WRIGHT_LOCAL_SEARCH = "clarke_wright_local_search"


@dataclass(frozen=True, slots=True)
class Method:
    """How to build a plan, and the steps then repeated in turn until none of them helps."""

    construct: Callable[[Problem], StepResult]
    improvements: tuple[Callable[[Problem, list[Route]], StepResult], ...] = ()


_METHODS = {
    Algorithm.NEAREST_FEASIBLE: Method(nearest_feasible),
    Algorithm.CLARKE_WRIGHT: Method(clarke_wright),
    Algorithm.CLARKE_WRIGHT_TWO_OPT: Method(clarke_wright, (two_opt,)),
    Algorithm.CLARKE_WRIGHT_LOCAL_SEARCH: Method(
        clarke_wright, (eliminate_vehicles, two_opt, relocate, or_opt)
    ),
}


@dataclass(frozen=True, slots=True)
class SolverStep:
    """`before` is null for the construction step, which starts from nothing."""

    name: str
    before: Objective | None
    after: Objective
    moves: MoveCounts | None
    runtime_seconds: float


@dataclass(frozen=True, slots=True)
class PlanRun:
    """A validated plan. `seed` is null for deterministic algorithms."""

    plan: Plan
    objective: Objective
    steps: tuple[SolverStep, ...]
    seed: int | None
    runtime_seconds: float


class InvalidPlanError(RuntimeError):
    """A solver returned a plan that breaks a constraint, which is always a defect."""

    def __init__(self, algorithm: Algorithm, violations: list[Violation]) -> None:
        self.violations = violations
        details = "; ".join(violation.message for violation in violations)
        super().__init__(f"{algorithm} produced an invalid plan: {details}")


def run_planner(
    scenario: Scenario, costs: TravelCosts, algorithm: Algorithm, mode: ObjectiveMode
) -> PlanRun:
    """Run each step of the algorithm, validating and measuring the plan after every one."""
    problem = Problem(scenario, costs, mode)
    method = _METHODS[algorithm]
    steps: list[SolverStep] = []

    def record(name: str, solve: Callable[[], StepResult]) -> Plan:
        started = perf_counter()
        result = solve()
        runtime = perf_counter() - started
        plan = assemble_plan(scenario, algorithm, mode, result.routes, costs)
        if violations := validate_plan(scenario, plan, costs):
            raise InvalidPlanError(algorithm, violations)
        before = steps[-1].after if steps else None
        steps.append(SolverStep(name, before, measure(plan), result.moves, runtime))
        return plan

    plan = record(method.construct.__name__, partial(method.construct, problem))
    # Each step already runs until it finds nothing more itself, so an accepted move only makes the
    # other steps worth trying again.
    settled = 0
    for improve in cycle(method.improvements):
        plan = record(improve.__name__, partial(improve, problem, list(plan.routes)))
        moves = steps[-1].moves
        settled = 1 if moves and moves.accepted else settled + 1
        if settled >= len(method.improvements):
            break
    return PlanRun(
        plan,
        steps[-1].after,
        tuple(steps),
        seed=None,
        runtime_seconds=sum(step.runtime_seconds for step in steps),
    )

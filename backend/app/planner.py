from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from time import perf_counter

from app.domain.models import ObjectiveMode, Plan, Route, Scenario
from app.domain.objective import Objective, measure
from app.domain.plan_validation import Violation, validate_plan
from app.optimization.baseline import nearest_feasible
from app.optimization.evaluation import MoveCounts, Problem, StepResult, assemble_plan
from app.optimization.local_search import two_opt
from app.optimization.savings import clarke_wright
from app.routing.costs import TravelCosts


class Algorithm(StrEnum):
    NEAREST_FEASIBLE = "nearest_feasible"
    CLARKE_WRIGHT = "clarke_wright"
    CLARKE_WRIGHT_TWO_OPT = "clarke_wright_two_opt"


@dataclass(frozen=True, slots=True)
class Method:
    construct: Callable[[Problem], StepResult]
    improvements: tuple[Callable[[Problem, list[Route]], StepResult], ...] = ()


_METHODS = {
    Algorithm.NEAREST_FEASIBLE: Method(nearest_feasible),
    Algorithm.CLARKE_WRIGHT: Method(clarke_wright),
    Algorithm.CLARKE_WRIGHT_TWO_OPT: Method(clarke_wright, (two_opt,)),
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
    for improve in method.improvements:
        plan = record(improve.__name__, partial(improve, problem, list(plan.routes)))
    return PlanRun(
        plan,
        steps[-1].after,
        tuple(steps),
        seed=None,
        runtime_seconds=sum(step.runtime_seconds for step in steps),
    )

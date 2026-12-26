from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from app.domain.models import Scenario
from app.domain.validation import scenario_problems

SCENARIO_DIR = Path(__file__).resolve().parent.parent / "data" / "scenarios"

_scenario_adapter = TypeAdapter(Scenario)


class InvalidScenarioError(ValueError):
    def __init__(self, source: str, problems: list[str]) -> None:
        self.problems = problems
        super().__init__(f"{source}: " + "; ".join(problems))


def load_scenario(path: Path) -> Scenario:
    try:
        scenario = _scenario_adapter.validate_json(path.read_bytes(), strict=True, extra="forbid")
    except ValidationError as error:
        problems = [
            f"{'.'.join(map(str, detail['loc'])) or 'document'}: {detail['msg']}"
            for detail in error.errors()
        ]
        raise InvalidScenarioError(path.name, problems) from error
    if problems := scenario_problems(scenario):
        raise InvalidScenarioError(path.name, problems)
    return scenario


def load_scenarios(directory: Path) -> dict[str, Scenario]:
    scenarios: dict[str, Scenario] = {}
    for path in sorted(directory.glob("*.json")):
        scenario = load_scenario(path)
        if scenario.id in scenarios:
            raise InvalidScenarioError(path.name, [f"duplicate scenario id: {scenario.id}"])
        scenarios[scenario.id] = scenario
    return scenarios

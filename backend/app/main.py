import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from app.domain.models import ObjectiveMode, Scenario
from app.planner import Algorithm, InvalidPlanError, PlanRun, run_planner
from app.routing.road_map import ROAD_MAP_PATH, load_road_map, prepare_costs
from app.scenarios import SCENARIO_DIR, load_scenarios

logger = logging.getLogger(__name__)


class Health(BaseModel):
    status: str


class ScenarioSummary(BaseModel):
    id: str
    name: str
    description: str
    is_demonstration_data: bool
    order_count: int
    vehicle_count: int


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    algorithm: Algorithm = Algorithm.NEAREST_FEASIBLE
    objective_mode: ObjectiveMode = ObjectiveMode.OPERATIONAL_DISTANCE


def create_app(scenario_dir: Path = SCENARIO_DIR, road_map_path: Path = ROAD_MAP_PATH) -> FastAPI:
    """Load every bundled scenario and its travel costs up front, so bad data stops startup."""
    scenarios = load_scenarios(scenario_dir)
    road_map = load_road_map(road_map_path)
    costs = {scenario.id: prepare_costs(scenario, road_map) for scenario in scenarios.values()}
    app = FastAPI(title="RouteWise", version="0.1.0")

    def find_scenario(scenario_id: str) -> Scenario:
        if scenario_id not in scenarios:
            raise HTTPException(404, f"Scenario '{scenario_id}' does not exist.")
        return scenarios[scenario_id]

    @app.exception_handler(InvalidPlanError)
    def report_invalid_plan(_: Request, error: InvalidPlanError) -> JSONResponse:
        logger.error("%s", error)
        detail = "The planner produced a plan that failed validation, so it was discarded."
        return JSONResponse({"detail": detail}, status_code=500)

    @app.get("/api/health")
    def health() -> Health:
        return Health(status="ok")

    @app.get("/api/scenarios")
    def list_scenarios() -> list[ScenarioSummary]:
        return [
            ScenarioSummary(
                id=scenario.id,
                name=scenario.name,
                description=scenario.description,
                is_demonstration_data=scenario.is_demonstration_data,
                order_count=len(scenario.orders),
                vehicle_count=len(scenario.vehicles),
            )
            for scenario in scenarios.values()
        ]

    @app.get("/api/scenarios/{scenario_id}")
    def get_scenario(scenario_id: str) -> Scenario:
        return find_scenario(scenario_id)

    @app.post("/api/plans")
    def create_plan(request: PlanRequest) -> PlanRun:
        scenario = find_scenario(request.scenario_id)
        return run_planner(scenario, costs[scenario.id], request.algorithm, request.objective_mode)

    return app


app = create_app()

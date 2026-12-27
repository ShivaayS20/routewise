import { useCallback, useEffect, useState } from "react";
import { Choice } from "../../components/Choice";
import { Metrics } from "../../components/Metrics";
import { RequestStatus } from "../../components/RequestStatus";
import { compareDemand, createPlan, getScenario } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { useRequest } from "../../lib/useRequest";
import type { Algorithm, DemandComparison, ObjectiveMode, PlanRun, Scenario } from "../../types";
import { DemandEffect } from "./DemandEffect";
import { type DemandSource, demandOptions, GOALS, METHODS } from "./options";
import { PlanResult } from "./PlanResult";
import { RouteMap } from "./RouteMap";

export function ScenarioWorkspace({ scenarioId }: { scenarioId: string }) {
  const loadScenario = useCallback(
    (signal: AbortSignal) => getScenario(scenarioId, signal),
    [scenarioId],
  );
  const { state, start } = useRequest(loadScenario);

  useEffect(start, [start]);

  if (state.status === "idle") return null;
  if (state.status !== "ready") {
    return <RequestStatus state={state} loadingText="Loading scenario…" onRetry={start} />;
  }
  return <Planner scenario={state.data} />;
}

/** `run` is the plan on screen. `comparison` is set when it was made for forecast demand. */
interface Result {
  run: PlanRun;
  comparison: DemandComparison | null;
}

function Planner({ scenario }: { scenario: Scenario }) {
  const [algorithm, setAlgorithm] = useState<Algorithm>("nearest_feasible");
  const [goal, setGoal] = useState<ObjectiveMode>("operational_distance");
  const [demand, setDemand] = useState<DemandSource>("planned");
  const { forecast } = scenario;
  const totalDemand =
    forecast && demand === "forecast"
      ? total(forecast.zones, "forecast")
      : total(scenario.orders, "demand");
  const runPlanner = useCallback(
    async (signal: AbortSignal): Promise<Result> => {
      const request = { scenario_id: scenario.id, algorithm, objective_mode: goal };
      if (demand === "planned") {
        return { run: await createPlan(request, signal), comparison: null };
      }
      const comparison = await compareDemand(request, signal);
      return { run: comparison.forecast, comparison };
    },
    [scenario.id, algorithm, goal, demand],
  );
  const { state, start } = useRequest(runPlanner);

  return (
    <>
      <section aria-labelledby="scenario-name">
        <div className="title-row">
          <h2 id="scenario-name">{scenario.name}</h2>
          {scenario.is_demonstration_data && <span className="badge">Demonstration data</span>}
        </div>
        <p>{scenario.description}</p>
        <Metrics
          label="Scenario summary"
          items={[
            { name: "Orders", value: String(scenario.orders.length) },
            { name: "Vehicles", value: String(scenario.vehicles.length) },
            { name: "Total demand", value: formatNumber(totalDemand) },
            { name: "Fleet capacity", value: formatNumber(total(scenario.vehicles, "capacity")) },
          ]}
        />
        {scenario.coordinate_system === "geographic" && <RoadDataNote />}
        <div className="choices">
          <Choice label="Method" options={METHODS} value={algorithm} onChange={setAlgorithm} />
          <Choice label="Goal" options={GOALS} value={goal} onChange={setGoal} />
          {forecast && (
            <Choice
              label="Demand"
              options={demandOptions(forecast)}
              value={demand}
              onChange={setDemand}
            />
          )}
        </div>
        <button
          type="button"
          className="primary"
          onClick={start}
          disabled={state.status === "loading"}
        >
          Run planning
        </button>
      </section>
      {(state.status === "loading" || state.status === "error") && (
        <RequestStatus state={state} loadingText="Planning routes…" onRetry={start} />
      )}
      {scenario.coordinate_system === "geographic" && (
        <RouteMap scenario={scenario} run={state.status === "ready" ? state.data.run : null} />
      )}
      {state.status === "ready" && (
        <>
          {forecast && state.data.comparison && (
            <DemandEffect
              scenario={scenario}
              forecast={forecast}
              comparison={state.data.comparison}
            />
          )}
          <PlanResult scenario={scenario} run={state.data.run} />
        </>
      )}
    </>
  );
}

function RoadDataNote() {
  return (
    <p className="hint road-note">
      Distances follow real roads from map data{" "}
      <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>. Travel
      times are estimates from typical road speeds, not live traffic.
    </p>
  );
}

function total<K extends string>(items: Record<K, number>[], field: K): number {
  return items.reduce((sum, item) => sum + item[field], 0);
}

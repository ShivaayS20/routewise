import { useCallback, useEffect, useState } from "react";
import { Choice } from "../../components/Choice";
import { Metrics } from "../../components/Metrics";
import { RequestStatus } from "../../components/RequestStatus";
import { comparePlans, type FinishedPlan, getScenario, runPlan } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { useRequest } from "../../lib/useRequest";
import type { Algorithm, ObjectiveMode, Scenario } from "../../types";
import { type DemandComparison, DemandEffect } from "./DemandEffect";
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

/** The plan on screen. `comparison` is set when it was made for forecast demand. */
interface Result extends FinishedPlan {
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
    async (signal: AbortSignal, onProgress: (progress: number) => void): Promise<Result> => {
      const request = { scenario_id: scenario.id, algorithm, objective_mode: goal };
      if (demand === "planned") {
        const plan = await runPlan({ ...request, demand }, signal, onProgress);
        return { ...plan, comparison: null };
      }
      const planned = await runPlan({ ...request, demand: "planned" }, signal, (progress) => {
        onProgress(progress / 2);
      });
      const expected = await runPlan({ ...request, demand }, signal, (progress) => {
        onProgress(0.5 + progress / 2);
      });
      const { overloaded_vehicles } = await comparePlans(planned.id, expected.id, signal);
      return {
        ...expected,
        comparison: {
          planned: planned.run,
          forecast: expected.run,
          overloaded: overloaded_vehicles,
        },
      };
    },
    [scenario.id, algorithm, goal, demand],
  );
  const { state, start, cancel } = useRequest(runPlanner);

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
      {state.status === "loading" && (
        <div className="progress">
          {/* Without a value the bar shows that work goes on, but not how much is left. */}
          <progress aria-label="Planning progress" value={state.progress || undefined} />
          <button type="button" onClick={cancel}>
            Cancel
          </button>
        </div>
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
          <PlanResult scenario={scenario} plan={state.data} />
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

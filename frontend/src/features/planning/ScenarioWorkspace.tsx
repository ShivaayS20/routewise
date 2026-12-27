import { useCallback, useEffect, useState } from "react";
import { Choice } from "../../components/Choice";
import { Metrics } from "../../components/Metrics";
import { RequestStatus } from "../../components/RequestStatus";
import { createPlan, getScenario } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { useRequest } from "../../lib/useRequest";
import type { Algorithm, ObjectiveMode, Scenario } from "../../types";
import { GOALS, METHODS } from "./options";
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

function Planner({ scenario }: { scenario: Scenario }) {
  const [algorithm, setAlgorithm] = useState<Algorithm>("nearest_feasible");
  const [goal, setGoal] = useState<ObjectiveMode>("operational_distance");
  const runPlanner = useCallback(
    (signal: AbortSignal) =>
      createPlan(
        {
          scenario_id: scenario.id,
          algorithm,
          objective_mode: goal,
        },
        signal,
      ),
    [scenario.id, algorithm, goal],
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
            { name: "Total demand", value: formatNumber(total(scenario.orders, "demand")) },
            { name: "Fleet capacity", value: formatNumber(total(scenario.vehicles, "capacity")) },
          ]}
        />
        {scenario.coordinate_system === "geographic" && <RoadDataNote />}
        <div className="choices">
          <Choice label="Method" options={METHODS} value={algorithm} onChange={setAlgorithm} />
          <Choice label="Goal" options={GOALS} value={goal} onChange={setGoal} />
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
        <RouteMap scenario={scenario} run={state.status === "ready" ? state.data : null} />
      )}
      {state.status === "ready" && <PlanResult scenario={scenario} run={state.data} />}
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

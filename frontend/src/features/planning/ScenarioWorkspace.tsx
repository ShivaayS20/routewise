import { useCallback, useEffect, useMemo, useState } from "react";
import { Choice } from "../../components/Choice";
import { Metrics } from "../../components/Metrics";
import { RequestStatus } from "../../components/RequestStatus";
import { comparePlans, getScenario, runPlan } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { useRequest } from "../../lib/useRequest";
import type { Algorithm, DemandForecast, ObjectiveMode, Scenario } from "../../types";
import { type DemandComparison, DemandEffect } from "./DemandEffect";
import { FleetChoice } from "./FleetChoice";
import { type DemandSource, demandOptions, GOALS, METHODS, type PlannedResult } from "./options";
import { OrderDetail } from "./OrderDetail";
import { PlanSummary } from "./PlanSummary";
import { RouteMap } from "./RouteMap";
import { Routes } from "./Routes";
import { NOTHING } from "./selection";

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

/** `comparison` is set when the plan was made for forecast demand. */
interface Result extends PlannedResult {
  comparison: DemandComparison | null;
}

const DEFAULT_METHOD: Algorithm = "nearest_feasible";
const DEFAULT_GOAL: ObjectiveMode = "operational_distance";
const NONE: ReadonlySet<string> = new Set();

function toggled(ids: ReadonlySet<string>, id: string): ReadonlySet<string> {
  const next = new Set(ids);
  if (!next.delete(id)) next.add(id);
  return next;
}

function withForecast(scenario: Scenario, forecast: DemandForecast): Scenario {
  const orders = scenario.orders.map((order) => ({
    ...order,
    demand: forecast.order_demand[order.id] ?? order.demand,
  }));
  return { ...scenario, orders };
}

function Planner({ scenario }: { scenario: Scenario }) {
  const [algorithm, setAlgorithm] = useState(DEFAULT_METHOD);
  const [goal, setGoal] = useState(DEFAULT_GOAL);
  const [demand, setDemand] = useState<DemandSource>("planned");
  const [excluded, setExcluded] = useState(NONE);
  const [selection, setSelection] = useState(NOTHING);
  const [hidden, setHidden] = useState(NONE);
  const { forecast } = scenario;
  const chosen = useMemo(
    () => (forecast && demand === "forecast" ? withForecast(scenario, forecast) : scenario),
    [scenario, forecast, demand],
  );

  const runPlanner = useCallback(
    async (signal: AbortSignal, onProgress: (progress: number) => void): Promise<Result> => {
      const fleet = scenario.vehicles.map(({ id }) => id).filter((id) => !excluded.has(id));
      const request = {
        scenario_id: scenario.id,
        algorithm,
        objective_mode: goal,
        vehicle_ids: fleet,
      };
      const planned = { scenario: chosen, fleetSize: fleet.length };
      if (demand === "planned") {
        const plan = await runPlan({ ...request, demand }, signal, onProgress);
        return { ...plan, ...planned, comparison: null };
      }
      const before = await runPlan({ ...request, demand: "planned" }, signal, (progress) => {
        onProgress(progress / 2);
      });
      const expected = await runPlan({ ...request, demand }, signal, (progress) => {
        onProgress(0.5 + progress / 2);
      });
      const { overloaded_vehicles } = await comparePlans(before.id, expected.id, signal);
      return {
        ...expected,
        ...planned,
        comparison: {
          planned: before.run,
          forecast: expected.run,
          overloaded: overloaded_vehicles,
        },
      };
    },
    [scenario, chosen, algorithm, goal, demand, excluded],
  );
  const { state, start, cancel } = useRequest(runPlanner);
  const result = state.status === "ready" ? state.data : null;
  // The plan on screen keeps its own demand when the choices change.
  const shown = result?.scenario ?? chosen;
  const available = scenario.vehicles.filter(({ id }) => !excluded.has(id));
  const onMap = scenario.coordinate_system === "geographic";

  const clearView = () => {
    setSelection(NOTHING);
    setHidden(NONE);
  };
  const run = () => {
    clearView();
    start();
  };
  const reset = () => {
    cancel();
    clearView();
    setAlgorithm(DEFAULT_METHOD);
    setGoal(DEFAULT_GOAL);
    setDemand("planned");
    setExcluded(NONE);
  };

  return (
    <div className="workspace">
      <section className="setup" aria-labelledby="scenario-name">
        <h2 id="scenario-name">{scenario.name}</h2>
        {scenario.is_demonstration_data && <span className="badge">Demonstration data</span>}
        <p>{scenario.description}</p>
        <Metrics
          label="Scenario summary"
          items={[
            { name: "Orders", value: String(scenario.orders.length) },
            { name: "Vehicles", value: String(available.length) },
            { name: "Total demand", value: formatNumber(total(chosen.orders, "demand")) },
            { name: "Fleet capacity", value: formatNumber(total(available, "capacity")) },
          ]}
        />
        <div className="actions">
          <button
            type="button"
            className="primary"
            onClick={run}
            disabled={state.status === "loading" || available.length === 0}
          >
            Run planning
          </button>
          <button type="button" onClick={reset}>
            Reset
          </button>
        </div>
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
        <FleetChoice
          vehicles={scenario.vehicles}
          excluded={excluded}
          onToggle={(id) => {
            setExcluded(toggled(excluded, id));
          }}
        />
        {onMap && <RoadDataNote />}
      </section>
      <div className="results">
        {state.status === "idle" && (
          <section aria-labelledby="plan-heading">
            <h2 id="plan-heading">No plan yet</h2>
            <p>
              Press <strong>Run planning</strong> to give each order to a vehicle and put the stops
              in order.
            </p>
          </section>
        )}
        {(state.status === "loading" || state.status === "error") && (
          <RequestStatus state={state} loadingText="Planning routes…" onRetry={run} />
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
        {result && <PlanSummary result={result} onSelect={setSelection} />}
        {onMap && (
          <RouteMap
            scenario={shown}
            run={result?.run ?? null}
            selection={selection}
            onSelect={setSelection}
            hidden={hidden}
          />
        )}
        {selection.orderId !== null && (
          <OrderDetail
            scenario={shown}
            run={result?.run ?? null}
            orderId={selection.orderId}
            onClose={() => {
              setSelection({ ...selection, orderId: null });
            }}
          />
        )}
        {result && (
          <Routes
            scenario={shown}
            run={result.run}
            selection={selection}
            onSelect={setSelection}
            hidden={hidden}
            onToggle={(id) => {
              setHidden(toggled(hidden, id));
            }}
          />
        )}
        {forecast && result?.comparison && (
          <DemandEffect scenario={scenario} forecast={forecast} comparison={result.comparison} />
        )}
      </div>
    </div>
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

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Choice } from "../../components/Choice";
import { Metrics } from "../../components/Metrics";
import { RequestStatus } from "../../components/RequestStatus";
import { comparePlans, getScenario, runPlan } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { useRequest } from "../../lib/useRequest";
import type { DemandForecast, ObjectiveMode, Scenario } from "../../types";
import { type DemandComparison, DemandEffect } from "./DemandEffect";
import { FleetChoice } from "./FleetChoice";
import {
  BASELINE,
  DEFAULT_SEARCH,
  type DemandSource,
  demandOptions,
  GOALS,
  isValidSearch,
  METHODS,
  type PlannedResult,
} from "./options";
import { OrderDetail } from "./OrderDetail";
import { PlanComparison } from "./PlanComparison";
import { PlanSummary } from "./PlanSummary";
import { RouteMap } from "./RouteMap";
import { Routes } from "./Routes";
import { SearchSettings } from "./SearchSettings";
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

const MOST_EARLIER_PLANS = 10;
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
  const [algorithm, setAlgorithm] = useState(BASELINE);
  const [goal, setGoal] = useState(DEFAULT_GOAL);
  const [demand, setDemand] = useState<DemandSource>("planned");
  const [excluded, setExcluded] = useState(NONE);
  const [search, setSearch] = useState(DEFAULT_SEARCH);
  const [finished, setFinished] = useState<Result[]>([]);
  const results = useRef<HTMLDivElement>(null);
  const runButton = useRef<HTMLButtonElement>(null);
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
        demand,
        search,
      };
      const planned = { request, scenario: chosen, fleetSize: fleet.length };
      const finish = (result: Result) => {
        setFinished((known) => [...known, result].slice(-MOST_EARLIER_PLANS));
        return result;
      };
      if (demand === "planned") {
        const plan = await runPlan(request, signal, onProgress);
        return finish({ ...plan, ...planned, comparison: null });
      }
      const before = await runPlan({ ...request, demand: "planned" }, signal, (progress) => {
        onProgress(progress / 2);
      });
      const expected = await runPlan(request, signal, (progress) => {
        onProgress(0.5 + progress / 2);
      });
      const { overloaded_vehicles } = await comparePlans(before.id, expected.id, signal);
      return finish({
        ...expected,
        ...planned,
        comparison: {
          planned: before.run,
          forecast: expected.run,
          overloaded: overloaded_vehicles,
        },
      });
    },
    [scenario, chosen, algorithm, goal, demand, excluded, search],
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
    if (state.status === "loading") return;
    clearView();
    start();
    // On a narrow screen the results are below the choices, so bring them into view.
    const area = results.current;
    if (area && area.getBoundingClientRect().top > window.innerHeight / 2) area.scrollIntoView();
  };
  const reset = () => {
    cancel();
    clearView();
    setAlgorithm(BASELINE);
    setGoal(DEFAULT_GOAL);
    setDemand("planned");
    setExcluded(NONE);
    setSearch(DEFAULT_SEARCH);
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
            ref={runButton}
            onClick={run}
            // Not disabled while planning, because that would take the keyboard focus away.
            aria-disabled={state.status === "loading"}
            disabled={available.length === 0 || !isValidSearch(search)}
          >
            Run planning
          </button>
          <button type="button" onClick={reset}>
            Reset
          </button>
        </div>
        <Choice label="Method" options={METHODS} value={algorithm} onChange={setAlgorithm} />
        {algorithm === "adaptive_search" && <SearchSettings value={search} onChange={setSearch} />}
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
      <div className="results" ref={results} tabIndex={-1}>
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
            <button
              type="button"
              onClick={() => {
                cancel();
                runButton.current?.focus();
              }}
            >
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
              results.current?.focus({ preventScroll: true });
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
        {result && (
          <PlanComparison
            key={result.id}
            current={result}
            earlier={finished.filter(({ id }) => id !== result.id)}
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

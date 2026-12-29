import { useEffect, useState } from "react";
import { RequestStatus } from "../components/RequestStatus";
import { BenchmarkPanel } from "../features/benchmarks/BenchmarkPanel";
import { ScenarioWorkspace } from "../features/planning/ScenarioWorkspace";
import { listScenarios } from "../lib/api";
import { useRequest } from "../lib/useRequest";

export function App() {
  const { state, start } = useRequest(listScenarios);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(start, [start]);

  const scenarios = state.status === "ready" ? state.data : [];
  const scenarioId = selectedId ?? scenarios[0]?.id;

  return (
    <>
      <header>
        <h1>RouteWise</h1>
        <p>Plan delivery routes that respect vehicle capacity and customer time windows.</p>
      </header>
      <main>
        {(state.status === "loading" || state.status === "error") && (
          <RequestStatus state={state} loadingText="Loading scenarios…" onRetry={start} />
        )}
        {state.status === "ready" && !scenarioId && <p>No scenarios are available.</p>}
        {scenarioId && (
          <>
            <label className="scenario-picker">
              Scenario
              <select
                value={scenarioId}
                onChange={(event) => {
                  setSelectedId(event.target.value);
                }}
              >
                {scenarios.map(({ id, name }) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <ScenarioWorkspace key={scenarioId} scenarioId={scenarioId} />
            <BenchmarkPanel />
          </>
        )}
      </main>
    </>
  );
}

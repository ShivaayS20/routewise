import { type SyntheticEvent } from "react";
import { DataTable } from "../../components/DataTable";
import { RequestStatus } from "../../components/RequestStatus";
import { getBenchmarks } from "../../lib/api";
import { formatNumber, formatRuntime } from "../../lib/format";
import { useRequest } from "../../lib/useRequest";
import type { BenchmarkSummary } from "../../types";

/** Loads the saved benchmark results when it is first opened. */
export function BenchmarkPanel() {
  const { state, start } = useRequest(getBenchmarks);
  const onToggle = (event: SyntheticEvent<HTMLDetailsElement>) => {
    if (event.currentTarget.open && state.status === "idle") start();
  };
  return (
    <section>
      <details onToggle={onToggle}>
        <summary>
          <h2>Benchmark results</h2>
        </summary>
        {(state.status === "loading" || state.status === "error") && (
          <RequestStatus state={state} loadingText="Loading results…" onRetry={start} />
        )}
        {state.status === "ready" && <Results results={state.data} />}
      </details>
    </section>
  );
}

const OUTCOMES = { better: "Better", equal: "Equal", worse: "Worse" } as const;

function Results({ results: { description, methods, instances } }: { results: BenchmarkSummary }) {
  const count = (outcome: keyof typeof OUTCOMES) =>
    instances.filter((item) => item.outcome === outcome).length;
  const reference = methods.at(-1)?.method ?? "the reference";
  const plan = (vehicles: number, distance: number) => `${vehicles} / ${distance.toFixed(2)}`;
  return (
    <>
      <p>
        Solomon&apos;s instances are public test problems for deliveries with time windows. Shown
        here: {description}
      </p>
      <p>
        Against {reference}, RouteWise&apos;s adaptive search is better on {count("better")}, equal
        on {count("equal")} and worse on {count("worse")} of {instances.length}.
      </p>
      <DataTable
        caption="Totals for every method"
        headings={["Method", "Fully served", "Vehicles", "Distance", "Average time"]}
        rows={methods.map((item) => [
          item.method,
          `${item.fully_served_instances} of ${item.instances}`,
          String(item.vehicles),
          formatNumber(item.distance),
          formatRuntime(item.average_seconds),
        ])}
      />
      <DataTable
        caption="Vehicles / distance for each instance"
        headings={["Instance", "Adaptive search", "Time", reference, "Best known", "Result"]}
        rows={instances.map((item) => [
          item.instance,
          plan(item.vehicles, item.distance),
          formatRuntime(item.seconds),
          plan(item.reference_vehicles, item.reference_distance),
          plan(item.best_vehicles, item.best_distance),
          OUTCOMES[item.outcome],
        ])}
      />
      <p className="hint">
        These results were saved earlier, not made just now. The adaptive search ran once with its
        default settings, and OR-Tools once with its time limit, one at a time on the same computer.
        &quot;Best known&quot; is the best published result. This is a part of the benchmark and one
        OR-Tools setup, so it does not show which solver is better in general.
      </p>
    </>
  );
}

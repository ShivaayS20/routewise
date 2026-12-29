import { DataTable } from "../../components/DataTable";
import {
  formatDate,
  formatDistance,
  formatDuration,
  formatNumber,
  formatPercent,
} from "../../lib/format";
import type { DemandForecast, PlanRun, Scenario } from "../../types";

/** `overloaded` lists vehicles whose planned route could not carry the forecast demand. */
export interface DemandComparison {
  planned: PlanRun;
  forecast: PlanRun;
  overloaded: string[];
}

interface Props {
  scenario: Scenario;
  forecast: DemandForecast;
  comparison: DemandComparison;
}

export function DemandEffect({ scenario, forecast, comparison }: Props) {
  const { planned, forecast: expected, overloaded } = comparison;
  const measures: { name: string; show: (run: PlanRun) => string }[] = [
    { name: "Orders served", show: ({ objective }) => String(objective.served_orders) },
    { name: "Demand served", show: ({ load }) => formatNumber(load.served_demand) },
    { name: "Unserved demand", show: ({ load }) => formatNumber(load.unserved_demand) },
    { name: "Vehicles used", show: ({ objective }) => String(objective.vehicles_used) },
    { name: "Vehicle space used", show: ({ load }) => formatPercent(load.utilisation) },
    {
      name: "Total distance",
      show: ({ objective }) => formatDistance(objective.distance, scenario.coordinate_system),
    },
    { name: "Total route time", show: ({ objective }) => formatDuration(objective.duration) },
  ];
  return (
    <section aria-labelledby="demand-heading">
      <h2 id="demand-heading">Effect of the forecast</h2>
      <p>
        {overloaded.length > 0
          ? `If demand on ${formatDate(forecast.day)} matches the forecast, ` +
            `${overloaded.length} of the ${planned.plan.routes.length} routes made for the ` +
            `planned orders would be too full (${overloaded.join(", ")}).`
          : "The routes made for the planned orders could also carry the forecast demand."}
      </p>
      <DataTable
        caption="Plans made for each demand"
        headings={["Measure", "Planned orders", "Forecast"]}
        rows={measures.map(({ name, show }) => [name, show(planned), show(expected)])}
      />
      <p className="hint">
        The amounts to deliver differ, so a longer or shorter distance does not make either plan
        better.
      </p>
      <DataTable
        caption="Demand by area"
        headings={["Area around the depot", "Planned orders", "Forecast"]}
        rows={forecast.zones.map((area) => [
          ZONE_LABELS[area.zone],
          formatNumber(area.planned),
          formatNumber(area.forecast),
        ])}
      />
    </section>
  );
}

const ZONE_LABELS: Record<DemandForecast["zones"][number]["zone"], string> = {
  north_west: "North-west",
  north_east: "North-east",
  south_west: "South-west",
  south_east: "South-east",
};

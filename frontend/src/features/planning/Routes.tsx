import { Metrics } from "../../components/Metrics";
import {
  formatDistance,
  formatDuration,
  formatNumber,
  formatPercent,
  formatTime,
} from "../../lib/format";
import type { PlanRun, Route, RouteSummary, Scenario } from "../../types";
import { vehicleColour } from "./options";
import { NOTHING, type Select, type Selection } from "./selection";

interface Props {
  scenario: Scenario;
  run: PlanRun;
  selection: Selection;
  onSelect: Select;
  hidden: ReadonlySet<string>;
  onToggle: (vehicleId: string) => void;
}

/** Lists the planned vehicles, and shows the chosen one's stops. */
export function Routes({ scenario, run, selection, onSelect, hidden, onToggle }: Props) {
  const { routes } = run.plan;
  if (routes.length === 0) return null;
  const chosen = routes.findIndex(({ vehicle_id }) => vehicle_id === selection.vehicleId);
  const route = routes[chosen];
  const summary = run.route_summaries[chosen];
  const onMap = scenario.coordinate_system === "geographic";
  return (
    <section aria-labelledby="routes-heading">
      <h2 id="routes-heading">Vehicles and routes</h2>
      <table aria-label="Vehicles">
        <thead>
          <tr>
            <th scope="col">Vehicle</th>
            <th scope="col">Stops</th>
            <th scope="col">Load</th>
            <th scope="col">Distance</th>
            <th scope="col">Route time</th>
            {onMap && <th scope="col">On map</th>}
          </tr>
        </thead>
        <tbody>
          {run.route_summaries.map((item, index) => {
            const id = item.vehicle_id;
            const selected = index === chosen;
            return (
              <tr key={id} className={selected ? "selected" : undefined}>
                <th scope="row">
                  <button
                    type="button"
                    className="vehicle"
                    aria-pressed={selected}
                    onClick={() => {
                      onSelect(selected ? NOTHING : { vehicleId: id, orderId: null });
                    }}
                  >
                    <span
                      className="legend-line"
                      style={{ background: vehicleColour(scenario, id) }}
                    />
                    {id}
                  </button>
                </th>
                <td>{routes[index]?.stops.length}</td>
                <td>
                  {formatNumber(item.load)} ({formatPercent(item.utilisation)} full)
                </td>
                <td>{formatDistance(routes[index]?.distance ?? 0, scenario.coordinate_system)}</td>
                <td>{formatDuration(item.duration)}</td>
                {onMap && (
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Show ${id} on the map`}
                      checked={!hidden.has(id)}
                      onChange={() => {
                        onToggle(id);
                      }}
                    />
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
      {route && summary ? (
        <RouteDetail
          scenario={scenario}
          route={route}
          summary={summary}
          orderId={selection.orderId}
          onSelect={onSelect}
        />
      ) : (
        <p className="hint">Choose a vehicle to see its stops, times and load.</p>
      )}
    </section>
  );
}

interface DetailProps {
  scenario: Scenario;
  route: Route;
  summary: RouteSummary;
  orderId: string | null;
  onSelect: Select;
}

function RouteDetail({ scenario, route, summary, orderId, onSelect }: DetailProps) {
  const time = (minutes: number) => formatTime(minutes, scenario.starts_at);
  const vehicle = scenario.vehicles.find(({ id }) => id === route.vehicle_id);
  const demand = new Map(scenario.orders.map((order) => [order.id, order.demand]));
  return (
    <div className="route-detail">
      <h3>Vehicle {route.vehicle_id}</h3>
      <Metrics
        label="Route summary"
        items={[
          { name: "Leaves the depot", value: time(route.depot_departure) },
          { name: "Returns", value: time(route.depot_return) },
          ...(vehicle ? [{ name: "Shift ends", value: time(vehicle.shift_end) }] : []),
          { name: "Waiting", value: formatDuration(summary.waiting) },
          {
            name: "Load",
            value:
              formatNumber(summary.load) + (vehicle ? ` of ${formatNumber(vehicle.capacity)}` : ""),
          },
        ]}
      />
      <p className="checked">Checked: within capacity, time windows and shift.</p>
      <table aria-label={`Stops of vehicle ${route.vehicle_id}`}>
        <thead>
          <tr>
            <th scope="col">Stop</th>
            <th scope="col">Order</th>
            <th scope="col">Arrives</th>
            <th scope="col">Service starts</th>
            <th scope="col">Leaves</th>
            <th scope="col">Demand</th>
            <th scope="col">Load used</th>
          </tr>
        </thead>
        <tbody>
          {route.stops.map((stop, index) => (
            <tr key={stop.order_id} className={stop.order_id === orderId ? "selected" : undefined}>
              <td>{index + 1}</td>
              <td>
                <button
                  type="button"
                  className="link"
                  onClick={() => {
                    onSelect({ vehicleId: route.vehicle_id, orderId: stop.order_id });
                  }}
                >
                  {stop.order_id}
                </button>
              </td>
              <td>{time(stop.arrival)}</td>
              <td>{time(stop.service_start)}</td>
              <td>{time(stop.departure)}</td>
              <td>{formatNumber(demand.get(stop.order_id) ?? 0)}</td>
              <td>{formatNumber(stop.cumulative_load)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

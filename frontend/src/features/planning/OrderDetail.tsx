import { Metrics } from "../../components/Metrics";
import { formatDuration, formatNumber, formatTime } from "../../lib/format";
import type { PlanRun, Scenario, UnservedDetail, UnservedReason } from "../../types";
import { REASON_LABELS } from "./options";

interface Props {
  scenario: Scenario;
  run: PlanRun | null;
  orderId: string;
  onClose: () => void;
}

/** Shows what one order needs and, once planned, when and how it is delivered. */
export function OrderDetail({ scenario, run, orderId, onClose }: Props) {
  const order = scenario.orders.find(({ id }) => id === orderId);
  if (!order) return null;
  const time = (minutes: number) => formatTime(minutes, scenario.starts_at);
  const route = run?.plan.routes.find(({ stops }) =>
    stops.some(({ order_id }) => order_id === orderId),
  );
  const position = route?.stops.findIndex(({ order_id }) => order_id === orderId) ?? -1;
  const stop = route?.stops[position];
  const unserved = run?.plan.unserved.find(({ order_id }) => order_id === orderId);

  const detail = run?.unserved_details.find(({ order_id }) => order_id === orderId);
  const explain = (reason: UnservedReason, limits: UnservedDetail): string => {
    switch (reason) {
      case "capacity":
        return (
          `It needs ${formatNumber(order.demand)}, and the largest vehicle carries ` +
          `${formatNumber(limits.largest_capacity)}.`
        );
      case "time_window":
        return limits.earliest_arrival === null
          ? ""
          : `The earliest arrival is ${time(limits.earliest_arrival)}, and service must start by ` +
              `${time(order.window_end)}.`;
      case "shift":
        return limits.earliest_return === null
          ? ""
          : `The earliest return is ${time(limits.earliest_return)}, and the last shift ends at ` +
              `${time(limits.latest_shift_end)}.`;
      case "no_feasible_insertion":
        return "An empty vehicle could deliver it, but none could add it to its planned route.";
      default:
        return "";
    }
  };

  const needs = [
    { name: "Demand", value: formatNumber(order.demand) },
    {
      name: "Service may start",
      value: `${time(order.window_start)} to ${time(order.window_end)}`,
    },
    { name: "Service takes", value: formatDuration(order.service_duration) },
  ];
  return (
    <section aria-labelledby="order-heading" aria-live="polite">
      <div className="title-row">
        <h2 id="order-heading">Order {orderId}</h2>
        <button type="button" onClick={onClose}>
          Close order
        </button>
      </div>
      <Metrics label="Order needs" items={needs} />
      {route && stop && (
        <>
          <p>
            Vehicle {route.vehicle_id}, stop {position + 1} of {route.stops.length}
          </p>
          <Metrics
            label="Planned delivery"
            items={[
              { name: "Arrives", value: time(stop.arrival) },
              { name: "Service starts", value: time(stop.service_start) },
              { name: "Leaves", value: time(stop.departure) },
              { name: "Load used so far", value: formatNumber(stop.cumulative_load) },
            ]}
          />
        </>
      )}
      {unserved && (
        <p className="warning">
          Not served: {REASON_LABELS[unserved.reason]}. {detail && explain(unserved.reason, detail)}
        </p>
      )}
      {!run && <p className="hint">Run planning to see which vehicle delivers it.</p>}
    </section>
  );
}

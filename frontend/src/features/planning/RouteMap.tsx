import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useCallback, useEffect, useRef } from "react";
import { RequestStatus } from "../../components/RequestStatus";
import { getRoadMap } from "../../lib/api";
import { useRequest } from "../../lib/useRequest";
import type { PlanRun, RoadMap, Scenario } from "../../types";
import { vehicleColour } from "./options";
import type { Select, Selection } from "./selection";

const STREET_WIDTHS: Record<string, number> = { primary: 4, secondary: 3.5, tertiary: 2.5 };
const OTHER_STREET_WIDTH = 1.2;

/** The API gives longitude first, and Leaflet wants latitude first. */
type Point = [number, number];
const toLatLng = ([longitude, latitude]: Point): L.LatLngTuple => [latitude, longitude];

interface Props {
  scenario: Scenario;
  run: PlanRun | null;
  selection: Selection;
  onSelect: Select;
  hidden: ReadonlySet<string>;
}

export function RouteMap(props: Props) {
  const { scenario, run } = props;
  const load = useCallback((signal: AbortSignal) => getRoadMap(signal), []);
  const { state, start } = useRequest(load);
  useEffect(start, [start]);

  const routes = run?.plan.routes ?? [];
  return (
    <section aria-labelledby="map-heading">
      {state.status !== "ready" && <h2 id="map-heading">Map</h2>}
      {(state.status === "loading" || state.status === "error") && (
        <RequestStatus state={state} loadingText="Loading map…" onRetry={start} />
      )}
      {state.status === "ready" && (
        <>
          <StreetMap {...props} roadMap={state.data} />
          <ul className="legend" aria-label="Map legend">
            <li>
              <span className="map-depot">D</span> Depot
            </li>
            {routes.map(({ vehicle_id }) => (
              <li key={vehicle_id}>
                <span
                  className="legend-line"
                  style={{ background: vehicleColour(scenario, vehicle_id) }}
                />{" "}
                {vehicle_id}
              </li>
            ))}
            {!run && (
              <li>
                <span className="map-order" /> Order, not planned yet
              </li>
            )}
            {run && run.plan.unserved.length > 0 && (
              <li>
                <span className="map-unserved">!</span> Unserved order
              </li>
            )}
          </ul>
        </>
      )}
    </section>
  );
}

function StreetMap({
  roadMap,
  scenario,
  run,
  selection,
  onSelect,
  hidden,
}: Props & { roadMap: RoadMap }) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map>(null);
  const overlay = useRef<L.LayerGroup>(null);

  useEffect(() => {
    if (!container.current) return;
    const [west, south, east, north] = roadMap.bounding_box;
    const area = L.latLngBounds([south, west], [north, east]);
    const created = L.map(container.current, {
      minZoom: 12,
      maxZoom: 18,
      zoomSnap: 0.25,
      maxBounds: area.pad(0.2),
    }).fitBounds(area);
    map.current = created;
    created.attributionControl
      .setPrefix('<a href="https://leafletjs.com">Leaflet</a>')
      .addAttribution(`<a href="${roadMap.licence_url}">${roadMap.attribution}</a>`);

    // One shape for each kind of street keeps thousands of streets quick to draw.
    const lines = new Map<string, L.LatLngTuple[][]>();
    for (const { kind, line } of roadMap.streets) {
      lines.set(kind, [...(lines.get(kind) ?? []), line.map(toLatLng)]);
    }
    for (const [kind, shapes] of lines) {
      L.polyline(shapes, {
        className: "map-street",
        weight: STREET_WIDTHS[kind] ?? OTHER_STREET_WIDTH,
        interactive: false,
      }).addTo(created);
    }
    overlay.current = L.layerGroup().addTo(created);
    return () => {
      created.remove();
    };
  }, [roadMap]);

  useEffect(() => {
    if (!overlay.current) return;
    overlay.current.clearLayers();
    drawPlan(overlay.current, { scenario, run, selection, onSelect, hidden });
  }, [roadMap, scenario, run, selection, onSelect, hidden]);

  const fitToRoutes = () => {
    const paths = run?.route_paths ?? [];
    const chosen = paths.filter(({ vehicle_id }) => vehicle_id === selection.vehicleId);
    const visible = paths.filter(({ vehicle_id }) => !hidden.has(vehicle_id));
    const points = (chosen.length > 0 ? chosen : visible).flatMap(({ legs }) => legs.flat());
    if (points.length > 0) map.current?.fitBounds(L.latLngBounds(points.map(toLatLng)).pad(0.05));
  };

  return (
    <>
      <div className="title-row">
        <h2 id="map-heading">Map</h2>
        {run?.route_paths && run.route_paths.length > 0 && (
          <button type="button" onClick={fitToRoutes}>
            {selection.vehicleId ? `Fit to ${selection.vehicleId}` : "Fit to routes"}
          </button>
        )}
      </div>
      <div ref={container} className="map" role="region" aria-label="Street map with routes" />
    </>
  );
}

const FADED = 0.2;

function drawPlan(layer: L.LayerGroup, { scenario, run, selection, onSelect, hidden }: Props) {
  // The chosen vehicle is always drawn, even when it was hidden before.
  const isHidden = (id: string) => hidden.has(id) && id !== selection.vehicleId;
  const fade = (id: string) =>
    selection.vehicleId === null || id === selection.vehicleId ? 1 : FADED;
  const orders = new Map(scenario.orders.map((order) => [order.id, toPosition(order)]));
  const unplanned = new Set(orders.keys());

  for (const { vehicle_id, legs } of run?.route_paths ?? []) {
    if (isHidden(vehicle_id)) continue;
    const color = vehicleColour(scenario, vehicle_id);
    const opacity = fade(vehicle_id);
    const line = legs.map((leg) => leg.map(toLatLng));
    L.polyline(line, { color: "#fff", weight: 7, opacity, interactive: false }).addTo(layer);
    L.polyline(line, { className: "map-route", color, weight: 4, opacity })
      .bindTooltip(`Vehicle ${vehicle_id}`, { sticky: true })
      .on("click", () => {
        onSelect({ vehicleId: vehicle_id, orderId: null });
      })
      .addTo(layer);
  }
  run?.plan.routes.forEach((route, index) => {
    const color = vehicleColour(scenario, route.vehicle_id);
    route.stops.forEach(({ order_id }, stop) => {
      const position = orders.get(order_id);
      if (!position) return;
      unplanned.delete(order_id);
      if (isHidden(route.vehicle_id)) return;
      // Routes run between junctions, so a thin line joins each stop to where the vehicle turns up.
      const junction = run.route_paths?.[index]?.legs[stop]?.at(-1);
      if (junction) {
        L.polyline([position, toLatLng(junction)], {
          className: "map-link",
          color,
          weight: 2,
          opacity: fade(route.vehicle_id),
          dashArray: "3 3",
          interactive: false,
        }).addTo(layer);
      }
      const label = `Vehicle ${route.vehicle_id}, stop ${stop + 1}: ${order_id}`;
      const face = order_id === selection.orderId ? "map-stop map-selected" : "map-stop";
      marker(position, face, label, String(stop + 1), color)
        .setOpacity(fade(route.vehicle_id))
        .on("click", () => {
          onSelect({ vehicleId: route.vehicle_id, orderId: order_id });
        })
        .addTo(layer);
    });
  });
  for (const id of unplanned) {
    const position = orders.get(id);
    if (!position) continue;
    const chosen = id === selection.orderId ? " map-selected" : "";
    const point = run
      ? marker(position, `map-unserved${chosen}`, `${id}: unserved`, "!")
      : marker(position, `map-order${chosen}`, id, "");
    point
      .on("click", () => {
        onSelect({ vehicleId: null, orderId: id });
      })
      .addTo(layer);
  }
  marker(toPosition(scenario.depot), "map-depot", "Depot", "D").setZIndexOffset(1000).addTo(layer);
}

function toPosition({ location }: { location: Scenario["depot"]["location"] }): L.LatLngTuple {
  return [location.y, location.x];
}

function marker(
  position: L.LatLngTuple,
  className: string,
  label: string,
  text: string,
  background = "",
) {
  const face = document.createElement("span");
  face.className = className;
  face.textContent = text;
  face.style.background = background;
  // The tables list the same stops, so the markers stay out of the keyboard order.
  const icon = L.divIcon({ html: face, className: "map-marker", iconSize: [0, 0] });
  return L.marker(position, { icon, keyboard: false }).bindTooltip(label);
}

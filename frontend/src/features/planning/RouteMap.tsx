import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useCallback, useEffect, useRef } from "react";
import { RequestStatus } from "../../components/RequestStatus";
import { getRoadMap } from "../../lib/api";
import { useRequest } from "../../lib/useRequest";
import type { PlanRun, RoadMap, Scenario } from "../../types";
import { vehicleColour } from "./options";

const STREET_WIDTHS: Record<string, number> = { primary: 4, secondary: 3.5, tertiary: 2.5 };
const OTHER_STREET_WIDTH = 1.2;

/** The API gives longitude first, and Leaflet wants latitude first. */
type Point = [number, number];
const toLatLng = ([longitude, latitude]: Point): L.LatLngTuple => [latitude, longitude];

interface Props {
  scenario: Scenario;
  run: PlanRun | null;
}

export function RouteMap({ scenario, run }: Props) {
  const load = useCallback((signal: AbortSignal) => getRoadMap(signal), []);
  const { state, start } = useRequest(load);
  useEffect(start, [start]);

  const routes = run?.plan.routes ?? [];
  return (
    <section aria-labelledby="map-heading">
      <h2 id="map-heading">Map</h2>
      {(state.status === "loading" || state.status === "error") && (
        <RequestStatus state={state} loadingText="Loading map…" onRetry={start} />
      )}
      {state.status === "ready" && (
        <>
          <StreetMap roadMap={state.data} scenario={scenario} run={run} />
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

function StreetMap({ roadMap, scenario, run }: Props & { roadMap: RoadMap }) {
  const container = useRef<HTMLDivElement>(null);
  const overlay = useRef<L.LayerGroup>(null);

  useEffect(() => {
    if (!container.current) return;
    const [west, south, east, north] = roadMap.bounding_box;
    const area = L.latLngBounds([south, west], [north, east]);
    const map = L.map(container.current, {
      minZoom: 12,
      maxZoom: 18,
      zoomSnap: 0.25,
      maxBounds: area.pad(0.2),
    }).fitBounds(area);
    map.attributionControl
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
      }).addTo(map);
    }
    overlay.current = L.layerGroup().addTo(map);
    return () => {
      map.remove();
    };
  }, [roadMap, scenario]);

  useEffect(() => {
    if (!overlay.current) return;
    overlay.current.clearLayers();
    drawPlan(overlay.current, scenario, run);
  }, [roadMap, scenario, run]);

  return <div ref={container} className="map" role="region" aria-label="Street map with routes" />;
}

function drawPlan(layer: L.LayerGroup, scenario: Scenario, run: PlanRun | null) {
  const orders = new Map(scenario.orders.map((order) => [order.id, toPosition(order)]));
  const unplanned = new Set(orders.keys());

  for (const { vehicle_id, legs } of run?.route_paths ?? []) {
    const color = vehicleColour(scenario, vehicle_id);
    const line = legs.map((leg) => leg.map(toLatLng));
    L.polyline(line, { color: "#fff", weight: 7, interactive: false }).addTo(layer);
    L.polyline(line, { className: "map-route", color, weight: 4, opacity: 0.9 })
      .bindTooltip(`Vehicle ${vehicle_id}`, { sticky: true })
      .addTo(layer);
  }
  run?.plan.routes.forEach((route, index) => {
    const color = vehicleColour(scenario, route.vehicle_id);
    route.stops.forEach(({ order_id }, stop) => {
      const position = orders.get(order_id);
      if (!position) return;
      unplanned.delete(order_id);
      // Routes run between junctions, so a thin line joins each stop to where the vehicle turns up.
      const junction = run.route_paths?.[index]?.legs[stop]?.at(-1);
      if (junction) {
        L.polyline([position, toLatLng(junction)], {
          className: "map-link",
          color,
          weight: 2,
          dashArray: "3 3",
          interactive: false,
        }).addTo(layer);
      }
      const label = `Vehicle ${route.vehicle_id}, stop ${stop + 1}: ${order_id}`;
      marker(position, "map-stop", label, String(stop + 1), color).addTo(layer);
    });
  });
  for (const id of unplanned) {
    const position = orders.get(id);
    if (!position) continue;
    if (run) marker(position, "map-unserved", `${id}: unserved`, "!").addTo(layer);
    else marker(position, "map-order", id, "").addTo(layer);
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

import { useId } from "react";
import type { Scenario } from "../../types";

interface Props {
  vehicles: Scenario["vehicles"];
  excluded: ReadonlySet<string>;
  onToggle: (vehicleId: string) => void;
}

/** Lets the user plan as if some vehicles were not available. */
export function FleetChoice({ vehicles, excluded, onToggle }: Props) {
  const id = useId();
  const available = vehicles.length - excluded.size;
  return (
    <fieldset className="fleet" aria-describedby={`${id}-hint`}>
      <legend>
        Vehicles available: {available} of {vehicles.length}
      </legend>
      <div className="fleet-options">
        {vehicles.map((vehicle) => (
          <label key={vehicle.id}>
            <input
              type="checkbox"
              checked={!excluded.has(vehicle.id)}
              onChange={() => {
                onToggle(vehicle.id);
              }}
            />{" "}
            {vehicle.id}
          </label>
        ))}
      </div>
      <p id={`${id}-hint`} className="hint">
        {available === 0
          ? "Choose at least one vehicle to run planning."
          : "Untick a vehicle to plan without it."}
      </p>
    </fieldset>
  );
}

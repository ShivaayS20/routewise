/** What the user is looking at. An order on a route is selected together with its vehicle. */
export interface Selection {
  vehicleId: string | null;
  orderId: string | null;
}

export const NOTHING: Selection = { vehicleId: null, orderId: null };
export type Select = (selection: Selection) => void;

/** Fired after a user-owned lock or delegated vote completes so dashboards refetch. */
export const POSITIONS_UPDATED = "mezoir:positions-updated";

export function notifyPositionsUpdated(): void {
  window.dispatchEvent(new CustomEvent(POSITIONS_UPDATED));
}

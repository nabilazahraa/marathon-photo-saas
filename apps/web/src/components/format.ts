export function formatDateTime(iso: string | null, timeZone: string): string {
  if (!iso) return "Not scheduled";
  try {
    return new Intl.DateTimeFormat("en-GB", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone,
    }).format(new Date(iso));
  } catch {
    return new Date(iso).toISOString();
  }
}

export function formatMinor(minor: number | null, currency: string): string {
  if (minor === null) return "—";
  return `${currency} ${(minor / 100).toFixed(2)}`;
}

export function statusLabel(status: string): string {
  return status.charAt(0).toUpperCase() + status.slice(1).replace(/_/g, " ");
}

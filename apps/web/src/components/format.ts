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

export function formatMinor(minor: string | null, currency: string): string {
  if (minor === null) return "—";
  const value = BigInt(minor);
  return `${currency} ${value / 100n}.${(value % 100n).toString().padStart(2, "0")}`;
}

export function statusLabel(status: string): string {
  return status.charAt(0).toUpperCase() + status.slice(1).replace(/_/g, " ");
}

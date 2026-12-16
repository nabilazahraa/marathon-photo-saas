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

/** The day alone, in the event's timezone: "13 Dec 2026". */
export function formatDate(iso: string | null, timeZone: string): string {
  if (!iso) return "Not scheduled";
  try {
    return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone }).format(new Date(iso));
  } catch {
    return new Date(iso).toISOString().slice(0, 10);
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

/** Badge colour for a status word: live, waiting, switched off or failed. */
export function statusTone(status: string): "ok" | "warn" | "off" | "bad" | "" {
  if (["published", "active", "approved", "completed", "committed"].includes(status)) return "ok";
  if (["draft", "candidate", "invited", "pending", "review", "uploaded"].includes(status)) return "warn";
  if (["archived", "revoked", "hidden", "closed", "rejected", "discarded", "suspended"].includes(status)) return "off";
  if (["failed", "dead_letter"].includes(status)) return "bad";
  return "";
}

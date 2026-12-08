/**
 * Label for an event's gallery mode on the public pages: free, prepaid or paid, as the
 * public API derives it (P5-006 helper, migration 0029). Anything unknown reads as paid,
 * the mode that promises the least.
 */
export function galleryModeLabel(mode: unknown): "Free gallery" | "Prepaid gallery" | "Paid gallery" {
  if (mode === "free") return "Free gallery";
  if (mode === "prepaid") return "Prepaid gallery";
  return "Paid gallery";
}

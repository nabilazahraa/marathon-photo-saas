/** P6-039: platform-only metadata; money remains exact decimal strings. */
export interface AdminMoney {
  currency: string; salesMinor: string; refundedMinor: string;
  pendingRefundMinor: string; paidOutMinor: string; balanceMinor: string;
}
export interface AdminOverview {
  organizations: number; events: number; liveEvents: number; draftEvents: number;
  archivedEvents: number; staff: number; registrations: number; photos: number;
  publishedPhotos: number; processingJobs: number; failedJobs: number;
  orders: number; testOrders: number; money: AdminMoney[];
}
export interface AdminEvent {
  id: string; organizationId: string; organizationName: string; organizationStatus: string;
  name: string; slug: string; status: string; startsAt: string | null; timezoneName: string;
  locationLabel: string | null; galleryMode: string; createdAt: string;
  /** P6-067: fotosho's check of the event, and whether an admin has hidden it. */
  listingStatus?: string; hidden?: boolean;
}
export interface AdminEventDetail extends AdminEvent {
  publishedAt: string | null; brandPrimaryColor: string | null; version: string;
  paymentsEnabled: boolean; faceIndexingEnabled: boolean; faceSearchEnabled: boolean;
  faceRetentionUntil: string | null;
  races: { id: string; name: string; code: string; distanceM: number | null; status: string; sortOrder: number }[];
  checkpoints: { id: string; raceId: string; name: string; distanceM: number | null; status: string; sortOrder: number }[];
  products: { id: string; kind: string; priceMinor: string; currency: string; active: boolean }[];
}
export interface AdminEventDetails { event: AdminEventDetail; overview: AdminOverview }
export interface AdminStaff {
  id: string; displayName: string | null; role: string; status: string; userStatus: string; createdAt: string;
}
export interface AdminActivity {
  id: string; organizationId: string | null; eventId: string | null;
  action: string; resourceType: string; resourceId: string | null; occurredAt: string;
}
export interface AdminPage<T> { items: T[]; nextCursor: string | null }
export function first(value: string | string[] | undefined): string {
  return Array.isArray(value) ? value[0] ?? "" : value ?? "";
}
export function adminUrl(path: string, values: Record<string, string | null | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) if (value) params.set(key, value);
  return params.size ? `${path}?${params}` : path;
}
export function adminDate(value: string | null, timezone = "UTC"): string {
  if (!value) return "Not scheduled";
  return new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium", timeStyle: "short", timeZone: timezone,
  }).format(new Date(value));
}
/** UTC inputs avoid silently interpreting an organizer's time in the browser's timezone. */
export function utcInput(value: string | null): string {
  return value ? new Date(value).toISOString().slice(0, -1) : "";
}
export function eventStatus(value: string): string | undefined {
  return ["draft", "published", "archived"].includes(value) ? value : undefined;
}

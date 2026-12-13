/**
 * P5-014: organizer sales insights and orders. Pure helpers for the sales page, the order
 * page and the CSV export: API shapes, filters read from the URL, the sales-per-day chart's
 * geometry and safe CSV cells. The API is the authority for every figure and for who sees a
 * runner's email (owners and admins only).
 */

export type SalesStatus = "all" | "paid" | "refunded" | "unpaid";
export const SALES_STATUSES: readonly SalesStatus[] = ["all", "paid", "refunded", "unpaid"];
export const ORDER_PAGE_SIZE = 25;
/** The API refuses offsets past 100,000; pages stop there. */
export const MAX_ORDER_PAGE = Math.floor(100_000 / ORDER_PAGE_SIZE) + 1;
export const SEARCH_MAX = 100;

export interface SalesRunner {
  bibNumber: string;
  displayName: string | null;
  /** Null for billing members. */
  email: string | null;
}

export interface SalesDay {
  day: string;
  orders: number;
  salesMinor: string;
}

export interface SalesCurrencySummary {
  currency: string;
  paidOrders: number;
  salesMinor: string;
  refundedMinor: string;
  netMinor: string;
  discountMinor: string;
  averageOrderMinor: string;
  photosSold: number;
  packagesSold: number;
  photoListMinor: string;
  packageListMinor: string;
  days: SalesDay[];
}

export interface SalesCouponSummary {
  couponId: string;
  name: string;
  percentOff: number;
  currency: string;
  paidOrders: number;
  discountMinor: string;
  salesMinor: string;
}

export interface SalesSummary {
  eventId: string;
  timezone: string;
  dateFrom: string | null;
  dateTo: string | null;
  currencies: SalesCurrencySummary[];
  buyers: number;
  registeredRunners: number;
  coupons: SalesCouponSummary[];
  statuses: Array<{ status: string; orders: number }>;
  /** Photos counted for platform usage; not limited by the date range. */
  acceptedPhotos: number;
}

export interface SalesOrderRow {
  id: string;
  orderReference: string;
  status: string;
  currency: string;
  totalMinor: string;
  refundedMinor: string;
  discountMinor: string;
  couponName: string | null;
  couponPercentOff: number | null;
  createdAt: string;
  paidAt: string | null;
  photos: number;
  packages: number;
  runner: SalesRunner;
}

export interface SalesOrderPage {
  total: number;
  limit: number;
  offset: number;
  orders: SalesOrderRow[];
}

export interface SalesOrderLine {
  id: string;
  productKind: "single_photo" | "all_event_photos";
  photoId: string | null;
  unitPriceMinor: string;
  refunded: boolean;
}

export interface SalesPayment {
  provider: string;
  status: string;
  amountMinor: string;
  capturedMinor: string;
  currency: string;
  createdAt: string;
}

export interface SalesRefund {
  id: string;
  status: string;
  amountMinor: string;
  currency: string;
  orderItemIds: string[];
  createdAt: string;
}

export interface SalesOrderDetail extends SalesOrderRow {
  lines: SalesOrderLine[];
  payments: SalesPayment[];
  refunds: SalesRefund[];
}

export const ORDER_STATUS_LABELS: Record<string, string> = {
  pending: "Not paid",
  paid: "Paid",
  failed: "Payment failed",
  cancelled: "Cancelled",
  refunded: "Refunded",
  partially_refunded: "Partly refunded",
};

export function orderStatusLabel(status: string): string {
  return ORDER_STATUS_LABELS[status] ?? status;
}

export function orderStatusTone(status: string): "ok" | "warn" | "off" | "bad" {
  if (status === "paid") return "ok";
  if (status === "pending") return "warn";
  if (status === "failed") return "bad";
  return "off";
}

export const REFUND_STATUS_LABELS: Record<string, string> = {
  requested: "Requested",
  pending: "Waiting for the payment provider",
  succeeded: "Refunded",
  failed: "Failed",
};

export const PAYMENT_STATUS_LABELS: Record<string, string> = {
  initiated: "Started, not paid",
  pending: "Waiting for the payment provider",
  succeeded: "Paid",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const STATUS_FILTER_LABELS: Record<SalesStatus, string> = {
  all: "All orders",
  paid: "Paid",
  refunded: "Refunded",
  unpaid: "Not paid",
};

export interface SalesFilters {
  from: string | null;
  to: string | null;
  status: SalesStatus;
  q: string;
  page: number;
}

type Params = Record<string, string | string[] | undefined>;

function first(params: Params, name: string): string | undefined {
  const value = params[name];
  return Array.isArray(value) ? value[0] : value;
}

/** The API refuses dates outside this window; so does the page. */
export const DAY_MIN = "2000-01-01";
export const DAY_MAX = "2100-12-31";

/** A real calendar date written YYYY-MM-DD between DAY_MIN and DAY_MAX, or null. */
export function parseDay(value: string | undefined | null): string | null {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value) || value < DAY_MIN || value > DAY_MAX) return null;
  const date = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value ? value : null;
}

/** Filters from the page URL. Anything unusable is dropped rather than sent to the API. */
export function parseSalesFilters(params: Params): SalesFilters {
  let from = parseDay(first(params, "from"));
  let to = parseDay(first(params, "to"));
  if (from && to && from > to) [from, to] = [to, from];
  const rawStatus = first(params, "status");
  const status = SALES_STATUSES.includes(rawStatus as SalesStatus) ? (rawStatus as SalesStatus) : "all";
  // The API refuses control characters (422); a pasted tab or line break becomes a space.
  const q = (first(params, "q") ?? "").replace(/[\u0000-\u001f\u007f]/g, " ").trim().slice(0, SEARCH_MAX);
  const page = Number.parseInt(first(params, "page") ?? "1", 10);
  return { from, to, status, q, page: Number.isFinite(page) && page >= 1 ? Math.min(page, MAX_ORDER_PAGE) : 1 };
}

/**
 * Query values for the summary endpoint: the date range only. Passed to the API client as its
 * query argument; the client refuses a path that carries its own query string.
 */
export function summaryQuery(filters: Pick<SalesFilters, "from" | "to">): Record<string, string> {
  const query: Record<string, string> = {};
  if (filters.from) query.from = filters.from;
  if (filters.to) query.to = filters.to;
  return query;
}

/** Query values for the order list endpoint, passed to the API client as its query argument. */
export function ordersQuery(filters: SalesFilters, limit = ORDER_PAGE_SIZE, offset?: number): Record<string, string> {
  const query: Record<string, string> = {};
  if (filters.q) query.q = filters.q;
  if (filters.status !== "all") query.status = filters.status;
  if (filters.from) query.from = filters.from;
  if (filters.to) query.to = filters.to;
  query.limit = String(limit);
  query.offset = String(offset ?? (filters.page - 1) * ORDER_PAGE_SIZE);
  return query;
}

/** A link back to the sales page with these filters, changed by `changes`. */
export function salesHref(base: string, filters: SalesFilters, changes: Partial<SalesFilters> = {}): string {
  const next = { ...filters, ...changes };
  const query = new URLSearchParams();
  if (next.from) query.set("from", next.from);
  if (next.to) query.set("to", next.to);
  if (next.status !== "all") query.set("status", next.status);
  if (next.q) query.set("q", next.q);
  if (next.page > 1) query.set("page", String(next.page));
  const text = query.toString();
  return text ? `${base}?${text}` : base;
}

/** Today's date in a time zone, YYYY-MM-DD. */
export function todayIn(timeZone: string, now: Date = new Date()): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
  } catch {
    return now.toISOString().slice(0, 10);
  }
}

export function addDays(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** Quick date ranges, ending today in the event's time zone. */
export function rangePresets(today: string): Array<{ label: string; from: string | null; to: string | null }> {
  return [
    { label: "Last 7 days", from: addDays(today, -6), to: today },
    { label: "Last 30 days", from: addDays(today, -29), to: today },
    { label: "Last 90 days", from: addDays(today, -89), to: today },
    { label: "All time", from: null, to: null },
  ];
}

export interface Bucket {
  /** First day of the bucket, YYYY-MM-DD. */
  start: string;
  /** Last day of the bucket, YYYY-MM-DD. */
  end: string;
  orders: number;
  salesMinor: bigint;
}

export type BucketSize = "day" | "week" | "month";

const DAY_LIMIT = 62;
const WEEK_LIMIT = 366;
/** A hard stop for the chart, whatever the range: 101 years of months is 1,212. */
const BUCKET_LIMIT = 1300;
const DAY_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

/** A real calendar date written YYYY-MM-DD (any year the chart can step through). */
function realDay(day: string): boolean {
  if (!DAY_PATTERN.test(day)) return false;
  const date = new Date(`${day}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === day;
}

function monthStart(day: string): string {
  return `${day.slice(0, 7)}-01`;
}

function monthEnd(day: string): string {
  const date = new Date(`${monthStart(day)}T00:00:00Z`);
  date.setUTCMonth(date.getUTCMonth() + 1);
  date.setUTCDate(0);
  return date.toISOString().slice(0, 10);
}

/** Monday on or before the day. */
function weekStart(day: string): string {
  const weekday = new Date(`${day}T00:00:00Z`).getUTCDay();
  return addDays(day, -((weekday + 6) % 7));
}

function daysBetween(start: string, end: string): number {
  return Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86_400_000);
}

/**
 * Sales per day, week or month, with empty periods filled so the time axis is even. The
 * range is the chosen dates, or else the first to the last day with a sale.
 */
export function bucketSales(days: SalesDay[], from: string | null, to: string | null): { size: BucketSize; buckets: Bucket[] } {
  const sorted = [...days].sort((a, b) => a.day.localeCompare(b.day));
  const start = from ?? sorted[0]?.day;
  const end = to ?? sorted.at(-1)?.day;
  if (!start || !end || start > end || !realDay(start) || !realDay(end)) return { size: "day", buckets: [] };
  const span = daysBetween(start, end) + 1;
  const size: BucketSize = span <= DAY_LIMIT ? "day" : span <= WEEK_LIMIT ? "week" : "month";
  const keyOf = (day: string) => (size === "day" ? day : size === "week" ? weekStart(day) : monthStart(day));
  const buckets: Bucket[] = [];
  const index = new Map<string, Bucket>();
  for (let key = keyOf(start); key <= end && DAY_PATTERN.test(key) && buckets.length < BUCKET_LIMIT; ) {
    const last = size === "day" ? key : size === "week" ? addDays(key, 6) : monthEnd(key);
    const bucket = { start: key, end: last, orders: 0, salesMinor: 0n };
    buckets.push(bucket);
    index.set(key, bucket);
    key = addDays(last, 1);
  }
  for (const day of sorted) {
    if (!realDay(day.day)) continue;
    const bucket = index.get(keyOf(day.day));
    if (!bucket) continue;
    bucket.orders += day.orders;
    bucket.salesMinor += BigInt(day.salesMinor);
  }
  return { size, buckets };
}

/** A clean axis top and four even steps (in minor units). */
export function niceTicks(maxMinor: bigint): bigint[] {
  if (maxMinor <= 0n) return [0n, 25n, 50n, 75n, 100n].map((v) => v * 100n);
  const rough = Number(maxMinor) / 4;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= rough) ?? 10 * magnitude;
  const stepMinor = BigInt(Math.max(1, Math.ceil(step)));
  return [0n, 1n, 2n, 3n, 4n].map((i) => i * stepMinor);
}

/** Axis label for an amount in minor units: whole currency units, compact from 10,000. */
export function axisAmount(minor: bigint): string {
  const units = Number(minor) / 100;
  if (Math.abs(units) >= 1_000_000) return `${trim(units / 1_000_000)}M`;
  if (Math.abs(units) >= 10_000) return `${trim(units / 1_000)}K`;
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: units % 1 === 0 ? 0 : 2 }).format(units);
}

function trim(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1).replace(/\.0$/, "");
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** A short label for a bucket: "13 Dec", "8–14 Dec" or "Dec 2026". */
export function bucketLabel(bucket: Pick<Bucket, "start" | "end">, size: BucketSize): string {
  const [year, month, day] = bucket.start.split("-");
  const monthName = MONTHS[Number(month) - 1] ?? month;
  if (size === "month") return `${monthName} ${year}`;
  if (size === "day") return `${Number(day)} ${monthName}`;
  const [, endMonth, endDay] = bucket.end.split("-");
  const endName = MONTHS[Number(endMonth) - 1] ?? endMonth;
  return endMonth === month ? `${Number(day)}–${Number(endDay)} ${monthName}` : `${Number(day)} ${monthName} – ${Number(endDay)} ${endName}`;
}

export interface ChartBar {
  x: number;
  y: number;
  width: number;
  height: number;
  /** SVG path: square at the baseline, 4px rounded top. */
  path: string;
  bucket: Bucket;
  label: string;
}

export interface ChartLayout {
  width: number;
  height: number;
  plot: { left: number; top: number; right: number; bottom: number };
  ticks: Array<{ value: bigint; y: number; label: string }>;
  bars: ChartBar[];
  /** Indexes of bars whose date is printed under the axis. */
  labelled: number[];
}

/** Column path anchored to the baseline with a rounded data end. */
export function columnPath(x: number, y: number, width: number, height: number, radius = 4): string {
  if (height <= 0) return "";
  const r = Math.min(radius, width / 2, height);
  const bottom = y + height;
  const f = (n: number) => Number(n.toFixed(2));
  return `M${f(x)} ${f(bottom)}V${f(y + r)}Q${f(x)} ${f(y)} ${f(x + r)} ${f(y)}H${f(x + width - r)}Q${f(x + width)} ${f(y)} ${f(x + width)} ${f(y + r)}V${f(bottom)}Z`;
}

/** Geometry for a column chart of sales per bucket. Columns are at most 24px wide. */
export function salesChart(buckets: Bucket[], size: BucketSize, width = 720, height = 240): ChartLayout {
  const plot = { left: 56, top: 16, right: width - 12, bottom: height - 30 };
  const max = buckets.reduce((m, b) => (b.salesMinor > m ? b.salesMinor : m), 0n);
  const tickValues = niceTicks(max);
  const top = tickValues.at(-1) ?? 1n;
  const plotHeight = plot.bottom - plot.top;
  const yOf = (value: bigint) => plot.bottom - (Number(value) / Number(top)) * plotHeight;
  const band = buckets.length > 0 ? (plot.right - plot.left) / buckets.length : 0;
  // At most 24px, with a 2px gap between columns; very dense charts use most of the band.
  const barWidth = band >= 4 ? Math.min(24, band - 2) : band * 0.8;
  const bars = buckets.map((bucket, i) => {
    const x = plot.left + i * band + (band - barWidth) / 2;
    // A sale is never drawn thinner than 2px, so small days stay visible.
    const raw = plot.bottom - yOf(bucket.salesMinor);
    const barHeight = bucket.salesMinor > 0n ? Math.max(2, raw) : 0;
    const y = plot.bottom - barHeight;
    return { x, y, width: barWidth, height: barHeight, path: columnPath(x, y, barWidth, barHeight), bucket, label: bucketLabel(bucket, size) };
  });
  // About six date labels fit under the axis; always include the last one.
  const every = Math.max(1, Math.ceil(buckets.length / 6));
  const labelled = buckets.map((_, i) => i).filter((i) => i % every === 0 || i === buckets.length - 1);
  if (labelled.length > 1 && labelled.at(-1)! - labelled.at(-2)! < every) labelled.splice(-2, 1);
  return {
    width,
    height,
    plot,
    ticks: tickValues.map((value) => ({ value, y: yOf(value), label: axisAmount(value) })),
    bars,
    labelled,
  };
}

/** Whole percentage of part in whole, or null when there is nothing to divide by. */
export function percent(part: number | bigint, whole: number | bigint): number | null {
  const w = Number(whole);
  return w > 0 ? Math.round((Number(part) / w) * 100) : null;
}

/** Minor units as a plain decimal string ("1234" -> "12.34") for spreadsheets. */
export function minorToDecimal(minor: string): string {
  const value = BigInt(minor);
  const sign = value < 0n ? "-" : "";
  const abs = value < 0n ? -value : value;
  return `${sign}${abs / 100n}.${(abs % 100n).toString().padStart(2, "0")}`;
}

/**
 * One CSV cell. Always quoted; a value a spreadsheet would run as a formula (starting with
 * =, +, -, @, tab or carriage return) is prefixed with an apostrophe so it stays text.
 */
export function csvCell(value: string | number | null | undefined): string {
  let text = value === null || value === undefined ? "" : String(value);
  // Also full-width signs, and signs after leading spaces, which some spreadsheets accept.
  if (typeof value === "string" && (/^[\t\r]/.test(text) || /^[=+\-@|\uFF1D\uFF0B\uFF0D\uFF20]/.test(text.trimStart()))) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

export function csvRow(values: Array<string | number | null | undefined>): string {
  return values.map(csvCell).join(",");
}

/** An API timestamp as ISO 8601 in UTC; unparseable values pass through. */
function utc(value: string): string {
  const time = Date.parse(value);
  return Number.isNaN(time) ? value : new Date(time).toISOString();
}

/** The export's header row; the email column only for those who may see it. */
export function ordersCsvHeader(showEmail: boolean): string {
  return csvRow([
    "Order number",
    "Placed (UTC)",
    "Paid (UTC)",
    "Status",
    "Bib",
    "Runner name",
    ...(showEmail ? ["Runner email"] : []),
    "Photos",
    "Packages",
    "Currency",
    "Paid amount",
    "Refunded",
    "Discount",
    "Coupon",
  ]);
}

export function ordersCsvLine(order: SalesOrderRow, showEmail: boolean): string {
  return csvRow([
    order.orderReference,
    utc(order.createdAt),
    order.paidAt ? utc(order.paidAt) : null,
    orderStatusLabel(order.status),
    order.runner.bibNumber,
    order.runner.displayName,
    ...(showEmail ? [order.runner.email] : []),
    order.photos,
    order.packages,
    order.currency,
    minorToDecimal(order.totalMinor),
    minorToDecimal(order.refundedMinor),
    minorToDecimal(order.discountMinor),
    order.couponName,
  ]);
}

/** A download file name with only safe characters. */
export function exportFileName(eventSlug: string, filters: Pick<SalesFilters, "from" | "to">, today: string): string {
  const safe = eventSlug.replace(/[^a-z0-9-]/gi, "").slice(0, 60) || "event";
  const range = filters.from || filters.to ? `${filters.from ?? "start"}-to-${filters.to ?? today}` : today;
  return `orders-${safe}-${range}.csv`;
}

/** Whether staff may request a refund for this order at all (the API decides finally). */
export function canRefund(order: Pick<SalesOrderRow, "status" | "couponName" | "totalMinor">): boolean {
  if (order.status !== "paid" && order.status !== "partially_refunded") return false;
  // A coupon that made the order free took no payment.
  return !(order.couponName && order.totalMinor === "0");
}

/** The confirmed lines are always sent, so a refund never covers more than was shown. */
export type RefundPlan =
  | { kind: "all"; lineIds: string[]; amountMinor: string }
  | { kind: "selected"; lineIds: string[]; amountMinor: string };

/**
 * What a refund request would cover, for the confirmation step. A coupon order is refunded
 * whole for what was paid; otherwise the chosen lines (or every line not yet refunded).
 * Returns null when nothing can be refunded.
 */
export function refundPlan(order: SalesOrderDetail, scope: string | undefined, chosen: string[]): RefundPlan | null {
  if (!canRefund(order)) return null;
  const open = order.lines.filter((line) => !line.refunded);
  if (open.length === 0) return null;
  if (order.couponName) {
    return scope === "all" ? { kind: "all", lineIds: open.map((l) => l.id), amountMinor: order.totalMinor } : null;
  }
  const sum = (lines: SalesOrderLine[]) => lines.reduce((total, line) => total + BigInt(line.unitPriceMinor), 0n).toString();
  if (scope === "all") return { kind: "all", lineIds: open.map((l) => l.id), amountMinor: sum(open) };
  if (scope !== "selected") return null;
  const picked = open.filter((line) => chosen.includes(line.id));
  if (picked.length === 0) return null;
  return { kind: "selected", lineIds: picked.map((l) => l.id), amountMinor: sum(picked) };
}

export function productLabel(kind: SalesOrderLine["productKind"]): string {
  return kind === "all_event_photos" ? "All event photos (package)" : "Single photo";
}

/** "2 photos, 1 package" for an order row. */
export function itemsSummary(order: Pick<SalesOrderRow, "photos" | "packages">): string {
  const parts: string[] = [];
  if (order.photos > 0) parts.push(`${order.photos} ${order.photos === 1 ? "photo" : "photos"}`);
  if (order.packages > 0) parts.push(`${order.packages} ${order.packages === 1 ? "package" : "packages"}`);
  return parts.join(", ") || "—";
}

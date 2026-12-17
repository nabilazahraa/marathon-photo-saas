/**
 * P5-014: organizer sales insights and orders. Pure helpers for the sales page, the order
 * page and the CSV export: API shapes, filters read from the URL, the sales-per-day chart's
 * geometry and safe CSV cells. The API is the authority for every figure and for who sees a
 * runner's email (owners and admins only).
 * P6-030 (round 26): the sales-per-period bars, the range and order-list notes, money with
 * thousands commas and the refund confirmation's wording, for the redesigned pages.
 */

import { formatMoneyShort } from "./organizer-dashboard.ts";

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

// P6-030 (round 26) -------------------------------------------------------------------------

/** Money with thousands commas and no ".00" ("PKR 948,000"), as the round 16 overview prints it. */
export function money(minor: string | bigint, currency: string): string {
  return formatMoneyShort(minor.toString(), currency);
}

/** A deduction ("−PKR 25,000"); zero stays "PKR 0". */
export function minusMoney(minor: string | bigint, currency: string): string {
  return BigInt(minor) === 0n ? money(0n, currency) : `−${money(minor, currency)}`;
}

/** A count with thousands commas. */
export function count(value: number): string {
  return Math.max(0, value).toLocaleString("en-GB");
}

/** "11 Dec 2026" for a YYYY-MM-DD day; anything else as it is. */
export function dayText(day: string): string {
  const [year, month, date] = day.split("-");
  const name = MONTHS[Number(month) - 1];
  return name && year && date ? `${Number(date)} ${name} ${year}` : day;
}

/** The range in words, for the note under the range: "All time" or "1 Dec 2026 to today". */
export function rangeWords(filters: Pick<SalesFilters, "from" | "to">): string {
  if (!filters.from && !filters.to) return "All time";
  return `${filters.from ? dayText(filters.from) : "The first sale"} to ${filters.to ? dayText(filters.to) : "today"}`;
}

/** The note under the Orders heading: when they were placed, any search, and what opens. */
export function ordersNote(filters: Pick<SalesFilters, "from" | "to" | "q">): string {
  const when =
    !filters.from && !filters.to
      ? "Placed at any time"
      : `Placed from ${filters.from ? dayText(filters.from) : "the first order"} to ${filters.to ? dayText(filters.to) : "today"}`;
  const match = filters.q ? ` matching “${filters.q}”` : "";
  return `${when}${match}, newest first. Open an order to see what was bought and its payments, and to refund it.`;
}

/** Per-bar values are printed only up to this many bars; past it they are said to screen readers. */
export const BAR_VALUES_MAX = 7;

export interface PeriodBar {
  start: string;
  label: string;
  salesMinor: bigint;
  orders: number;
  /** CSS height against the highest bar, "62.1%"; a bar with any sale is at least 1%. */
  height: string;
}

/** A bar's label: "13 Dec", "Week of 7 Dec" (weeks start on Monday) or "Dec 2026". */
export function barLabel(bucket: Pick<Bucket, "start" | "end">, size: BucketSize): string {
  if (size !== "week") return bucketLabel(bucket, size);
  const [, month, day] = bucket.start.split("-");
  return `Week of ${Number(day)} ${MONTHS[Number(month) - 1] ?? month}`;
}

/**
 * Round 26's sales bars for one currency: one bar per day (weeks past 62 days, months past a
 * year), each as tall as its share of the highest. `many` says the values go unprinted, and
 * `highest` is the bar named in the note under a chart with many bars (null when nothing sold).
 */
export function periodBars(
  days: SalesDay[],
  from: string | null,
  to: string | null,
): { size: BucketSize; bars: PeriodBar[]; many: boolean; highest: PeriodBar | null } {
  const { size, buckets } = bucketSales(days, from, to);
  const max = buckets.reduce((top, b) => (b.salesMinor > top ? b.salesMinor : top), 0n);
  const bars = buckets.map((bucket) => {
    const tenths = max > 0n ? Number((bucket.salesMinor * 1000n) / max) : 0;
    const share = bucket.salesMinor > 0n ? Math.max(10, tenths) : 0;
    return {
      start: bucket.start,
      label: barLabel(bucket, size),
      salesMinor: bucket.salesMinor,
      orders: bucket.orders,
      height: `${(share / 10).toFixed(1)}%`,
    };
  });
  const highest = bars.reduce<PeriodBar | null>((top, bar) => (bar.salesMinor > (top?.salesMinor ?? 0n) ? bar : top), null);
  return { size, bars, many: bars.length > BAR_VALUES_MAX, highest };
}

/** "Sales per day", "Sales per week" or "Sales per month". */
export function periodTitle(size: BucketSize): string {
  return `Sales per ${size}`;
}

/** "1 order" or "1,052 orders". */
export function ordersWord(orders: number): string {
  return `${count(orders)} ${orders === 1 ? "order" : "orders"}`;
}

/**
 * What the refund confirmation says it does, checked against the API: a refund changes the
 * order and revokes the entitlements its lines granted only when the payment provider
 * confirms it (payment_webhook_routes.py); the organizer balance is sales less confirmed
 * refunds less payouts, and requested or pending refunds are held back from payouts
 * (organizer_balance, migration 0024). The 20% fee is not taken from the balance in the code
 * yet, so nothing here claims it is.
 */
export function refundPoints(order: Pick<SalesOrderRow, "couponName" | "currency">, plan: Pick<RefundPlan, "amountMinor">): string[] {
  const amount = money(plan.amountMinor, order.currency);
  return [
    ...(order.couponName ? ["This order used a coupon, so it is refunded in full, for what was paid."] : []),
    "The runner loses access to what these lines bought once the payment provider confirms the refund.",
    `Your balance goes down by ${amount} once the provider confirms it. Until then, that amount is held back from payouts.`,
    "This can’t be undone.",
  ];
}

/** The order page's side panel: how refunds work, as the API does them. */
export const HOW_REFUNDS_WORK: ReadonlyArray<readonly [string, string]> = [
  ["Each line at what was paid", "Single photos and packages are refunded at the price on the order."],
  [
    "Coupon orders in full",
    "An order that used a coupon is refunded whole, for what was paid. One a coupon made free took no payment, so it can’t be refunded.",
  ],
  ["Confirmed by the payment provider", "The order and the runner’s access change only once the provider confirms the refund."],
  ["Your balance", "It goes down by the whole refund once the provider confirms it; until then, that amount is held back from payouts."],
  ["Can’t be undone", "The runner would have to buy the photos again."],
];

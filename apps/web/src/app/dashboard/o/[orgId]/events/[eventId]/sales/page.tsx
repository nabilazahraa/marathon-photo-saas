import Link from "next/link";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { formatDateTime, formatMinor } from "../../../../../../../components/format.ts";
import { ProductSplit, SalesOverTime } from "../../../../../../../components/SalesCharts.tsx";
import { currencyChoices, DEFAULT_CURRENCY } from "../../../../../../../lib/money.ts";
import type { EventPayments } from "../../../../../../../lib/payouts.ts";
import type { Page, Price } from "../../../../../../../lib/types.ts";
import {
  MAX_ORDER_PAGE,
  ORDER_PAGE_SIZE,
  STATUS_FILTER_LABELS,
  SALES_STATUSES,
  SEARCH_MAX,
  itemsSummary,
  ordersQuery,
  orderStatusLabel,
  orderStatusTone,
  parseSalesFilters,
  percent,
  rangePresets,
  salesHref,
  summaryQuery,
  todayIn,
  type SalesOrderPage,
  type SalesSummary,
} from "../../../../../../../lib/sales.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { setSelling } from "./actions.ts";

/** Order statuses in the checkout breakdown, in the order a checkout moves through them. */
const CHECKOUT_ORDER = ["paid", "partially_refunded", "refunded", "pending", "failed", "cancelled"];

/**
 * P5-003 sales for owners, admins and assigned billing staff (FR-PAY-07). P5-014: insights for
 * a date range (sales, refunds, discounts, sales over time, what sold, coupons, checkouts) and an
 * order list that can be searched and exported; each order opens on its own page, where refunds
 * are requested with a confirmation step. Runner emails show for owners and admins only (the
 * API leaves them out for billing members).
 */
export default async function SalesPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const query = await searchParams;
  const { client, org, event } = await requireEvent(orgId, eventId, "billing");
  const filters = parseSalesFilters(query);
  const base = `/dashboard/o/${org.id}/events/${event.id}/sales`;
  const [summary, page, selling, prices] = await Promise.all([
    load(client.get<SalesSummary>(`/v1/organizer/events/${event.id}/sales/summary`, summaryQuery(filters))),
    load(client.get<SalesOrderPage>(`/v1/organizer/events/${event.id}/sales/orders`, ordersQuery(filters))),
    load(client.get<EventPayments>(`/v1/organizer/events/${event.id}/payments`)),
    // Only to start the currency list at the prices' currency; the page works without it.
    client.get<Page<Price>>(`/v1/organizer/events/${event.id}/pricing`).catch(() => null),
  ]);
  // Selling must be in the prices' currency, so the list starts there.
  const sellIn = prices?.items[0]?.currency ?? selling.currency ?? DEFAULT_CURRENCY;
  const timeZone = summary.timezone;
  const today = todayIn(timeZone);
  const showEmail = org.role === "owner" || org.role === "admin";
  const statusCounts = new Map(summary.statuses.map((s) => [s.status, s.orders]));
  const placed = summary.statuses.reduce((n, s) => n + s.orders, 0);
  const unpaid = (statusCounts.get("pending") ?? 0) + (statusCounts.get("failed") ?? 0) + (statusCounts.get("cancelled") ?? 0);
  const conversion = percent(summary.buyers, summary.registeredRunners);
  const firstShown = page.total === 0 ? 0 : page.offset + 1;
  const lastShown = page.offset + page.orders.length;
  const exportHref = salesHref(`${base}/export`, filters, { page: 1 });
  const rangeText =
    filters.from || filters.to
      ? `${filters.from ?? "the first sale"} to ${filters.to ?? "today"}`
      : "all time";
  return (
    <>
      <Flash params={query} />
      <section className="card" aria-labelledby="selling-title">
        <h2 id="selling-title" style={{ marginTop: 0 }}>Selling</h2>
        <p>
          {selling.enabled
            ? `Selling is on (${selling.currency}). Runners pay Fotosho, and every sale is added to your balance; we pay you out by bank transfer.`
            : "Selling is off. Turn it on to let runners buy photos. Payments are collected by Fotosho and paid out to you."}
        </p>
        {!selling.providerReady ? (
          <p className="muted">Payments are not set up on this server yet, so selling cannot be turned on.</p>
        ) : null}
        <form className="field-row" action={setSelling}>
          <input type="hidden" name="organizationId" value={org.id} />
          <input type="hidden" name="eventId" value={event.id} />
          {selling.enabled ? (
            <>
              <input type="hidden" name="enabled" value="false" />
              <button type="submit" className="secondary">Turn selling off</button>
            </>
          ) : (
            <>
              <input type="hidden" name="enabled" value="true" />
              <label className="narrow-field">
                Currency
                <select name="currency" defaultValue={sellIn}>
                  {currencyChoices(sellIn).map((choice) => (
                    <option key={choice} value={choice}>{choice}</option>
                  ))}
                </select>
              </label>
              <button type="submit" disabled={!selling.providerReady}>Turn selling on</button>
            </>
          )}
        </form>
        {selling.enabled ? (
          <p className="hint">
            To charge in another currency, change it on the{" "}
            <Link href={`/dashboard/o/${org.id}/events/${event.id}/pricing`} prefetch={false}>Prices page<LinkPending /></Link>.
          </p>
        ) : null}
        <p className="hint"><Link href={`/dashboard/o/${org.id}/payouts`} prefetch={false}>See your balance and payouts<LinkPending /></Link></p>
      </section>

      <h2 style={{ marginTop: 0 }}>Sales insights</h2>
      <form className="sales-filters" method="get" action={base} aria-label="Date range">
        <label>
          From
          <input type="date" name="from" defaultValue={filters.from ?? ""} max={today} />
        </label>
        <label>
          To
          <input type="date" name="to" defaultValue={filters.to ?? ""} max={today} />
        </label>
        {filters.status !== "all" ? <input type="hidden" name="status" value={filters.status} /> : null}
        {filters.q ? <input type="hidden" name="q" value={filters.q} /> : null}
        <button type="submit" className="secondary">Show</button>
      </form>
      <nav className="sales-presets" aria-label="Quick date ranges">
        {rangePresets(today).map((preset) => {
          const current = preset.from === filters.from && preset.to === filters.to;
          return (
            <Link key={preset.label} href={salesHref(base, filters, { from: preset.from, to: preset.to, page: 1 })} aria-current={current ? "true" : undefined}>
              {preset.label}
              <LinkPending />
            </Link>
          );
        })}
      </nav>
      <p className="section-note">
        Showing {rangeText}, in the event&apos;s time zone ({timeZone}). Sales count on the day an order was paid. Refunds
        count once the payment provider confirms them, against the day the refunded order was paid.
      </p>

      {summary.currencies.length === 0 ? (
        <div className="empty-state compact">
          <p>No paid orders in this range yet.</p>
        </div>
      ) : (
        summary.currencies.map((money) => (
          <section key={money.currency} aria-label={`Sales in ${money.currency}`}>
            <ul className="stats sales-kpis">
              <li className="kpi-hero">
                Net sales (after refunds)
                <strong>{formatMinor(money.netMinor, money.currency)}</strong>
              </li>
              <li>
                Sales <small>what runners paid</small>
                <strong>{formatMinor(money.salesMinor, money.currency)}</strong>
              </li>
              <li>
                Refunded
                <strong>{formatMinor(money.refundedMinor, money.currency)}</strong>
              </li>
              <li>
                Paid orders
                <strong>{money.paidOrders}</strong>
              </li>
              <li>
                Average order
                <strong>{formatMinor(money.averageOrderMinor, money.currency)}</strong>
              </li>
              <li>
                Coupon discounts
                <strong>{formatMinor(money.discountMinor, money.currency)}</strong>
              </li>
            </ul>
            <SalesOverTime summary={money} from={filters.from} to={filters.to} timeZone={timeZone} />
            <div className="sales-two">
              <ProductSplit summary={money} />
              <section className="card" aria-labelledby={`coupons-${money.currency}`}>
                <h3 id={`coupons-${money.currency}`} style={{ marginTop: 0 }}>Coupons used</h3>
                {summary.coupons.filter((c) => c.currency === money.currency).length === 0 ? (
                  <p className="muted">No paid orders used a coupon in this range.</p>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th scope="col">Coupon</th>
                          <th scope="col" className="num">Orders</th>
                          <th scope="col" className="num">Discount given</th>
                          <th scope="col" className="num">Sales</th>
                        </tr>
                      </thead>
                      <tbody>
                        {summary.coupons
                          .filter((c) => c.currency === money.currency)
                          .map((coupon) => (
                            <tr key={coupon.couponId}>
                              <td style={{ overflowWrap: "anywhere" }}>
                                {coupon.name} <span className="muted">({coupon.percentOff}% off)</span>
                              </td>
                              <td className="num">{coupon.paidOrders}</td>
                              <td className="num">{formatMinor(coupon.discountMinor, coupon.currency)}</td>
                              <td className="num">{formatMinor(coupon.salesMinor, coupon.currency)}</td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>
          </section>
        ))
      )}

      <div className="sales-two">
        <section className="card" aria-labelledby="buyers-title">
          <h3 id="buyers-title" style={{ marginTop: 0 }}>Runners who bought</h3>
          <p style={{ margin: 0 }}>
            <strong style={{ fontSize: 24 }}>{summary.buyers}</strong> of {summary.registeredRunners} registered runners
            {conversion !== null ? ` (${conversion}%)` : ""} bought photos in this range.
          </p>
          <p className="hint">
            Counts runners with a paid order, including orders a coupon made free and orders later refunded. Registered
            runners counts everyone active on the roster today.
          </p>
        </section>
        <section className="card" aria-labelledby="checkouts-title">
          <h3 id="checkouts-title" style={{ marginTop: 0 }}>Checkouts</h3>
          {placed === 0 ? (
            <p className="muted">No orders placed in this range.</p>
          ) : (
            <>
              <p style={{ marginTop: 0 }}>
                {placed} {placed === 1 ? "order" : "orders"} placed; {unpaid} not paid
                {unpaid > 0 ? (
                  <>
                    {" "}
                    (<Link href={salesHref(base, filters, { status: "unpaid", page: 1 })}>see them<LinkPending /></Link>)
                  </>
                ) : null}
                .
              </p>
              <ul className="seg-legend">
                {CHECKOUT_ORDER.filter((status) => statusCounts.has(status)).map((status) => (
                  <li key={status}>
                    <span className={`badge ${orderStatusTone(status)}`}>{orderStatusLabel(status)}</span> {statusCounts.get(status)}
                  </li>
                ))}
              </ul>
              <p className="hint">Not paid means the runner started a checkout but the payment did not complete.</p>
            </>
          )}
        </section>
      </div>

      <section aria-labelledby="orders-title">
        <h2 id="orders-title">Orders</h2>
        <div className="orders-toolbar">
          <form className="field-row" method="get" action={base} role="search" aria-label="Search orders">
            {filters.from ? <input type="hidden" name="from" value={filters.from} /> : null}
            {filters.to ? <input type="hidden" name="to" value={filters.to} /> : null}
            <label>
              Search
              <input
                type="search"
                name="q"
                defaultValue={filters.q}
                maxLength={SEARCH_MAX}
                placeholder={showEmail ? "Name, bib, order number or email" : "Name, bib or order number"}
              />
            </label>
            <label className="narrow-field" style={{ flexBasis: 160 }}>
              Status
              <select name="status" defaultValue={filters.status}>
                {SALES_STATUSES.map((status) => (
                  <option key={status} value={status}>{STATUS_FILTER_LABELS[status]}</option>
                ))}
              </select>
            </label>
            <button type="submit" className="secondary">Search</button>
          </form>
          {page.total > 0 ? (
            <a className="button button-outline" href={exportHref} download>
              Download CSV
            </a>
          ) : null}
        </div>
        <p className="section-note">
          Orders placed {rangeText === "all time" ? "at any time" : `from ${rangeText}`}, newest first. Open an order to see
          its photos, payments and refunds.
        </p>
        {page.orders.length === 0 && page.total > 0 ? (
          <div className="empty-state compact">
            <p>
              This page is past the last order. <Link href={salesHref(base, filters, { page: 1 })}>Go to the newest orders<LinkPending /></Link>
            </p>
          </div>
        ) : page.orders.length === 0 ? (
          <div className="empty-state compact">
            <p>{filters.q || filters.status !== "all" ? "No orders match this search." : "No orders yet."}</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="orders-table">
              <thead>
                <tr>
                  <th scope="col">Order</th>
                  <th scope="col">Runner</th>
                  <th scope="col">Items</th>
                  <th scope="col" className="num">Amount</th>
                  <th scope="col">Status</th>
                  <th scope="col">Placed</th>
                </tr>
              </thead>
              <tbody>
                {page.orders.map((order) => (
                  <tr key={order.id}>
                    <td>
                      <Link className="order-link" href={`${base}/orders/${order.id}`}>
                        {order.orderReference}
                        <LinkPending />
                      </Link>
                    </td>
                    <td>
                      <span className="runner-name">{order.runner.displayName || "Name not given"}</span>
                      <span className="runner-meta">
                        Bib {order.runner.bibNumber}
                        {order.runner.email ? ` · ${order.runner.email}` : ""}
                      </span>
                    </td>
                    <td>
                      {itemsSummary(order)}
                      {order.couponName ? <span className="runner-meta">Coupon {order.couponName} ({order.couponPercentOff}% off)</span> : null}
                    </td>
                    <td className="num">
                      {formatMinor(order.totalMinor, order.currency)}
                      {order.refundedMinor !== "0" ? (
                        <span className="runner-meta">−{formatMinor(order.refundedMinor, order.currency)} refunded</span>
                      ) : null}
                    </td>
                    <td>
                      <span className={`badge ${orderStatusTone(order.status)}`}>{orderStatusLabel(order.status)}</span>
                    </td>
                    <td>{formatDateTime(order.createdAt, timeZone)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {page.orders.length > 0 ? (
          <nav className="pager" aria-label="Order pages">
            <span>
              Showing {firstShown}–{lastShown} of {page.total}
            </span>
            <span style={{ display: "flex", gap: 16 }}>
              {filters.page > 1 ? <Link href={salesHref(base, filters, { page: filters.page - 1 })}>← Newer<LinkPending /></Link> : null}
              {page.offset + ORDER_PAGE_SIZE < page.total && filters.page < MAX_ORDER_PAGE ? (
                <Link href={salesHref(base, filters, { page: filters.page + 1 })}>Older →<LinkPending /></Link>
              ) : null}
            </span>
          </nav>
        ) : null}
      </section>

      <section aria-labelledby="usage-title">
        <h3 id="usage-title">Platform usage</h3>
        <p>
          {summary.acceptedPhotos} photos counted for this event. Platform usage is billed separately from your sales.
        </p>
      </section>
    </>
  );
}

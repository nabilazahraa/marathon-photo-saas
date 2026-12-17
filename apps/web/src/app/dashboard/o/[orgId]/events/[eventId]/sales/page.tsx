import Link from "next/link";
import type { ReactNode } from "react";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { formatDateTime } from "../../../../../../../components/format.ts";
import { currencyChoices, DEFAULT_CURRENCY } from "../../../../../../../lib/money.ts";
import type { EventPayments } from "../../../../../../../lib/payouts.ts";
import type { Page, Price } from "../../../../../../../lib/types.ts";
import {
  MAX_ORDER_PAGE,
  ORDER_PAGE_SIZE,
  STATUS_FILTER_LABELS,
  SALES_STATUSES,
  SEARCH_MAX,
  count,
  itemsSummary,
  money,
  ordersNote,
  ordersQuery,
  parseSalesFilters,
  percent,
  rangePresets,
  rangeWords,
  salesHref,
  summaryQuery,
  todayIn,
  type SalesOrderPage,
  type SalesSummary,
} from "../../../../../../../lib/sales.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { setSelling } from "./actions.ts";
import { MoneySection, StatusTag } from "./SalesFigures.tsx";
import "./sales.css";

/** Order statuses in the checkout breakdown, in the order a checkout moves through them. */
const CHECKOUT_ORDER = ["paid", "partially_refunded", "refunded", "pending", "failed", "cancelled"];

const Icon = ({ children }: { children: ReactNode }) => (
  <svg className="hm-sales-ico" viewBox="0 0 20 20" aria-hidden="true">{children}</svg>
);

/**
 * P5-003 sales for owners, admins and assigned billing staff (FR-PAY-07). P5-014: insights for
 * a date range and an order list that can be searched and exported; each order opens on its own
 * page, where refunds are requested with a confirmation step. Runner emails show for owners and
 * admins only (the API leaves them out for billing members).
 * P6-030, from the approved round 26 boards (StaffEventSales-fh4i, StaffEventSalesStates-8xec):
 * a strip with selling on or off and its switch, one date range above both sections, the sales
 * ledger beside the sales bars, what sold, coupons, buyers and checkouts, then the orders with
 * search, status and CSV in one toolbar over a scroll pane. Same reads, role gate, server action
 * and export as before; the old photo-usage line is gone, as the board has it.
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
  const allTime = !filters.from && !filters.to;
  const searched = Boolean(filters.q) || filters.status !== "all";

  return (
    <div className="hm hm-sales">
      <p className="hm-sales-lede">What runners paid, and every order, with refunds.</p>
      <Flash params={query} />

      <section className="hm-sales-stand" aria-labelledby="selling-title">
        <h2 id="selling-title" className="visually-hidden">Selling</h2>
        <ul className="hm-sales-stand__row">
          <li className="hm-sales-stand__c is-key">
            <span className="hm-sales-stand__n">{selling.enabled ? "On" : "Off"}</span>
            <span className="hm-sales-stand__what">{selling.enabled && selling.currency ? `Selling, in ${selling.currency}` : "Selling"}</span>
            <span className="hm-sales-stand__then">
              {selling.enabled
                ? "Runners pay fotosho, and each sale is added to your balance. We pay you out by bank transfer."
                : "Runners can’t start new purchases for this event."}
            </span>
          </li>
          <li className="hm-sales-stand__proc">
            <form className="hm-sales-sellon" action={setSelling}>
              <input type="hidden" name="organizationId" value={org.id} />
              <input type="hidden" name="eventId" value={event.id} />
              {selling.enabled ? (
                <>
                  <input type="hidden" name="enabled" value="false" />
                  <button type="submit" className="hm-sales-btn">Turn selling off</button>
                </>
              ) : (
                <>
                  <input type="hidden" name="enabled" value="true" />
                  <label className="hm-sales-field">
                    <span>Currency</span>
                    <select name="currency" defaultValue={sellIn}>
                      {currencyChoices(sellIn).map((choice) => (
                        <option key={choice} value={choice}>{choice}</option>
                      ))}
                    </select>
                  </label>
                  <button type="submit" className="hm-btn hm-btn--primary hm-btn--small" disabled={!selling.providerReady}>Turn selling on</button>
                </>
              )}
            </form>
            {!selling.providerReady ? (
              <p>{selling.enabled ? "Payments are not set up on this server yet." : "Payments are not set up on this server yet, so selling can’t be turned on."}</p>
            ) : null}
            {selling.enabled ? (
              <p>
                To charge in another currency, change it on the{" "}
                <Link className="hm-link" href={`/dashboard/o/${org.id}/events/${event.id}/pricing`} prefetch={false}>Prices page<LinkPending /></Link>.
              </p>
            ) : null}
            <p><Link className="hm-link" href={`/dashboard/o/${org.id}/payouts`} prefetch={false}>Your balance and payouts<LinkPending /></Link></p>
          </li>
        </ul>
      </section>

      <section className="hm-sales-range" aria-label="Date range">
        <div className="hm-sales-rbar">
          <ul className="hm-sales-stabs" aria-label="Quick date ranges">
            {rangePresets(today).map((preset) => {
              const current = preset.from === filters.from && preset.to === filters.to;
              return (
                <li key={preset.label}>
                  <Link href={salesHref(base, filters, { from: preset.from, to: preset.to, page: 1 })} aria-current={current ? "page" : undefined}>
                    {preset.label}
                    <LinkPending />
                  </Link>
                </li>
              );
            })}
          </ul>
          <form className="hm-sales-dates" method="get" action={base} aria-label="Choose dates">
            <label className="hm-sales-field">
              <span>From</span>
              <input type="date" name="from" defaultValue={filters.from ?? ""} max={today} />
            </label>
            <label className="hm-sales-field">
              <span>To</span>
              <input type="date" name="to" defaultValue={filters.to ?? ""} max={today} />
            </label>
            {filters.status !== "all" ? <input type="hidden" name="status" value={filters.status} /> : null}
            {filters.q ? <input type="hidden" name="q" value={filters.q} /> : null}
            <button type="submit" className="hm-sales-btn">Show</button>
          </form>
        </div>
        <p className="hm-sales-note">
          The range sets both the sales and the orders below. {rangeWords(filters)}, in {timeZone}. Sales count on the day an
          order was paid; refunds once the payment provider confirms them, against that same day.
        </p>
      </section>

      <section className="hm-sales-sec" aria-labelledby="sales-title">
        <div className="hm-sales-sec__head">
          <h2 id="sales-title">Sales</h2>
        </div>
        {summary.currencies.length === 0 ? (
          <div className="hm-sales-empty">
            <h3>No paid orders in this range yet</h3>
            {allTime ? null : <p>Try a longer range, or All time.</p>}
          </div>
        ) : (
          summary.currencies.map((summaryMoney) => (
            <MoneySection key={summaryMoney.currency} summary={summaryMoney} coupons={summary.coupons} from={filters.from} to={filters.to} />
          ))
        )}

        <div className="hm-sales-two">
          <section className="hm-sales-part" aria-labelledby="buyers-title">
            <h3 id="buyers-title">Runners who bought</h3>
            <p className="hm-sales-big">
              <strong>{count(summary.buyers)}</strong> of {count(summary.registeredRunners)} registered runners
              {conversion !== null ? `, ${conversion}%` : ""}
            </p>
            <p className="hm-sales-note">
              Runners with a paid order in this range, including orders a coupon made free and orders later refunded.
              Registered counts everyone active on the roster today.
            </p>
          </section>
          <section className="hm-sales-part" aria-labelledby="checkouts-title">
            <h3 id="checkouts-title">Checkouts</h3>
            {placed === 0 ? (
              <p className="hm-sales-note">No orders placed in this range.</p>
            ) : (
              <>
                <p className="hm-sales-big">
                  <strong>{count(placed)}</strong> {placed === 1 ? "order" : "orders"} placed; {count(unpaid)} not paid.
                  {unpaid > 0 ? (
                    <>
                      {" "}
                      <Link className="hm-link" href={salesHref(base, filters, { status: "unpaid", page: 1 })}>See them<LinkPending /></Link>
                    </>
                  ) : null}
                </p>
                <ul className="hm-sales-cobar">
                  {CHECKOUT_ORDER.filter((status) => statusCounts.has(status)).map((status) => (
                    <li key={status}>
                      <StatusTag status={status} />
                      <span className="hm-sales-num">{count(statusCounts.get(status) ?? 0)}</span>
                    </li>
                  ))}
                </ul>
                <p className="hm-sales-note">Not paid means the runner started a checkout but the payment didn’t complete.</p>
              </>
            )}
          </section>
        </div>
      </section>

      <section className="hm-sales-sec" id="orders" aria-labelledby="orders-title">
        <div className="hm-sales-sec__head">
          <div>
            <h2 id="orders-title">Orders</h2>
            <p className="hm-sales-note">{ordersNote(filters)}</p>
          </div>
        </div>
        <div className="hm-sales-otool">
          <form className="hm-sales-otool__f" method="get" action={base} role="search" aria-label="Find and filter orders">
            {filters.from ? <input type="hidden" name="from" value={filters.from} /> : null}
            {filters.to ? <input type="hidden" name="to" value={filters.to} /> : null}
            <label className="hm-sales-field hm-sales-ofind">
              <span>Find an order</span>
              <input
                type="search"
                name="q"
                defaultValue={filters.q}
                maxLength={SEARCH_MAX}
                placeholder={showEmail ? "Name, bib, order number or email" : "Name, bib or order number"}
              />
            </label>
            <label className="hm-sales-field">
              <span>Status</span>
              <select name="status" defaultValue={filters.status}>
                {SALES_STATUSES.map((status) => (
                  <option key={status} value={status}>{STATUS_FILTER_LABELS[status]}</option>
                ))}
              </select>
            </label>
            <button type="submit" className="hm-sales-btn">
              <Icon><circle cx="9" cy="9" r="5" /><path d="m13 13 4 4" /></Icon>
              Show
            </button>
          </form>
          {page.total > 0 ? (
            <a className="hm-sales-btn" href={exportHref} download>
              <Icon><path d="M10 3v10M6 9l4 4 4-4M4 16h12" /></Icon>
              Download CSV
            </a>
          ) : null}
        </div>
        {page.orders.length === 0 && page.total > 0 ? (
          <div className="hm-sales-empty">
            <h3>This page is past the last order</h3>
            <p><Link className="hm-link" href={salesHref(base, filters, { page: 1 })}>Go to the newest orders<LinkPending /></Link></p>
          </div>
        ) : page.orders.length === 0 ? (
          searched ? (
            <div className="hm-sales-empty">
              <h3>No orders match this search</h3>
              {filters.q ? <p>Check the name, bib or order number.</p> : null}
            </div>
          ) : (
            <div className="hm-sales-empty">
              <h3>No orders yet</h3>
              <p>Orders show here once runners start buying.</p>
            </div>
          )
        ) : (
          <>
            <nav className="hm-sales-pager" aria-label="Order pages">
              <span>
                Orders {count(firstShown)} to {count(lastShown)} of {count(page.total)}
              </span>
              <span className="hm-sales-pager__btns">
                {filters.page > 1 ? (
                  <Link className="hm-sales-btn" href={salesHref(base, filters, { page: filters.page - 1 })}>
                    <Icon><path d="m12 5-5 5 5 5" /></Icon>
                    Newer
                    <LinkPending />
                  </Link>
                ) : null}
                {page.offset + ORDER_PAGE_SIZE < page.total && filters.page < MAX_ORDER_PAGE ? (
                  <Link className="hm-sales-btn" href={salesHref(base, filters, { page: filters.page + 1 })}>
                    Older
                    <Icon><path d="m8 5 5 5-5 5" /></Icon>
                    <LinkPending />
                  </Link>
                ) : null}
              </span>
            </nav>
            <div className="hm-sales-pane" tabIndex={0} role="region" aria-label="Orders, scrolls">
              <table className="hm-sales-tbl hm-sales-tbl--orders">
                <thead>
                  <tr>
                    <th scope="col">Order</th>
                    <th scope="col">Runner</th>
                    <th scope="col">Items</th>
                    <th scope="col" className="hm-sales-num">Amount</th>
                    <th scope="col">Status</th>
                    <th scope="col">Placed</th>
                  </tr>
                </thead>
                <tbody>
                  {page.orders.map((order) => (
                    <tr key={order.id}>
                      <td>
                        <Link className="order-link" href={`${base}/orders/${order.id}`}>
                          <code>{order.orderReference}</code>
                          <LinkPending />
                        </Link>
                      </td>
                      <td>
                        <span className="hm-sales-who">{order.runner.displayName || "Name not given"}</span>
                        <span className="hm-sales-meta">
                          Bib {order.runner.bibNumber}
                          {order.runner.email ? `, ${order.runner.email}` : ""}
                        </span>
                      </td>
                      <td>
                        {itemsSummary(order)}
                        {order.couponName ? <span className="hm-sales-meta">Coupon {order.couponName}, {order.couponPercentOff}% off</span> : null}
                      </td>
                      <td className="hm-sales-num">
                        {money(order.totalMinor, order.currency)}
                        {order.refundedMinor !== "0" ? (
                          <span className="hm-sales-meta">−{money(order.refundedMinor, order.currency)} refunded</span>
                        ) : null}
                      </td>
                      <td>
                        <StatusTag status={order.status} />
                      </td>
                      <td>{formatDateTime(order.createdAt, timeZone)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
